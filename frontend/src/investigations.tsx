import { useEffect, useState } from 'react'
import { captureTime, labels, readJson, request, reviewLabels } from './api'
import type { ReviewStatus, Sighting } from './api'
import { EvidenceImage } from './evidence'
import { Feedback, Skeleton } from './feedback'
import { AccessForm } from './operations'
import type { ReviewAccess } from './reviews'

type Camera = { id: number; name: string }

export function SearchWindowFields({ viewToken, partial = false }: { viewToken?: string; partial?: boolean }) {
  const [cameras, setCameras] = useState<Camera[]>([])
  const [cameraError, setCameraError] = useState(false)
  useEffect(() => {
    if (!viewToken) return
    const controller = new AbortController()
    readJson<Camera[]>('operations', viewToken, controller.signal).then(setCameras)
      .catch(() => { if (!controller.signal.aborted) setCameraError(true) })
    return () => controller.abort()
  }, [viewToken])
  return <fieldset className="form-fields investigation-fields">
    <legend>Historical search window</legend>
    <label>Search from<input type="datetime-local" name="search_from" step="1" required /></label>
    <label>Search until<input type="datetime-local" name="search_until" step="1" required /></label>
    {viewToken && <label>Camera filter<select name="search_camera">
      <option value="">All cameras</option>
      {cameras.map(row => <option value={row.id} key={row.id}>{row.name}</option>)}
    </select>{cameraError && <small>Camera list unavailable. Search all cameras.</small>}</label>}
    <label>Recorded location filter<input name="search_location" maxLength={120} placeholder="All recorded locations" /></label>
    {partial && <label>Plate pattern<input name="search_pattern" maxLength={64} placeholder="Use ? for an unknown character" /></label>}
  </fieldset>
}

export function searchWindow(fields: FormData) {
  const value = (key: string) => String(fields.get(key) ?? '').trim()
  const start = new Date(value('search_from'))
  const end = new Date(value('search_until'))
  if (!Number.isFinite(+start) || !Number.isFinite(+end) || +end <= +start || +end - +start > 31 * 86400_000) {
    throw new Error('Choose a historical search of up to 31 days with the end after the start.')
  }
  return {
    start: start.toISOString(), end: end.toISOString(),
    location: value('search_location') || null, camera_id: Number(value('search_camera')) || null,
    pattern: value('search_pattern') || null,
  }
}

type Run = {
  id: number; started_at: string; ended_at: string; plate_pattern: string;
  location_name: string | null; camera_id: number | null
}
type Candidate = {
  incident_id: number; status: ReviewStatus; decision_reason: string | null;
  corrected_plate: string | null; sighting: Sighting
}
type CandidatePage = { items: Candidate[]; next_after: number | null }
type RunPage = { items: Run[]; next_before: number | null }

export function HistoricalInvestigation({ caseId, closed, access, viewToken, review, unlockReview, refreshCase }: {
  caseId: number; closed: boolean; access: string; viewToken: string;
  review: ReviewAccess | null; unlockReview: (token: string) => Promise<void>; refreshCase: () => Promise<void>
}) {
  const [open, setOpen] = useState(false)
  const [runs, setRuns] = useState<RunPage>()
  const [run, setRun] = useState<number>()
  const [rows, setRows] = useState<CandidatePage>()
  const [untimed, setUntimed] = useState<{ items: Sighting[]; next_after: number | null }>()
  const [selected, setSelected] = useState<number[]>([])
  const [zoom, setZoom] = useState(1)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  const root = `investigations/${caseId}`
  const path = `${root}/${run}`

  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    readJson<RunPage>(root, access, controller.signal).then(page => {
      if (controller.signal.aborted) return
      setRuns(page)
      setRun(current => current ?? page.items[0]?.id)
    }).catch(err => { if (!controller.signal.aborted) setError(err.message) })
    return () => controller.abort()
  }, [open, root, access, revision])

  useEffect(() => {
    if (!open || run === undefined) return
    const controller = new AbortController()
    readJson<CandidatePage>(path, access, controller.signal).then(page => {
      if (!controller.signal.aborted) setRows(page)
    }).catch(err => { if (!controller.signal.aborted) setError(err.message) })
    return () => controller.abort()
  }, [open, run, path, access, revision])

  async function perform(action: () => Promise<void>) {
    setError('')
    setBusy(true)
    try { await action() }
    catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }
  function selectRun(id: number) {
    setSelected([])
    setZoom(1)
    setUntimed(undefined)
    setRows(undefined)
    setRun(id)
  }

  return <details className="panel control-form historical-investigation" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Historical investigation</summary>
    {open && <>
      {!closed && <form className="control-form" onSubmit={event => {
        event.preventDefault()
        const fields = new FormData(event.currentTarget)
        void perform(async () => {
          const result = await request(root, access, undefined, searchWindow(fields))
          const created: { id: number } = await result.json()
          selectRun(created.id)
          setRevision(current => current + 1)
        })
      }}>
        <SearchWindowFields viewToken={viewToken} partial />
        <button className="primary" disabled={busy}>Search historical sightings</button>
      </form>}
      {error && <Feedback retry={() => {
        setError('')
        setRevision(n => n + 1)
      }}>{error}</Feedback>}
      {!runs && !error && <Skeleton label="historical searches" />}
      {runs?.items.length === 0 && <p>No historical searches yet.</p>}
      {!!runs?.items.length && <div className="camera-actions">
        <label>Saved search<select value={run ?? ''} disabled={busy} onChange={event => selectRun(Number(event.target.value))}>
          {runs.items.map(item => <option key={item.id} value={item.id}>{item.plate_pattern} · {new Date(item.started_at).toLocaleString()} to {new Date(item.ended_at).toLocaleString()}{item.location_name ? ` · ${item.location_name}` : ''}</option>)}
        </select></label>
        {runs.next_before !== null && <button disabled={busy} onClick={() => void perform(async () => {
          const page = await readJson<RunPage>(`${root}?before=${runs.next_before}`, access)
          setRuns({ ...page, items: [...runs.items, ...page.items] })
        })}>Older searches</button>}
        <button disabled={busy} onClick={() => setRevision(n => n + 1)}>Refresh candidates</button>
      </div>}
      {run !== undefined && !rows && !error && <Skeleton label="historical candidates" />}
      {rows?.items.length === 0 && <p>No timed sightings match this search.</p>}
      {!!rows?.items.length && <>
        <h3>Historical candidates</h3>
        {rows.items.map(item => <div className="investigation-candidate" key={item.incident_id}>
          <div>
            <strong>{item.sighting.camera}</strong>
            <p>{captureTime(item.sighting)} · {item.sighting.captured_at ? 'LIVE' : 'REPLAY'}</p>
            <p>OCR {item.sighting.raw_ocr ?? labels[item.sighting.read_status]} · {reviewLabels[item.status]}</p>
            {item.corrected_plate && <p>Reviewer correction · {item.corrected_plate}</p>}
            {item.decision_reason && <p>{item.decision_reason}</p>}
          </div>
          <button type="button" aria-pressed={selected.includes(item.incident_id)} onClick={() =>
            setSelected(current => current.includes(item.incident_id) ? current.filter(id => id !== item.incident_id)
              : [...current.slice(-1), item.incident_id])}>Compare sighting #{item.sighting.id}</button>
        </div>)}
        {rows.next_after !== null && <button disabled={busy} onClick={() => void perform(async () => {
          const page = await readJson<CandidatePage>(`${path}?after=${rows.next_after}`, access)
          setRows({ ...page, items: [...rows.items, ...page.items] })
        })}>Load more candidates</button>}
      </>}
      {run !== undefined && runs?.items.some(item => item.id === run && !item.plate_pattern.includes('?')) &&
        <LookalikeReads key={run} path={path} access={access} viewToken={viewToken} />}
      {selected.length > 0 && <section aria-label="Evidence comparison">
        <h3>Compare evidence</h3>
        <label>Image zoom <input type="range" min="1" max="3" step=".25" value={zoom}
          onChange={event => setZoom(Number(event.target.value))} /></label>
        <div className="investigation-compare">{selected.flatMap(id => {
          const item = rows?.items.find(candidate => candidate.incident_id === id)
          if (!item) return []
          return [<div className="panel control-form" key={id}>
            <h4>{item.sighting.camera} · #{item.sighting.id}</h4>
            <div className="comparison-image" style={{ '--evidence-zoom': zoom } as React.CSSProperties}>
              <EvidenceImage id={item.sighting.id} token={viewToken} kind="vehicle" />
              {item.sighting.has_plate_crop && <EvidenceImage id={item.sighting.id} token={viewToken} kind="plate" />}
            </div>
            {!closed && item.status === 'pending' && (review ? <form className="control-form" onSubmit={event => {
              event.preventDefault()
              const reason = new FormData(event.currentTarget).get('reason')
              const status = ((event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement).value
              void perform(async () => {
                const response = await request(`incidents/${id}/decision`, review.token, undefined, { status, reason })
                const result: { status: ReviewStatus; decision_reason: string } = await response.json()
                setRows(current => current && { ...current, items: current.items.map(candidate =>
                  candidate.incident_id === id ? { ...candidate, ...result } : candidate) })
                await refreshCase()
              })
            }}>
              <label>Decision reason<input name="reason" maxLength={300} required /></label>
              <div className="camera-actions">
                <button disabled={busy} value="confirmed">Confirm sighting</button>
                <button disabled={busy} value="dismissed">Dismiss sighting</button>
              </div>
            </form> : <AccessForm permission="review" label="Review access token"
              purpose="Unlock review to decide on this sighting." unlock={unlockReview} />)}
          </div>]
        })}</div>
      </section>}
      {run !== undefined && <button disabled={busy} onClick={() => void perform(async () => {
        const after = untimed?.next_after
        const page = await readJson<NonNullable<typeof untimed>>(`${path}?untimed=true${after ? `&after=${after}` : ''}`, access)
        setUntimed({ ...page, items: [...(after ? untimed!.items : []), ...page.items] })
      })}>{untimed?.next_after ? 'More untimed recordings' : 'Check untimed recordings'}</button>}
      {untimed && <section aria-label="Untimed recordings"><h3>Untimed recordings</h3>
        <p>These matches have clip offsets only and fall outside the timed review queue.</p>
        {untimed.items.length ? <ul className="case-activity">{untimed.items.map(item =>
          <li key={item.id}>{item.camera} · {captureTime(item)} · {item.raw_ocr}</li>)}</ul> : <p>No untimed matches.</p>}
      </section>}
    </>}
  </details>
}


function LookalikeReads({ path, access, viewToken }: { path: string; access: string; viewToken: string }) {
  const [open, setOpen] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<{ items: Sighting[]; truncated: boolean }>()
  const [selected, setSelected] = useState<number>()
  const [error, setError] = useState('')
  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    setError('')
    void readJson<NonNullable<typeof result>>(`${path}/lookalikes`, access, controller.signal)
      .then(data => { if (!controller.signal.aborted) setResult(data) })
      .catch(err => { if (!controller.signal.aborted) setError(err.message) })
    return () => controller.abort()
  }, [open, path, access, attempt])
  const evidence = result?.items.find(row => row.id === selected)
  return <details className="panel control-form" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Check lookalike plate reads</summary>
    {open && <>
      <p>Check reads that differ by one easily confused letter or number within this search window. Inspect the saved plate crop before opening a review.</p>
      {!result && !error && <Skeleton label="lookalike plate reads" />}
      {error && <Feedback retry={() => setAttempt(value => value + 1)}>{error}</Feedback>}
      {result && !result.items.length && <p>No lookalike reads match the search.</p>}
      {result?.truncated && <p>Showing the first 30 reads. Narrow the window to view other candidates.</p>}
      {result?.items.map(row => <div key={row.id} className="investigation-candidate">
        <div><strong>{row.normalized_plate}</strong><p>{row.camera} · {captureTime(row)} · {labels[row.read_status]}</p></div>
        <button type="button" aria-pressed={selected === row.id}
          onClick={() => setSelected(current => current === row.id ? undefined : row.id)}>Inspect lookalike #{row.id}</button>
      </div>)}
      {evidence && <div className="comparison-image">
        <EvidenceImage id={evidence.id} token={viewToken} kind="vehicle" />
        {evidence.has_plate_crop && <EvidenceImage id={evidence.id} token={viewToken} kind="plate" />}
      </div>}
    </>}
  </details>
}
