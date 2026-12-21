import { useEffect, useRef, useState } from 'react'
import type { FormEvent, PointerEvent } from 'react'
import { captureTime, readWithDeadline } from './api'
import { downloadFile, printRedactedCase } from './caseExport'
import { Feedback } from './feedback'
import type { Observation } from './trajectory'
import { mappedObservations, PrintMapPreview } from './printMap'

type Case = { id: number; closed_at: string | null; timeline: Observation[] }
type Mask = { x: number; y: number; width: number; height: number }
type Source = { bitmap: ImageBitmap; checksum: string }
type Approved = { png: Blob; checksum: string; original: string }
const maximumMasks = 30

async function checksum(data: Blob) {
  const digest = await crypto.subtle.digest('SHA-256', await data.arrayBuffer())
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')
}

export function EvidenceRedaction({ record, token }: { record: Case; token: string }) {
  const [open, setOpen] = useState(false)
  const [selection, setSelection] = useState<number>()
  const evidence = record.timeline.find(row => row.id === selection)
  const choices = record.timeline
  if (!choices.length) return null
  return <details className="panel case-intake" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Redact confirmed evidence</summary>
    {open && <div className="control-form">
      <label>Confirmed observation
        <select value={evidence?.id ?? ''} onChange={event => setSelection(Number(event.target.value))}>
          <option value="">Choose evidence</option>
          {choices.map((row, index) => <option key={row.id} value={row.id}>
            Observation {index + 1} · {captureTime(row)}
          </option>)}
        </select>
      </label>
      {evidence && <RedactionEditor key={evidence.id} record={record} evidence={evidence} token={token} />}
    </div>}
  </details>
}

function RedactionEditor({ record, evidence, token }: { record: Case; evidence: Observation; token: string }) {
  const [source, setSource] = useState<Source>()
  const [masks, setMasks] = useState<Mask[]>([])
  const [draft, setDraft] = useState<Mask>()
  const [approved, setApproved] = useState<Approved>()
  const [mapTimeline, setMapTimeline] = useState<Case['timeline']>()
  const [reviewed, setReviewed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [load, setLoad] = useState(0)
  const canvas = useRef<HTMLCanvasElement>(null)
  const start = useRef<{ x: number; y: number } | null>(null)
  const position = record.timeline.indexOf(evidence) + 1
  const mapPoints = mappedObservations(record.timeline).length
  const canShowMap = mapPoints >= 2 && mapPoints <= 24
  const includeMap = canShowMap && mapTimeline === record.timeline
  useEffect(() => {
    const abort = new AbortController()
    let bitmap: ImageBitmap | undefined
    const path = `cases/${record.id}/confirmed-evidence/${evidence.id}`
    async function fetchSource() {
      try {
        if (!crypto.subtle) throw new Error('Evidence export requires a secure connection.')
        const image = await readWithDeadline(path, token, abort.signal, response => response.blob())
        const digest = await checksum(image)
        bitmap = await createImageBitmap(image)
        if (abort.signal.aborted) bitmap.close()
        else setSource({ bitmap, checksum: digest })
      } catch (err) {
        if (!abort.signal.aborted) setError((err as Error).message)
      }
    }
    void fetchSource()
    return () => { abort.abort(); bitmap?.close() }
  }, [record.id, evidence.id, token, load])

  function invalidate() {
    setReviewed(false)
    setApproved(undefined)
    setMapTimeline(undefined)
    setError('')
  }

  useEffect(() => {
    const context = canvas.current?.getContext('2d', { alpha: false })
    if (!source || !context) return
    const { width, height } = source.bitmap
    context.drawImage(source.bitmap, 0, 0)
    context.fillStyle = '#000'
    for (const mask of draft ? [...masks, draft] : masks) {
      const left = Math.floor(mask.x * width)
      const top = Math.floor(mask.y * height)
      context.fillRect(left, top, Math.ceil((mask.x + mask.width) * width) - left,
        Math.ceil((mask.y + mask.height) * height) - top)
    }
  }, [source, masks, draft])

  function pointerPosition(event: PointerEvent<HTMLCanvasElement>) {
    const area = event.currentTarget.getBoundingClientRect()
    const x = Math.min(1, Math.max(0, (event.clientX - area.left) / area.width))
    const y = Math.min(1, Math.max(0, (event.clientY - area.top) / area.height))
    return { x, y }
  }

  function pointerMask(event: PointerEvent<HTMLCanvasElement>, origin: { x: number; y: number }): Mask {
    const { x, y } = pointerPosition(event)
    return { x: Math.min(x, origin.x), y: Math.min(y, origin.y),
      width: Math.abs(x - origin.x), height: Math.abs(y - origin.y) }
  }

  function addMask(mask: Mask) {
    invalidate()
    setMasks(current => current.length < maximumMasks ? [...current, mask] : current)
  }

  function inputMask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    const x = Number(values.get('left')) / 100
    const y = Number(values.get('top')) / 100
    const width = Number(values.get('width')) / 100
    const height = Number(values.get('height')) / 100
    if (x + width > 1.000000001 || y + height > 1.000000001) {
      setError('Keep the mask within the image.')
      return
    }
    addMask({ x, y, width, height })
  }

  async function approve() {
    if (!canvas.current || !source || !reviewed || !masks.length || draft) return
    setBusy(true)
    setError('')
    try {
      const surface = canvas.current
      const png = await new Promise<Blob>((resolve, reject) =>
        surface.toBlob(blob => blob ? resolve(blob) : reject(new Error('Could not render the exported image.')), 'image/png'))
      setApproved({ png, checksum: await checksum(png), original: source.checksum })
    } catch (err) {
      setError((err as Error).message)
    } finally { setBusy(false) }
  }

  const stem = `traxis-case-${record.id}-observation-${position}`
  function saveManifest(artifact: Approved) {
    const manifest = {
      format: 'traxis-redacted-evidence-v1', case_id: record.id, sighting_id: evidence.id, observation: position,
      observed_at: evidence.observed_at ?? evidence.captured_at,
      exported_at: new Date().toISOString(), image: `${stem}.png`,
      original_sha256: artifact.original, redacted_sha256: artifact.checksum,
    }
    downloadFile(new Blob([JSON.stringify(manifest, null, 2) + '\n'], { type: 'application/json' }), `${stem}.json`)
  }

  return <>
    {error && <Feedback tone="error" retry={!source ? () => { setError(''); setLoad(value => value + 1) } : undefined}>{error}</Feedback>}
    {!source && !error && <p role="status">Loading protected evidence…</p>}
    {source && <>
      <p>Drag over sensitive areas, or position a mask using percentages measured from the top left. Cover every visible plate, face and other identifying detail before exporting.</p>
      <canvas ref={canvas} className="redaction-canvas" width={source.bitmap.width} height={source.bitmap.height}
        aria-label="Evidence redaction preview" onPointerDown={event => {
          if (busy || event.button !== 0 || !event.isPrimary || masks.length >= maximumMasks) return
          invalidate()
          event.currentTarget.setPointerCapture(event.pointerId)
          start.current = pointerPosition(event)
        }} onPointerMove={event => {
          if (event.isPrimary && start.current) setDraft(pointerMask(event, start.current))
        }} onPointerUp={event => {
          if (!event.isPrimary || !start.current) return
          const mask = pointerMask(event, start.current)
          start.current = null
          setDraft(undefined)
          if (mask.width * source.bitmap.width >= 1 && mask.height * source.bitmap.height >= 1) addMask(mask)
        }} onPointerCancel={event => {
          if (event.isPrimary) { start.current = null; setDraft(undefined) }
        }} />
      <form className="control-form" onSubmit={inputMask}>
        <fieldset disabled={busy || masks.length >= maximumMasks}>
          <legend>Position a mask in percent</legend>
          <div className="redaction-fields">
            {[['left', 'Left', 0], ['top', 'Top', 0], ['width', 'Width', 25], ['height', 'Height', 25]].map(([key, label, value]) =>
              <label key={key}>{label}<input name={String(key)} type="number"
                min={key === 'left' || key === 'top' ? 0 : 1} max="100" defaultValue={value} required /></label>)}
          </div>
          <button>Add mask</button>
        </fieldset>
      </form>
      <div className="camera-actions">
        <button disabled={!masks.length || busy} onClick={() => { invalidate(); setMasks(current => current.slice(0, -1)) }}>Undo last mask</button>
        <span>{masks.length} of {maximumMasks} masks</span>
      </div>
      <label className="checkbox"><input type="checkbox" checked={reviewed} disabled={!masks.length || busy}
        onChange={event => { setReviewed(event.target.checked); setApproved(undefined) }} />
        I checked the preview for identifying details.
      </label>
      <button className="primary" disabled={!reviewed || !masks.length || busy || Boolean(draft)}
        onClick={() => void approve()}>Prepare redacted export</button>
      {approved && <>
        <p role="status">Redacted export ready. The manifest records the original and exported SHA-256 checksums.</p>
        {canShowMap && <label className="checkbox"><input type="checkbox" checked={includeMap}
          onChange={event => setMapTimeline(event.target.checked ? record.timeline : undefined)} />Include camera schematic in print</label>}
        {includeMap && <PrintMapPreview timeline={record.timeline} />}
        <div className="camera-actions">
          <button onClick={() => downloadFile(approved.png, `${stem}.png`)}>Download redacted image</button>
          <button onClick={() => saveManifest(approved)}>Download integrity manifest</button>
          <button onClick={() => printRedactedCase(record, { png: approved.png, sha256: approved.checksum, position, includeMap })}>Print with redacted image</button>
        </div>
      </>}
    </>}
  </>
}
