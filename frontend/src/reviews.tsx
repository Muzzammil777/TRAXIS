import { Feedback, Skeleton } from './feedback'
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { createPortal } from 'react-dom'
import { captureTime, labels, readJson, readWithDeadline, request, reviewLabels, timecode } from './api'
import type { ReviewStatus, Sighting } from './api'
import { confidence, EvidenceImage } from './evidence'
import { ReplayExcerpt } from './replayExcerpt'
import { AccessForm } from './operations'
import type { SightingConnection } from './caseMap'
import { IncidentAssignment } from './casework'
import { PageHeading } from './pageHeading'

type Category = 'missing' | 'flagged'
const categories = { missing: 'Reported missing', flagged: 'Flagged for operator review' }
type Incident = {
  received_at?: string
  review_overdue?: boolean
  id: number
  category: Category
  case_id: number | null
  status: ReviewStatus
  watchlist_reason: string
  reviewer: string | null
  reviewed_at: string | null
  decision_reason: string | null
  sighting: Sighting
  case_open: boolean
  verified_email_available: boolean
  notification_requested: boolean
}
type Flag = {
  id: number
  case_id: number | null
  category: Category
  plate: string
  reason: string
  active_from: string
  active_until: string | null
  retired: boolean
}
type Page<T> = { items: T[]; next_before: number | null }
const CaseMap = lazy(() => import('./caseMap'))

async function incidentPage(status: ReviewStatus, token: string, signal?: AbortSignal, before?: number): Promise<Page<Incident>> {
  const path = `incidents?status=${status}${before ? `&before=${before}` : ''}`
  return readWithDeadline(path, token, signal ?? new AbortController().signal, response => response.json())
}

function IncidentMap({ id, camera, latitude, longitude }: Sighting) {
  const entries = useMemo(() => [{ id, camera, latitude, longitude }], [id, camera, latitude, longitude])
  const selection = useMemo(() => ({ id, focus: true }), [id])
  const focusEvidence = useCallback(() => document.getElementById('selected-incident-evidence')?.focus(), [])
  if (latitude === null || longitude === null) return <p>Camera location not mapped.</p>
  return <div className="incident-map">
    <Suspense fallback={<p role="status">Loading the incident map…</p>}>
      <CaseMap label="Selected incident location" fallbackHelp="The incident evidence is still available."
        entries={entries} selection={selection} select={focusEvidence} />
    </Suspense>
  </div>
}

export function reviewText(sighting: Sighting) {
  return sighting.review_statuses?.map(status => reviewLabels[status]).join(' · ') || 'No watchlist incident'
}

export type ReviewAccess = { token: string; name: string }

function ReviewActions({ incident, access, submit }: {
  incident: Incident; access: string; submit: (value: Incident) => void
}) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function decide(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const reason = String(new FormData(event.currentTarget).get('reason'))
    const action = (event.nativeEvent as SubmitEvent).submitter?.getAttribute('value') ?? 'confirmed'
    const status = action === 'notify' ? 'confirmed' : action
    setBusy(true)
    setError('')
    try {
      const reply = await request(`incidents/${incident.id}/decision`, access, undefined,
        { status, reason, notify_owner: action === 'notify' })
      submit(await reply.json())
    } catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }
  return <form className="review-form" onSubmit={decide}>
    <label>Decision reason<textarea name="reason" required maxLength={300} /></label>
    {error && <Feedback>{error}</Feedback>}
    <div className="camera-actions">
      {incident.case_open && incident.verified_email_available && incident.sighting.observed_at &&
        <button className="primary" disabled={busy} value="notify">Confirm sighting and notify owner</button>}
      <button disabled={busy || (incident.category === 'missing' && !incident.case_open)} value="confirmed">Confirm match</button>
      <button disabled={busy} value="dismissed">Dismiss match</button>
    </div>
  </form>
}

export function Incidents({ token, review, unlockReview, openCase }: {
  token: string; review: ReviewAccess | null; unlockReview: (access: string) => Promise<void>
  openCase: (id: number, sightingId: number) => void
}) {
  const [filter, setFilter] = useState<ReviewStatus>('pending')
  const [rows, setRows] = useState<Incident[]>([])
  const [next, setNext] = useState<number | null>(null)
  const [older, setOlder] = useState(false)
  const [selected, setSelected] = useState<Incident | null>(null)
  const [error, setError] = useState('')
  const [loadingOlder, setLoadingOlder] = useState(false)
  const [newestAlert, setNewestAlert] = useState<Incident | null>(null)
  const [pendingReady, setPendingReady] = useState(false)
  const highestSeen = useRef<number | null>(null)

  function showPage(page: Page<Incident>, before?: number) {
    setRows(current => before ? [...current, ...page.items] : page.items)
    setNext(page.next_before)
    setError('')
  }

  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function refresh() {
      try {
        const pending = await incidentPage('pending', token, controller.signal)
        const current = filter === 'pending' ? pending : older ? null : await incidentPage(filter, token, controller.signal)
        if (controller.signal.aborted) return
        const newest = pending.items[0]
        if (newest && highestSeen.current !== null && newest.id > highestSeen.current) setNewestAlert(newest)
        highestSeen.current = Math.max(highestSeen.current ?? 0, newest?.id ?? 0)
        setPendingReady(true)
        if (!older && current) showPage(current)
      }
      catch (err) { if (!controller.signal.aborted) setError((err as Error).message) }
      finally { if (!controller.signal.aborted) timer = setTimeout(refresh, 3500) }
    }
    void refresh()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [filter, older, token])

  const incident = selected?.status === 'pending' ? (rows.find(item => item.id === selected.id) ?? selected) : selected
  const row = incident?.sighting
  // Priority changes presentation only. Keep the server cursor and new-alert detection in ID order.
  const queue = filter === 'pending' ? [...rows].sort((a, b) =>
    Number(b.category === 'missing') - Number(a.category === 'missing')) : rows
  return <aside className="panel incident-panel" aria-label="Incidents">
    <div className="panel-heading"><h2>Incidents</h2>
      <select aria-label="Incident status" value={filter} disabled={loadingOlder} onChange={event => {
        setRows([]); setNext(null); setSelected(null); setOlder(false)
        setPendingReady(false); setError('')
        setFilter(event.target.value as ReviewStatus)
      }}>
        <option value="pending">Pending review</option><option value="confirmed">Confirmed</option>
        <option value="dismissed">Dismissed</option>
      </select>
    </div>
    {!pendingReady && !error && <Skeleton label="incidents" />}
    {filter === 'pending' && pendingReady && (!error || rows.length > 0) && <p className={rows.length ? 'incident-body pending-count' : 'incident-body'} role="status">
      {rows.length ? `${rows.length}${next !== null ? '+' : ''} awaiting review`
        : 'No incidents awaiting review.'}
    </p>}
    {newestAlert && createPortal(<section className="watchlist-popup" aria-label="New watchlist alert">
      <p role="status"><strong>New watchlist match</strong>
        <span>{newestAlert.sighting.normalized_plate} · {newestAlert.sighting.camera}</span></p>
      <div className="camera-actions">
        <button onClick={() => {
          setSelected(newestAlert)
          setNewestAlert(null)
          setOlder(false)
          if (filter !== 'pending') { setRows([]); setNext(null) }
          setFilter('pending')
        }}>Review alert</button>
        <button onClick={() => setNewestAlert(null)}>Hide alert</button>
      </div>
    </section>, document.body)}
    {error && <Feedback tone={older ? 'error' : 'warning'}>{error}{!older && ' Retrying incident updates…'}</Feedback>}
    {rows.length ? <ul className="incident-list">{queue.map(item =>
      <li key={item.id}><button aria-pressed={selected?.id === item.id} onClick={() => {
        setSelected(item)
        if (newestAlert?.id === item.id) setNewestAlert(null)
      }}>
        <strong>{item.sighting.normalized_plate ?? item.sighting.raw_ocr}</strong>
        <span>{item.sighting.camera} · {categories[item.category]}</span>
        {filter === 'pending' && item.received_at &&
          <small>Received {Math.max(0, Math.floor((Date.now() - Date.parse(item.received_at)) / 60000))} min ago</small>}
        <span className="incident-list-time">{item.sighting.captured_at ? 'LIVE' : 'REPLAY'} · {captureTime(item.sighting)}</span>
      </button></li>)}</ul> : pendingReady && !error && filter !== 'pending' && <p className="empty">No {filter} incidents.</p>}
    {next !== null && <button className="more" disabled={loadingOlder} onClick={async () => {
      setLoadingOlder(true)
      setOlder(true)
      try { showPage(await incidentPage(filter, token, undefined, next), next) }
      catch (err) { setError((err as Error).message) }
      finally { setLoadingOlder(false) }
    }}>Load older incidents</button>}
    {incident && row && <section className="incident-body" id="selected-incident-evidence" tabIndex={-1} aria-label="Incident evidence">
      <div className="incident-title">
        <h3>Incident #{incident.id}</h3>
        <span className={`review-state ${incident.status}`}>{reviewLabels[incident.status]}</span>
      </div>
      <p>{row.camera} · {row.location ?? 'Camera location unavailable'}</p>
      <p><span className="replay">{row.captured_at ? 'LIVE' : 'REPLAY'}</span> {captureTime(row)}</p>
      <EvidenceImage key={`vehicle-${row.id}`} id={row.id} token={token} kind="vehicle" />
      {row.has_plate_crop ? <EvidenceImage key={`plate-${row.id}`} id={row.id} token={token} kind="plate" />
        : <p>No plate crop available.</p>}
      <ReplayExcerpt row={row} key={row.id} />
      <IncidentMap {...row} />
      <dl>
        <div className="ocr"><dt>Raw OCR</dt><dd>{row.raw_ocr ?? 'Unavailable'}</dd></div>
        <div><dt>OCR confidence</dt><dd>{confidence(row.ocr_confidence)}</dd></div>
        <div><dt>Plate detector</dt><dd>{confidence(row.plate_confidence)}</dd></div>
        <div><dt>Vehicle detector</dt><dd>{confidence(row.vehicle_confidence)}</dd></div>
        <div><dt>Watchlist reason</dt><dd>{incident.watchlist_reason}</dd></div>
        {incident.case_id !== null && <div><dt>Case</dt><dd>#{incident.case_id}</dd></div>}
        {incident.reviewed_at && <>
          <div><dt>Reviewed by</dt><dd>{incident.reviewer}</dd></div>
          <div><dt>Reviewed at</dt><dd>{new Date(incident.reviewed_at).toLocaleString()}</dd></div>
          <div><dt>Decision reason</dt><dd>{incident.decision_reason}</dd></div>
        </>}
      </dl>
      {incident.status === 'confirmed' && incident.case_id !== null && <div className="camera-actions">
        <button type="button" onClick={() => {
          if (incident.case_id !== null) openCase(incident.case_id, row.id)
        }}>Open case #{incident.case_id}</button>
      </div>}
      {incident.notification_requested && <p role="status">Owner notification requested. Check its status in Cases.</p>}
      {incident.status === 'pending' && incident.case_open && !incident.verified_email_available &&
        <p className="read-state uncertain">Verified owner email needed.</p>}
      {incident.status === 'pending' && incident.case_open && incident.verified_email_available && !row.observed_at &&
        <p className="read-state uncertain">Observation time needed for owner email.</p>}
      {incident.status === 'pending' && (review ? <>
        <p>Reviewing as {review.name}</p>
        {incident.review_overdue && <Feedback tone="warning">Review overdue.</Feedback>}
        <IncidentAssignment key={incident.id} id={incident.id} token={review.token} />
        <ReviewActions key={incident.id} incident={incident} access={review.token} submit={updated => {
          setSelected(updated)
          setRows(current => current.filter(item => item.id !== updated.id))
        }} />
      </> : <AccessForm permission="review" label="Review access token" purpose="Unlock incident decisions and watchlist management for this session."
        unlock={unlockReview} />)}
    </section>}
  </aside>
}

function plateObservations(ordered: Sighting[]) {
  const positions = [...ordered].reverse().flatMap(row => {
    const time = Date.parse(row.observed_at ?? row.captured_at ?? '')
    if (!Number.isFinite(time)) return []
    const reviewed = row.review_statuses?.includes('confirmed')
    const readable = row.read_status === 'readable' && !row.review_statuses?.includes('dismissed')
    const position = (reviewed || readable) && row.longitude != null && row.latitude != null
      ? [row.longitude, row.latitude] as [number, number] : null
    return [{ row, time, position }]
  })
  const entries: Sighting[] = []
  const numbers = new Map<number, number>()
  const intervals = new Map<number, string>()
  const connections: SightingConnection[] = []
  positions.forEach(({ row, time, position }, index) => {
    if (!position) return
    entries.push(row)
    numbers.set(row.id, entries.length)
    const previous = positions[index - 1]
    if (!previous?.position || previous.time === time ||
      previous.time === positions[index - 2]?.time || time === positions[index + 1]?.time) return
    const seconds = Math.floor((time - previous.time) / 1000)
    intervals.set(row.id, `${Math.floor(seconds / 60)} min ${seconds % 60} sec since pin ${entries.length - 1}`)
    if (previous.position[0] !== position[0] || previous.position[1] !== position[1])
      connections.push([previous.position, position])
  })
  return { entries, numbers, connections, intervals }
}

export function PlateSearch({ token, open }: { token: string; open: (id: number) => void }) {
  const [plate, setPlate] = useState('')
  const [rows, setRows] = useState<Sighting[]>([])
  const [searching, setSearching] = useState(false)
  const [applied, setApplied] = useState<URLSearchParams | null>(null)
  const searched = applied?.get('plate')
  const [more, setMore] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const ordered = useMemo(() => [...rows].sort((a, b) => {
    const first = a.observed_at ?? a.captured_at
    const second = b.observed_at ?? b.captured_at
    if (first && second) return Date.parse(second) - Date.parse(first) || b.id - a.id
    if (first || second) return first ? -1 : 1
    return b.id - a.id
  }), [rows])
  const { entries, numbers, connections, intervals } = useMemo(() => plateObservations(ordered), [ordered])
  const selected = entries.find(row => row.id === selectedId) ?? entries.at(-1)
  async function search(filters: URLSearchParams, before?: number) {
    setError('')
    setBusy(true)
    setSearching(!before)
    try {
      const query = new URLSearchParams(filters)
      if (before !== undefined) query.set('before', String(before))
      const items = await readJson<Sighting[]>(`sightings?${query}`, token)
      setRows(current => before ? [...current, ...items] : items)
      if (!before) setSelectedId(null)
      setApplied(filters)
      setMore(items.length === 50)
    } catch (err) { setError((err as Error).message) }
    finally { setBusy(false); setSearching(false) }
  }

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || !plate.trim()) return
    const fields = new FormData(event.currentTarget)
    const filters = new URLSearchParams({ plate: plate.trim(), limit: '50' })
    for (const name of ['start', 'end']) {
      const time = String(fields.get(name) ?? '')
      if (time) filters.set(name, new Date(time).toISOString())
    }
    const camera = String(fields.get('camera') ?? '').trim()
    if (camera) filters.set('camera', camera)
    filters.set('source', String(fields.get('source')))
    void search(filters)
  }

  return <>
    <PageHeading title="Plate search" />
    <form className="panel control-form review-search" aria-label="Plate search filters" onSubmit={apply}>
      <div className="search-fields">
        <label>Plate<input value={plate} onChange={event => setPlate(event.target.value)} maxLength={64} required /></label>
        <button className="primary" disabled={busy || !plate.trim()}>Search</button>
      </div>
      <div className="plate-search-filters">
        <label>From<input type="datetime-local" name="start" step="1" /></label>
        <label>To<input type="datetime-local" name="end" step="1" /></label>
        <label>Camera name<input name="camera" maxLength={120} /></label>
        <label>Source<select name="source" aria-label="Source" defaultValue="all">
          <option value="all">Live and replay</option><option value="live">Live only</option><option value="replay">Replay only</option>
        </select></label>
      </div>
      {error && <Feedback>{error}</Feedback>}
    </form>
    {searching && <Skeleton label="search results" />}
    {!searching && searched && ordered.length > 0 && <section className="panel control-form plate-map" aria-label="Plate sighting map">
      <h2>Plate sighting map</h2>
      {selected ? <>
        <p>Pins run from earliest to latest. {more ? 'Load the remaining results to see connections.' :
          'Dashed lines connect observations. Roads between cameras are unknown.'}</p>
        <Suspense fallback={<p role="status">Loading the map…</p>}>
          <CaseMap entries={entries} connections={more ? undefined : connections} label="Recorded camera positions"
            selection={{ id: selected.id, focus: false }} select={setSelectedId}
            fallbackHelp="Use the search results to inspect the evidence." />
        </Suspense>
        <div className="plate-map-selection">
          <div><strong>{numbers.get(selected.id)}. {selected.location ?? selected.camera}</strong>
            <p>{selected.review_statuses?.includes('confirmed') ? 'Staff confirmed' : 'OCR match · unverified'}
              {!more && intervals.has(selected.id) && ` · ${intervals.get(selected.id)}`}</p>
            <p>{selected.location && `${selected.camera} · `}{selected.captured_at ? 'LIVE' : 'REPLAY'} · {captureTime(selected)}</p>
          </div>
          <button onClick={() => open(selected.id)}>Open sighting #{selected.id}</button>
        </div>
      </> : <p>No matching sightings have both a saved camera position and a known observation time with a readable or confirmed plate.</p>}
      {entries.length > 0 && <ol className="pin-timeline" aria-label="Capture timeline">
        {entries.map((row, index) => <li key={row.id}>
          <button type="button" aria-pressed={selected?.id === row.id} onClick={() => setSelectedId(row.id)}>
            <strong>{index + 1}. {row.camera}</strong>
            <span>{captureTime(row)}</span>
            <span className={row.review_statuses?.includes('confirmed') ? 'verified' : 'candidate'}>
              {row.review_statuses?.includes('confirmed') ? 'Staff confirmed' : 'OCR match'}</span>
            {index > 0 && !more && <small>{intervals.get(row.id) ?? 'Gap or capture order uncertain'}</small>}
          </button>
        </li>)}
      </ol>}
      {entries.length > 0 && entries.length < ordered.length && <p>
        The map uses timed sightings at saved camera positions with readable or confirmed plates. The full set of matches is below.
      </p>}
    </section>}
    {!searching && applied && searched && <section className="panel list search-results" aria-label="Plate search results">
      <div className="panel-heading"><h2>Results for {searched}</h2>
        <span>{ordered.length} {ordered.length === 1 ? 'sighting' : 'sightings'}{more && ' loaded'}</span>
      </div>
      {ordered.length ? <>
      <div className="search-result-columns" aria-hidden="true"><span>Camera</span><span>Observation time</span><span>Review and OCR</span></div>
      <ul>{ordered.map(row => <li key={row.id}>
        <button className="sighting search-result-row" aria-pressed={row.id === selected?.id} onClick={() => open(row.id)}>
          <span>{numbers.has(row.id) && <span className="plate-result-pin">{numbers.get(row.id)}. </span>}
            {row.camera}<small>Sighting #{row.id} · {row.captured_at ? 'LIVE' : 'REPLAY'}</small></span>
          <span>{captureTime(row)}{!row.observed_at && !row.captured_at && <small>Clip {timecode(row.timestamp_ms)}</small>}</span>
          <span>
            <span className={row.review_statuses?.length === 1 ? `review-state ${row.review_statuses[0]}` : undefined}>
              {reviewText(row)}
            </span>
            <small className={row.read_status}>{labels[row.read_status]}</small>
          </span>
        </button>
      </li>)}</ul></> : <p className="empty">No sightings match this plate.</p>}
      {more && <button className="more" disabled={busy} onClick={() => void search(applied, rows.at(-1)?.id)}>Load older sightings</button>}
    </section>}
  </>
}

export function Watchlist({ access, unlockReview, lockReview }: {
  access: string; unlockReview: (token: string) => Promise<void>; lockReview: () => void
}) {
  const [rows, setRows] = useState<Flag[]>([])
  const [saved, setSaved] = useState('')
  const [ready, setReady] = useState(false)
  const [next, setNext] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function load(token: string, before?: number, signal?: AbortSignal) {
    const page = await readJson<Page<Flag>>(before ? `watchlist?before=${before}` : 'watchlist', token, signal)
    if (signal?.aborted) return
    setRows(current => before ? [...current, ...page.items] : page.items)
    setNext(page.next_before)
    setReady(true)
  }
  useEffect(() => {
    if (!access) return
    const controller = new AbortController()
    setBusy(true)
    void load(access, undefined, controller.signal).catch(err => {
      if (!controller.signal.aborted) setError((err as Error).message)
    }).finally(() => {
      if (!controller.signal.aborted) setBusy(false)
    })
    return () => controller.abort()
  }, [access])

  async function act(action: () => Promise<void>) {
    setBusy(true); setError('')
    try { await action() }
    catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }
  function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const values = new FormData(form)
    return act(async () => {
      const reply = await request('watchlist', access, undefined, {
        plate: values.get('plate'), reason: values.get('reason'),
        active_from: new Date(String(values.get('from'))).toISOString(),
        active_until: new Date(String(values.get('until'))).toISOString(),
      })
      const item: Flag = await reply.json()
      setRows(current => [item, ...current])
      setSaved('Plate added to watchlist.')
      form.reset()
    })
  }

  return <>
    <PageHeading title="Watchlist">{access && <button disabled={busy} onClick={() => {
      setReady(false); setSaved('')
      lockReview(); setRows([]); setNext(null); setError('')
    }}>Lock review access</button>}</PageHeading>
    {!access ? <AccessForm permission="review" label="Review access token" purpose="Unlock incident decisions and watchlist management for this session."
      unlock={unlockReview} /> : <>
      {error && <Feedback>{error}</Feedback>}
      {saved && <Feedback tone="success" dismiss={() => setSaved('')}>{saved}</Feedback>}
      <div className="watchlist-layout">
        <section className="panel list" aria-label="Watchlist entries">
          <div className="panel-heading"><h2>Watchlist entries</h2></div>
          {!ready && !rows.length ? error ? <button disabled={busy} onClick={() => void act(() => load(access))}>Retry watchlist</button>
            : <Skeleton label="watchlist" /> : rows.length ? <ul>{rows.map(item => {
            const expired = item.active_until !== null && Date.parse(item.active_until) <= Date.now()
            const status = item.retired ? 'Retired' : expired ? 'Expired'
              : Date.parse(item.active_from) > Date.now() ? 'Scheduled' : 'Active'
            return <li className="watchlist-row" key={item.id}>
              <div className="watchlist-entry-heading">
                <strong>{item.plate}</strong><span className="card-status" data-state={status}>{status}</span>
              </div>
              <small>{categories[item.category]}{item.case_id !== null && ` · Case #${item.case_id}`}</small>
              <p>{item.reason}</p>
              <small>{new Date(item.active_from).toLocaleString()} – {item.active_until
                ? new Date(item.active_until).toLocaleString() : 'Until the case closes'}</small>
              {!item.retired && !expired && item.category === 'flagged' && <button disabled={busy} onClick={() => void act(async () => {
                const reply = await request(`watchlist/${item.id}/retire`, access, undefined, {})
                const updated: Flag = await reply.json()
                setSaved('Watchlist flag retired.')
                setRows(current => current.map(entry => entry.id === updated.id ? updated : entry))
              })}>Retire flag</button>}
            </li>
          })}</ul> : <p className="empty">The watchlist is empty.</p>}
          {next !== null && <button className="more" disabled={busy} onClick={() => void act(() => load(access, next))}>Load older entries</button>}
        </section>
        <form className="panel control-form" onSubmit={event => void add(event)}>
          <h2>Flag a plate</h2>
          <label>Plate<input name="plate" required maxLength={32} /></label>
          <label>Watchlist reason<textarea name="reason" required maxLength={300} /></label>
          <label>Active from<input name="from" type="datetime-local" required /></label>
          <label>Active until<input name="until" type="datetime-local" required /></label>
          <button className="primary" disabled={busy}>Add flagged plate</button>
        </form>
      </div>
    </>}
  </>
}
