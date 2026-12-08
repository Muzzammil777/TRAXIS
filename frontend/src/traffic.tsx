import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { captureTime, labels, localDateTime, request } from './api'
import type { Sighting } from './api'

type Counts = { passages: number; distinct_readable: number; unreadable: number; uncertain: number }
type Health = { id: number; name: string; source_type: string; status: string; frame_at: string | null }
type CameraTotal = Counts & { id: number | null; name: string }
type TrafficReport = {
  totals: Counts
  cameras: CameraTotal[]
  hourly: { hour: string; passages: number }[]
  camera_health: Health[]
}
const counts: [keyof Counts, string][] = [
  ['passages', 'Passages'], ['distinct_readable', 'Distinct readable plates'],
  ['unreadable', 'Unreadable passages'],
]
const healthLabels: Record<string, string> = {
  stale: 'Downtime · stale feed', unavailable: 'Downtime · source unavailable',
  waiting: 'Downtime · waiting for laptop', stopped: 'Stopped',
  running: 'Running', tested: 'Test frame received', connecting: 'Connecting', ended: 'Replay ended',
}

function initialWindow() {
  const end = new Date()
  const start = new Date(end.getTime() - 86_400_000)
  return { start: localDateTime(start.toISOString()), end: localDateTime(end.toISOString()), mode: 'live' }
}

function windowParams(filter: ReturnType<typeof initialWindow>) {
  return new URLSearchParams({
    start: new Date(filter.start).toISOString(), end: new Date(filter.end).toISOString(), mode: filter.mode,
  })
}

function CameraPassages({ camera, query, token, close, open }: {
  camera: CameraTotal; query: string; token: string; close: () => void; open: (id: number) => void
}) {
  const [rows, setRows] = useState<Sighting[] | null>(null)
  const [next, setNext] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const heading = useRef<HTMLHeadingElement>(null)
  async function load(signal?: AbortSignal, before?: number) {
    setBusy(true)
    setError('')
    const params = new URLSearchParams(query)
    if (camera.id === null) params.set('legacy_camera', camera.name)
    else params.set('camera_id', String(camera.id))
    if (before !== undefined) params.set('before', String(before))
    try {
      const response = await request(`traffic/sightings?${params}`, token, signal)
      const page: { items: Sighting[]; next_before: number | null } = await response.json()
      if (signal?.aborted) return
      setRows(previous => before === undefined ? page.items : [...previous ?? [], ...page.items])
      setNext(page.next_before)
    } catch (err) {
      if (!signal?.aborted) setError((err as Error).message)
    } finally {
      if (!signal?.aborted) setBusy(false)
    }
  }
  useEffect(() => {
    const controller = new AbortController()
    heading.current?.focus()
    void load(controller.signal)
    return () => controller.abort()
  }, [camera.id, camera.name, query, token])

  return <section className="panel traffic-panel traffic-drill" aria-label="Counted sightings">
    <div className="incident-title"><h2 ref={heading} tabIndex={-1}>{camera.name} sightings</h2>
      <button onClick={close}>Back to camera totals</button></div>
    {error && <p role="alert" className="notice">{error}</p>}
    {busy && !rows && <p role="status">Loading sightings…</p>}
    {rows?.length ? <ul>{rows.map(row => <li key={row.id}>
      <button className="sighting" onClick={() => open(row.id)}>
        <span>Sighting #{row.id}<small>{row.captured_at ? 'LIVE' : 'REPLAY'} · {captureTime(row)}</small></span>
        <strong className={row.read_status === 'uncertain' ? 'timeline-network' : undefined}>
          {row.normalized_plate ?? labels[row.read_status]}
        </strong>
        <span>{labels[row.read_status]}</span>
      </button>
    </li>)}</ul> : rows && <p>No passages for this camera in the selected window.</p>}
    {next !== null && <button className="more" disabled={busy} onClick={() => void load(undefined, next)}>Load older sightings</button>}
  </section>
}

export function Traffic({ token, open }: { token: string; open: (id: number) => void }) {
  const [filter, setFilter] = useState(initialWindow)
  const [applied, setApplied] = useState(filter)
  const [report, setReport] = useState<TrafficReport | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [camera, setCamera] = useState<CameraTotal | null>(null)
  const selectedBar = useRef<HTMLButtonElement>(null)
  const displayZone = Intl.DateTimeFormat().resolvedOptions().timeZone

  useEffect(() => {
    const controller = new AbortController()
    const params = windowParams(applied)
    request(`traffic?${params}`, token, controller.signal).then(response => response.json())
      .then(data => { if (!controller.signal.aborted) setReport(data) })
      .catch(err => { if (!controller.signal.aborted) setError(err.message) })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [applied, token])

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!Number.isFinite(Date.parse(filter.start)) || !Number.isFinite(Date.parse(filter.end)) ||
        Date.parse(filter.end) <= Date.parse(filter.start)) {
      setError('Choose a valid end time after the start time.')
      return
    }
    setError('')
    setReport(null)
    setCamera(null)
    setLoading(true)
    setApplied({ ...filter })
  }

  const maximum = Math.max(1, ...(report?.hourly.map(row => row.passages) ?? []))
  const maxCamera = Math.max(1, ...(report?.cameras.map(row => row.passages) ?? []))
  return <>
    <div className="page-heading"><h1>Traffic analytics</h1></div>
    <section className="panel traffic-panel" aria-label="Traffic filters">
      <form className="camera-actions traffic-filters" onSubmit={apply}>
        <label>From <input type="datetime-local" required step="1" value={filter.start}
          onChange={e => setFilter({ ...filter, start: e.target.value })} /></label>
        <label>To <input type="datetime-local" required step="1" value={filter.end}
          onChange={e => setFilter({ ...filter, end: e.target.value })} /></label>
        <label>Source <select aria-label="Source" value={filter.mode} onChange={e => setFilter({ ...filter, mode: e.target.value })}>
          <option value="live">Live only</option><option value="replay">Replay only</option>
          <option value="all">Live and replay</option>
        </select></label>
        <button className="primary" disabled={loading}>Apply filters</button>
      </form>
      <p>Filter time zone <strong>{displayZone}</strong>. From is inclusive and To is exclusive.
        Timed replays use recording start plus clip offset.</p>
    </section>
    {loading && <p role="status">Loading traffic counts…</p>}
    {error && <p className="notice" role="alert">{error}</p>}
    {report && <>
      <section className="panel traffic-panel" aria-label="Traffic totals">
        <dl className="traffic-totals">{counts.map(([key, label]) =>
          <div key={key}><dt>{label}</dt><dd>{report.totals[key]}</dd></div>)}</dl>
        <p><strong>{report.totals.uncertain} uncertain</strong> · OCR returned text below the readable standard.
          Readable requires at least four characters and one consistent result among reads at 80% confidence or higher.
          Uncertain reads count as passages and are excluded from both the distinct readable and unreadable totals.</p>
        {!report.totals.passages && <p>No passages in the selected window.</p>}
      </section>
      <div className="traffic-layout">
        <section className="panel traffic-panel" aria-label="Passages per camera">
          <h2>Passages per camera</h2>
          {report.cameras.length === 0 ? <p>No camera passages in this window.</p> :
            <ul className="camera-bars">{report.cameras.map(row => <li key={row.id ?? row.name}>
              <button aria-pressed={camera?.id === row.id && camera?.name === row.name}
                aria-label={`${row.name}, ${row.passages} ${row.passages === 1 ? 'passage' : 'passages'}`}
                onClick={event => { selectedBar.current = event.currentTarget; setCamera(row) }}>
                <span>{row.name}{row.id === null && <small>Unregistered</small>}</span>
                <span className="volume-track" aria-hidden="true"><span style={{ width: `${row.passages / maxCamera * 100}%` }} /></span>
                <strong>{row.passages}</strong>
              </button>
            </li>)}</ul>}
        </section>
        <section className="panel traffic-panel" aria-label="Hourly volume">
          <h2>Hourly volume <small>UTC</small></h2>
          <div className="hourly-volume">{report.hourly.map(row =>
            <div key={row.hour} className="volume-row">
              <time dateTime={row.hour}>{row.hour.slice(0, 16).replace('T', ' ')}</time>
              <span className="volume-track" aria-hidden="true"><span style={{ width: `${row.passages / maximum * 100}%` }} /></span>
              <strong>{row.passages}</strong>
            </div>)}</div>
        </section>
      </div>
      {camera && <CameraPassages key={camera.id ?? camera.name} camera={camera}
        query={windowParams(applied).toString()} token={token} close={() => {
          setCamera(null)
          selectedBar.current?.focus()
        }} open={open} />}
      <section className="panel traffic-panel" aria-label="Camera availability">
        <h2>Camera availability</h2>
        <p>Feed status at refresh. Past downtime is unavailable. A zero count means no stored passages.</p>
        {report.camera_health.length ? <ul className="availability-list">{report.camera_health.map(row =>
          <li key={row.id}><strong>{row.name}</strong> <small>{row.source_type === 'mjpeg' ? 'LIVE' : 'REPLAY'}</small>
            <span>{healthLabels[row.status] ?? 'Unavailable'}</span>
            <span>{row.frame_at ? `Last frame ${new Date(row.frame_at).toLocaleString()}` : 'No frame received'}</span>
          </li>)}</ul> : <p>No cameras configured.</p>}
      </section>
    </>}
  </>
}
