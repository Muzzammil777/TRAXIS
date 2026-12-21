import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { captureTime, readJson, request } from './api'
import type { Sighting } from './api'
import { EvidenceImage } from './evidence'
import { Feedback } from './feedback'
import { SearchWindowFields, searchWindow } from './investigations'

const initialCrop = { left: 0, top: 0, right: 100, bottom: 100 }
type Result = {
  state: 'pending' | 'indexing' | 'ready' | 'failed' | 'cancelled'
  items: { similarity: number; sighting: Sighting }[]
  total: number; indexed: number; waiting: number; skipped: number
}
type SavedSearch = { id: string; created_at: string }

export function PhotoSearch({ access, viewToken, open }: { access: string; viewToken: string; open: (id: number) => void }) {
  const [file, setFile] = useState<File>()
  const [preview, setPreview] = useState('')
  const [crop, setCrop] = useState(initialCrop)
  const [job, setJob] = useState('')
  const [saved, setSaved] = useState<SavedSearch[]>([])
  const [result, setResult] = useState<Result>()
  const [error, setError] = useState('')
  const [queued, setQueued] = useState('')
  const [busy, setBusy] = useState(false)
  const [retry, setRetry] = useState(0)
  const [selection, setSelection] = useState<number[]>([])
  const [zoom, setZoom] = useState(1)

  useEffect(() => {
    if (!file) return
    const url = URL.createObjectURL(file)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [file])

  useEffect(() => {
    const controller = new AbortController()
    readJson<{ searches: SavedSearch[] }>('search/image', access, controller.signal)
      .then(data => { if (!controller.signal.aborted) setSaved(data.searches) })
      .catch(() => { if (!controller.signal.aborted) setError('Saved searches could not be loaded.') })
    return () => controller.abort()
  }, [access, retry])

  useEffect(() => {
    if (!job) return
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function poll() {
      try {
        const data = await readJson<Result>(`search/image/${job}`, access, controller.signal)
        if (controller.signal.aborted) return
        setResult(data)
        setError('')
        if (data.state === 'pending' || data.state === 'indexing') timer = setTimeout(poll, 2500)
      } catch (failure) {
        if (!controller.signal.aborted) setError((failure as Error).message)
      }
    }
    void poll()
    return () => { clearTimeout(timer); controller.abort() }
  }, [job, access, retry])

  function chooseJob(id: string) {
    setResult(undefined)
    setSelection([])
    setQueued('')
    setZoom(1)
    setJob(id)
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file) return
    const fields = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      const body = new FormData()
      body.set('photo', file, 'reference')
      body.set('search', JSON.stringify({
        ...searchWindow(fields),
        crop: { left: crop.left / 100, right: crop.right / 100, top: crop.top / 100, bottom: crop.bottom / 100 },
      }))
      const response = await request('search/image', access, undefined, body)
      const created: { id: string } = await response.json()
      chooseJob(created.id)
      setRetry(n => n + 1)
    } catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  async function cancel() {
    const id = job
    setBusy(true)
    try {
      await request(`search/image/${id}`, access, undefined, undefined, 'DELETE')
      chooseJob('')
      setSaved(current => current.filter(item => item.id !== id))
    } catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  async function queueForReview(event: FormEvent<HTMLFormElement>, sightingId: number) {
    event.preventDefault()
    const caseId = Number(new FormData(event.currentTarget).get('case_id'))
    if (!Number.isSafeInteger(caseId) || caseId < 1) {
      setError('Enter an open case number.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const response = await request(`search/image/${job}/candidate/${sightingId}`, access, undefined, { case_id: caseId })
      const saved: { incident_id: number; created: boolean } = await response.json()
      setQueued(saved.created ? `Incident #${saved.incident_id} is ready for review in Operations.`
        : `Incident #${saved.incident_id} already has a review record in Operations.`)
    } catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  return <>
    <section className="panel control-form" aria-label="Search by photo">
      <h2>Search by photo</h2>
      <p>Choose one vehicle and a window of up to seven days and 200 sightings. The laptop indexes camera evidence in the background.</p>
      <form className="control-form" onSubmit={event => void submit(event)}>
        <label>Reference photograph<input type="file" required accept="image/jpeg,image/png,image/webp" onChange={event => {
          setFile(event.target.files?.[0])
          setCrop(initialCrop)
        }} /></label>
        {file && preview && <>
          <figure className="photo-crop"><img src={preview} alt="Reference photograph and crop selection" />
            <span aria-hidden="true" style={{ left: `${crop.left}%`, top: `${crop.top}%`,
              right: `${100 - crop.right}%`, bottom: `${100 - crop.bottom}%` }} /></figure>
          <fieldset className="form-fields investigation-fields"><legend>Vehicle crop</legend>
            {(['left', 'right', 'top', 'bottom'] as const).map(edge => <label key={edge}>
              {edge[0].toUpperCase() + edge.slice(1)} edge
              <input type="range" value={crop[edge]}
                min={edge === 'right' ? crop.left + 1 : edge === 'bottom' ? crop.top + 1 : 0}
                max={edge === 'left' ? crop.right - 1 : edge === 'top' ? crop.bottom - 1 : 100}
                onChange={event => setCrop(current => ({ ...current, [edge]: Number(event.target.value) }))} />
            </label>)}
          </fieldset>
        </>}
        <SearchWindowFields viewToken={viewToken} />
        <button className="primary" disabled={busy || !file}>Find similar vehicles</button>
      </form>
      {saved.length > 0 && <label>Recent photo searches<select value={job} onChange={event => chooseJob(event.target.value)} disabled={busy}>
        <option value="">Choose a search</option>
        {saved.map(item => <option key={item.id} value={item.id}>{new Date(item.created_at).toLocaleString()}</option>)}
      </select></label>}
      {error && <Feedback retry={() => setRetry(n => n + 1)}>{error}</Feedback>}
    </section>
    {job && <section className="panel control-form" aria-label="Visual candidates">
      <h2>Visual candidates</h2>
      <p role="status">{!result || result.state === 'pending' ? 'Waiting for the appearance worker.' :
        result.state === 'indexing' ? `Indexed ${result.indexed} of ${result.total}. ${result.waiting} waiting, ${result.skipped} skipped.` :
          result.state === 'failed' ? 'The laptop could not process the reference photo.' :
            result.state === 'cancelled' ? 'Search cancelled.' :
              `Compared ${result.indexed} of ${result.total} sightings. ${result.skipped} had unavailable or ambiguous evidence.`}</p>
      {result?.state !== 'cancelled' && <button disabled={busy} onClick={() => void cancel()}>
        {result?.state === 'ready' ? 'Clear photo search' : 'Cancel photo search'}
      </button>}
      {queued && <Feedback tone="success" dismiss={() => setQueued('')}>{queued}</Feedback>}
      {result?.state === 'ready' && <p>Image similarity ranks candidates for inspection. Verify the vehicle against the original evidence.</p>}
      {result?.items.map(({ sighting, similarity }) => <div className="investigation-candidate" key={sighting.id}>
        <div><strong>{sighting.camera} · #{sighting.id}</strong>
          <p>{captureTime(sighting)} · {sighting.raw_ocr ?? 'Unreadable plate'}</p>
          <small>Appearance similarity {similarity.toFixed(3)}</small></div>
        <div className="camera-actions">
          <button onClick={() => open(sighting.id)}>Open evidence</button>
          <button aria-pressed={selection.includes(sighting.id)} onClick={() =>
            setSelection(current => current.includes(sighting.id) ? current.filter(id => id !== sighting.id)
              : [...current.slice(-1), sighting.id])}>Compare #{sighting.id}</button>
        </div>
      </div>)}
      {selection.length > 0 && <>
        <label>Image zoom<input type="range" min="1" max="3" step=".25" value={zoom} onChange={event => setZoom(Number(event.target.value))} /></label>
        <div className="investigation-compare">{selection.map(id =>
          <article className="panel control-form" key={id}><h3>Sighting #{id}</h3>
            <div className="comparison-image" style={{ '--evidence-zoom': zoom } as React.CSSProperties}>
              <EvidenceImage id={id} kind="vehicle" token={viewToken} />
            </div>
            <form className="control-form" onSubmit={event => void queueForReview(event, id)}>
              <label>Open case number<input name="case_id" type="number" min="1" required /></label>
              <button disabled={busy}>Queue for review</button>
            </form>
          </article>)}</div>
      </>}
    </section>}
  </>
}
