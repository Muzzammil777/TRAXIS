import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Feedback } from './feedback'
import { readJson, readWithDeadline, request } from './api'
import { PageHeading } from './pageHeading'

type Point = [number, number]
type Settings = {
  heading?: number | null; field_of_view?: number | null; roi?: Point[] | null; crossing?: Point[] | null
  coverage?: Point[] | null; coverage_verified?: boolean; adaptive_sampling?: boolean; focus_detection?: boolean
}

function parseGeometry(text: string): Point[] | null {
  if (!text.trim()) return null
  return text.trim().split(/\n/).map(line => {
    const parts = line.trim().split(/\s*,\s*/)
    if (parts.length !== 2 || parts.some(part => !part.trim() || !Number.isFinite(Number(part)))) {
      throw new Error('Enter one longitude, latitude pair per line.')
    }
    return [Number(parts[0]), Number(parts[1])]
  })
}

export function CameraCalibration({ id, admin, view, onSaved }: {
  id: number; admin: string; view: string; onSaved: () => void
}) {
  const [open, setOpen] = useState(false)
  const [revision, setRevision] = useState<number>()
  const [geometry, setGeometry] = useState<Settings>()
  const [roi, setRoi] = useState<Point[]>([])
  const [focusDetection, setFocusDetection] = useState(false)
  const [crossing, setCrossing] = useState<Point[]>([])
  const [drawing, setDrawing] = useState<'roi' | 'crossing'>('roi')
  const [pointX, setPointX] = useState('0.5')
  const [pointY, setPointY] = useState('0.5')
  const [preview, setPreview] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    readJson<{ camera_revision: number; calibration: { configuration: Settings } | null }>(
      `cameras/${id}/calibration`, admin, controller.signal)
      .then(data => {
        if (controller.signal.aborted) return
        const config = data.calibration?.configuration ?? {}
        setRevision(data.camera_revision)
        setGeometry(config)
        setRoi(config.roi ?? [])
        setFocusDetection(config.focus_detection ?? false)
        setCrossing(config.crossing ?? [])
      })
      .catch(failure => { if (!controller.signal.aborted) setError(failure.message) })
    return () => controller.abort()
  }, [id, admin, open, refresh])

  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    let url: string | undefined
    setPreview('')
    readWithDeadline(`cameras/${id}/preview`, view, controller.signal, response => response.blob())
      .then(blob => {
        if (controller.signal.aborted) return
        url = URL.createObjectURL(blob)
        setPreview(url)
      })
      .catch(() => {})
    return () => { controller.abort(); if (url) URL.revokeObjectURL(url) }
  }, [id, open, view, refresh])

  function addPoint(point: Point) {
    if (drawing === 'roi') setRoi(current => current.length < 20 ? [...current, point] : current)
    else setCrossing(current => current.length === 2 ? [point] : [...current, point])
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    const numeric = (name: string) => fields.get(name) === '' ? null : Number(fields.get(name))
    setError('')
    setBusy(true)
    try {
      const response = await request(`cameras/${id}/calibration`, admin, undefined, {
        expected_camera_revision: revision, heading: numeric('heading'), field_of_view: numeric('fov'),
        roi: roi.length ? roi : null, crossing: crossing.length ? crossing : null,
        coverage: parseGeometry(String(fields.get('coverage'))), coverage_verified: fields.has('verified'),
        adaptive_sampling: fields.has('adaptive'), focus_detection: focusDetection,
      })
      const saved: { camera_revision: number } = await response.json()
      setRevision(saved.camera_revision)
      setMessage('Calibration saved. The worker will reload this camera.')
      onSaved()
    } catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  return <details className="panel control-form camera-calibration" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Calibrate camera</summary>
    {open && <>
      {message && <Feedback tone="success" dismiss={() => setMessage('')}>{message}</Feedback>}
      {error && <Feedback retry={() => { setError(''); setRefresh(n => n + 1) }}>{error}</Feedback>}
      {geometry && <form className="control-form" key={refresh} onSubmit={event => void save(event)}>
        <div className="form-fields">
          <label>Heading (degrees)<input name="heading" type="number" min="0" max="359.9" step=".1" defaultValue={geometry.heading ?? ''} /></label>
          <label>Field of view (degrees)<input name="fov" type="number" min=".1" max="180" step=".1" defaultValue={geometry.field_of_view ?? ''} /></label>
        </div>
        {preview ? <>
          <div className="calibration-frame" onClick={event => {
            const box = event.currentTarget.getBoundingClientRect()
            addPoint([(event.clientX - box.left) / box.width, (event.clientY - box.top) / box.height])
          }}>
            <img src={preview} alt="Camera frame for placing calibration points" />
            {roi.length >= 3 && <div className="calibration-region" aria-hidden="true" style={{
              clipPath: `polygon(${roi.map(([x, y]) => `${x*100}% ${y*100}%`).join(', ')})`,
            }} />}
            {roi.map(([x, y], index) => <span aria-hidden="true" key={index} style={{ left: `${x*100}%`, top: `${y*100}%` }}>{index + 1}</span>)}
            {crossing.map(([x, y], index) => <span className="crossing-dot" aria-hidden="true" key={index}
              style={{ left: `${x*100}%`, top: `${y*100}%` }}>{index === 0 ? 'A' : 'B'}</span>)}
          </div>
          <p>Outline the detection region with at least three points. Choose two endpoints for the crossing line. Coordinates use the frame’s top-left as the origin.</p>
        </> : <p>Start or test the camera to draw on its preview.</p>}
        <div className="camera-actions">
          <label>Point X <input type="number" min="0" max="1" step=".01" value={pointX} onChange={e => setPointX(e.target.value)} /></label>
          <label>Point Y <input type="number" min="0" max="1" step=".01" value={pointY} onChange={e => setPointY(e.target.value)} /></label>
          <label>Point target<select value={drawing} onChange={event => setDrawing(event.target.value as 'roi' | 'crossing')}>
            <option value="roi">Detection region</option><option value="crossing">Crossing line</option>
          </select></label>
          <button type="button" disabled={[pointX, pointY].some(value => !value || Number(value) < 0 || Number(value) > 1)}
            onClick={() => addPoint([Number(pointX), Number(pointY)])}>Add calibration point</button>
        </div>
        <label>Region points (normalized x,y)<textarea value={roi.map(point => point.map(value => value.toFixed(4)).join(',')).join('\n')}
          readOnly rows={2} /></label>
        <div className="camera-actions"><button type="button" onClick={() => { setRoi([]); setFocusDetection(false) }}>Clear region</button>
          <button type="button" onClick={() => setCrossing([])}>Clear crossing line</button>
          {!preview && <button type="button" onClick={() => setRefresh(n => n + 1)}>Refresh preview</button>}</div>
        <label className="checkbox"><input type="checkbox" checked={focusDetection} disabled={roi.length < 3}
          onChange={event => setFocusDetection(event.target.checked)} /> Focus detection on this region</label>
        <small>For distant vehicles, outline the lane with room for the whole vehicle. The detector zooms in while evidence keeps the full frame.</small>
        <label>Coverage polygon (longitude, latitude)<textarea name="coverage" rows={4}
          defaultValue={geometry.coverage?.map(point => point.join(', ')).join('\n') ?? ''} /></label>
        <label className="checkbox"><input type="checkbox" name="verified" defaultChecked={geometry.coverage_verified} /> Coverage verified on site</label>
        <label className="checkbox"><input type="checkbox" name="adaptive" defaultChecked={geometry.adaptive_sampling} /> Reduce sampling during quiet periods</label>
        <button disabled={busy} className="primary">Save calibration</button>
      </form>}
    </>}
  </details>
}

const STATUS = {
  covered: 'One active camera', overlap: 'Overlapping active coverage', blind_spot: 'No configured coverage',
  outage: 'Coverage interrupted', availability_unknown: 'Availability unknown',
} as const
type Coverage = {
  grid_size: number; at: string
  cells: { row: number; column: number; status: keyof typeof STATUS }[]
  sources: { id: number; name: string; status: string; verified: boolean }[]
}
type Quality = { sample_seconds: number; unknown_samples: number; samples: {
  sampled_at: string; status: string; diagnostics: {
    rate_hz?: number; dropped?: number; reconnects?: number; malformed_frames?: number;
    crossings_into?: number; crossings_out?: number; quality?: {
      mean_brightness: number; sharpness: number; highlight_fraction: number; unchanged_seconds: number
    } | null
  }
}[] }

export function CameraIntelligence({ token, cameras }: {
  token: string; cameras: readonly { id: number; name: string; source_type: string; status?: string }[]
}) {
  const [camera, setCamera] = useState('')
  const [health, setHealth] = useState<Quality>()
  const [area, setArea] = useState<Coverage>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [until, setUntil] = useState('')
  useEffect(() => {
    if (!camera) return
    const controller = new AbortController()
    const query = until ? `?end=${encodeURIComponent(new Date(until).toISOString())}` : ''
    readJson<Quality>(`cameras/${camera}/quality${query}`, token, controller.signal).then(result => {
      if (!controller.signal.aborted) setHealth(result)
    }).catch(failure => { if (!controller.signal.aborted) setError(failure.message) })
    return () => controller.abort()
  }, [camera, token, until])

  async function inspect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    setError('')
    setBusy(true)
    try {
      const boundary = parseGeometry(String(fields.get('boundary')))
      const at = fields.get('at') ? new Date(String(fields.get('at'))).toISOString() : null
      const response = await request('coverage', token, undefined, { boundary, at })
      setArea(await response.json())
    } catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  const latest = health?.samples.at(-1)?.diagnostics
  const qualitySample = health && [...health.samples].reverse().find(sample => sample.diagnostics.quality)
  const diagnostics = qualitySample?.diagnostics.quality
  return <>
    <PageHeading title="Camera intelligence" />
    {error && <Feedback dismiss={() => setError('')}>{error}</Feedback>}
    <section className="panel control-form" aria-label="Historical camera health">
      <h2>Camera availability and quality</h2>
      <label>Camera<select aria-label="Camera health feed" value={camera} onChange={event => { setCamera(event.target.value); setHealth(undefined) }}>
        <option value="">Choose a live camera</option>
        {cameras.filter(item => item.source_type === 'mjpeg').map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select></label>
      <label>One-hour window ends<input type="datetime-local" value={until} onChange={event => setUntil(event.target.value)} /></label>
      {health && <>
        <p>{health.samples.filter(sample => sample.status === 'running').length} running samples · {health.unknown_samples} unknown intervals.</p>
        <p>{health.samples.filter(sample => ['stale', 'unavailable', 'waiting'].includes(sample.status)).length} interrupted samples. Each sample represents a {health.sample_seconds}-second interval.</p>
        {latest && <dl className="case-summary">
          <div><dt>Processing</dt><dd>{latest.rate_hz?.toFixed(2) ?? '—'} samples/s</dd></div>
          <div><dt>Reconnects in latest run</dt><dd>{latest.reconnects ?? '—'}</dd></div>
          <div><dt>Malformed frames</dt><dd>{latest.malformed_frames ?? '—'}</dd></div>
          <div><dt>Crossings in latest run</dt><dd>{latest.crossings_into ?? '—'} in · {latest.crossings_out ?? '—'} out</dd></div>
          {diagnostics && <>
            <div><dt>Mean brightness</dt><dd>{diagnostics.mean_brightness.toFixed(1)} / 255</dd></div>
            <div><dt>Sharpness (Laplacian variance)</dt><dd>{diagnostics.sharpness.toFixed(1)}</dd></div>
            <div><dt>Clipped highlights</dt><dd>{(diagnostics.highlight_fraction * 100).toFixed(1)}%</dd></div>
            <div><dt>Nearly unchanged image</dt><dd>{diagnostics.unchanged_seconds.toFixed(1)} s</dd></div>
          </>}
        </dl>}
        {qualitySample && <p>Image quality sample · {new Date(qualitySample.sampled_at).toLocaleString()}</p>}
        {diagnostics && (diagnostics.mean_brightness < 45 || diagnostics.highlight_fraction > .15 ||
          diagnostics.unchanged_seconds > 15 || diagnostics.sharpness < 70) && <p>
          {diagnostics.mean_brightness < 45 ? 'Check scene lighting. ' : ''}
          {diagnostics.highlight_fraction > .15 ? 'Check glare or exposure. ' : ''}
          {diagnostics.unchanged_seconds > 15 ? 'Check for a static or blocked feed. ' : ''}
          {diagnostics.sharpness < 70 ? 'Check focus or camera movement.' : ''}
        </p>}
      </>}
    </section>
    <section className="panel control-form" aria-label="Estimated coverage">
      <h2>Coverage within a monitored area</h2>
      <p>The grid estimates coverage from administrator-drawn polygons. Field verification and sample availability are displayed with each camera.</p>
      <form className="control-form" onSubmit={event => void inspect(event)}>
        <label>Monitoring boundary (longitude, latitude)<textarea name="boundary" rows={4} required /></label>
        <label>Availability at (optional)<input name="at" type="datetime-local" /></label>
        <button className="primary" disabled={busy}>Inspect coverage</button>
      </form>
      {area && <div className="control-form">
        <div className="coverage-grid" style={{ '--grid-size': area.grid_size } as React.CSSProperties}
          aria-label="Estimated coverage grid, north up" role="img">
          {area.cells.map(cell => <span key={`${cell.row}:${cell.column}`} data-status={cell.status}
            style={{ gridColumn: cell.column + 1, gridRow: cell.row + 1 }} />)}
        </div>
        <ul className="case-activity">{Object.entries(STATUS).map(([status, label]) => <li key={status}>
          {label} · {area.cells.filter(cell => cell.status === status).length} cells</li>)}</ul>
        <ul className="case-activity">{area.sources.map(source => <li key={source.id}>{source.name} · {source.status} · {source.verified ? 'Field verified' : 'Estimated'}</li>)}</ul>
      </div>}
    </section>
  </>
}
