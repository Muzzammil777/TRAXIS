import { Feedback, Skeleton } from './feedback'
import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { captureTime, readJson, readWithDeadline, request } from './api'
import { AccessForm } from './operations'
import { CaseDiary, ShiftHandover } from './casework'
import { CaseEmail } from './caseEmail'
import { downloadRedactedCase, printRedactedCase } from './caseExport'
import type { CaseEmailData } from './caseEmail'
import type { Observation } from './trajectory'
import { HistoricalInvestigation, SearchWindowFields, searchWindow } from './investigations'
import type { ReviewAccess } from './reviews'
import { CitizenInbox } from './citizenInbox'
import { ReporterUpdates } from './reporterUpdates'
import { PageHeading } from './pageHeading'
import { EvidenceRedaction } from './evidenceRedaction'

type CaseRecord = CaseEmailData & {
  id: number
  plate: string
  vehicle_description: string
  reported_at: string
  last_known_location: string
  last_known_at?: string | null
  owner_contact: string
  contact_verified_at: string
  last_verified_sighting: Observation | null
}

type CaseSummary = Pick<CaseRecord, 'id' | 'plate' | 'reported_at' | 'last_known_location' | 'closed_at'>

export function Cases({ openSighting, viewToken, token, setToken, destination, clearDestination, review, unlockReview }: {
  openSighting: (id: number) => void; viewToken: string; token: string; setToken: (value: string) => void
  review: ReviewAccess | null; unlockReview: (token: string) => Promise<void>
  destination: { id: number; sightingId: number } | null; clearDestination: () => void
}) {
  const [ready, setReady] = useState(false)
  const [opening, setOpening] = useState(false)
  const [createdId, setCreatedId] = useState<number | null>(null)
  const [records, setRecords] = useState<CaseSummary[]>([])
  const [nextBefore, setNextBefore] = useState<number | null>(null)
  const [record, setRecord] = useState<CaseRecord | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(Boolean(token))

  const [filters, setFilters] = useState('')

  async function loadCases(access: string, before?: number, signal?: AbortSignal, criteria = filters) {
    const params = new URLSearchParams(criteria)
    if (before) params.set('before', String(before))
    const page = await readWithDeadline<{ items: CaseSummary[]; next_before: number | null }>(
      params.size ? `cases?${params}` : 'cases', access, signal ?? new AbortController().signal, response => response.json())
    if (signal?.aborted) return
    setFilters(criteria)
    setRecords(previous => before ? [...previous, ...page.items] : page.items)
    setReady(true)
    setNextBefore(page.next_before)
  }

  useEffect(() => {
    if (!token) return
    const controller = new AbortController()
    setBusy(true)
    setError('')
    async function openLinkedCase() {
      if (!destination) return
      const detail = await readWithDeadline<CaseRecord>(`cases/${destination.id}`, token,
        controller.signal, response => response.json())
      if (!controller.signal.aborted) setRecord(detail)
    }
    void Promise.allSettled([loadCases(token, undefined, controller.signal), openLinkedCase()]).then(results => {
      if (controller.signal.aborted) return
      const failed = results.find(result => result.status === 'rejected')
      if (failed) setError(failed.reason instanceof Error ? failed.reason.message : 'Could not load cases.')
      setBusy(false)
    })
    return () => controller.abort()
  }, [token, destination])

  async function perform(action: () => Promise<void>) {
    setBusy(true)
    setError('')
    try { await action() }
    catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }

  function openCase(id: number) {
    setOpening(true)
    setRecord(null)
    return perform(async () => {
      setRecord(await readJson<CaseRecord>(`cases/${id}`, token))
    }).finally(() => setOpening(false))
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const element = event.currentTarget
    const form = new FormData(element)
    return perform(async () => {
      const reply = await request('cases', token, undefined, {
          plate: form.get('plate'), vehicle_description: form.get('vehicle_description'),
          reported_at: new Date(String(form.get('reported_at'))).toISOString(),
          last_known_location: form.get('last_known_location'), owner_contact: form.get('owner_contact'),
          contact_verified: form.has('contact_verified'), investigation: searchWindow(form),
      })
      const created: CaseRecord = await reply.json()
      const { id, plate, reported_at, last_known_location, closed_at } = created
      if (!filters) setRecords(previous => [{ id, plate, reported_at, last_known_location, closed_at }, ...previous])
      setRecord(created)
      setCreatedId(created.id)
      element.reset()
    })
  }

  return <>
    <PageHeading title="Missing vehicle cases">
      {token && <button disabled={busy} onClick={() => {
        setReady(false); setCreatedId(null); setFilters('')
        clearDestination(); setToken(''); setRecords([]); setRecord(null); setNextBefore(null); setError('')
      }}>Lock cases</button>}
    </PageHeading>
    {!token ? <AccessForm permission="case" label="Case staff access token" purpose="Unlock cases and private owner details for this session." unlock={async access => {
      await readJson('cases', access)
      setBusy(true)
      setToken(access)
    }} /> : <>
    {error && <Feedback>{error}</Feedback>}
    {createdId && <Feedback tone="success" dismiss={() => setCreatedId(null)}>Case #{createdId} opened.</Feedback>}
    <ShiftHandover token={token} openCase={id => void openCase(id)} />
    <CitizenInbox access={token} viewToken={viewToken} onCaseOpened={id => void perform(async () => {
      await loadCases(token)
      setRecord(await readJson<CaseRecord>(`cases/${id}`, token))
    })} />
    <div className="cases-layout">
      <div className="cases-sidebar">
        <section className="panel list case-list" aria-label="Saved cases">
          <div className="panel-heading"><h2>Saved cases</h2>
            <button disabled={busy} onClick={() => void perform(() => loadCases(token))}>Refresh</button>
          </div>
          <form className="control-form case-filters" onSubmit={event => {
            event.preventDefault()
            const fields = new FormData(event.currentTarget)
            const params = new URLSearchParams()
            const plate = String(fields.get('plate') ?? '').trim()
            if (plate) params.set('plate', plate)
            if (fields.get('status')) params.set('status', String(fields.get('status')))
            void perform(() => loadCases(token, undefined, undefined, params.toString()))
          }}>
            <label>Filter by plate<input name="plate" maxLength={32} /></label>
            <label>Case status<select name="status"><option value="">All cases</option>
              <option value="open">Open</option><option value="closed">Closed</option></select></label>
            <button disabled={busy}>Filter cases</button>
            {filters && <button type="reset" disabled={busy} onClick={() =>
              void perform(() => loadCases(token, undefined, undefined, ''))}>Clear filters</button>}
          </form>
          {!ready && busy && !records.length ? <Skeleton label="cases" /> : records.length ? <ul>
            {records.map(item => <li key={item.id}>
              <button className="sighting case-row" aria-pressed={record?.id === item.id} disabled={busy}
                onClick={() => void openCase(item.id)}>
                <span>Case #{item.id} · {item.plate}{item.closed_at && ' · Closed'}
                  <small>Last reported location · {item.last_known_location}</small></span>
                <time dateTime={item.reported_at}>{new Date(item.reported_at).toLocaleString()}</time>
              </button>
            </li>)}
          </ul> : ready && !error && <p className="empty">{filters ? 'No matching cases.' : 'No cases have been opened yet.'}</p>}
          {nextBefore !== null && <button className="more" disabled={busy}
            onClick={() => void perform(() => loadCases(token, nextBefore))}>Load older cases</button>}
        </section>
        <details className="panel control-form case-record">
          <summary>Find by case ID</summary>
          <form className="case-lookup" onSubmit={event => {
            event.preventDefault()
            void openCase(Number(new FormData(event.currentTarget).get('id')))
          }}>
            <label>Case ID<input name="id" type="number" min="1" step="1" required /></label>
            <button disabled={busy}>Retrieve case</button>
          </form>
        </details>
      </div>
      <div className="cases-workspace">
        <details className="panel case-intake" open={!record}>
          <summary>Open a case</summary>
          <form className="control-form" onSubmit={event => void submit(event)}>
            <div className="form-fields">
              <label>Plate<input name="plate" required maxLength={32} /></label>
              <label>Reported time<input name="reported_at" type="datetime-local" required /></label>
            </div>
            <label>Vehicle description<textarea name="vehicle_description" required maxLength={300} /></label>
            <div className="form-field">
              <label>Last reported location<input name="last_known_location" aria-describedby="reported-location-hint"
                required maxLength={300} /></label>
              <small id="reported-location-hint">Location supplied when the vehicle was reported missing.</small>
            </div>
            <label>Owner contact<input name="owner_contact" required maxLength={300} /></label>
            <label className="checkbox"><input name="contact_verified" type="checkbox" required /> I verified the owner contact.</label>
            <SearchWindowFields viewToken={viewToken} />
            <button className="primary" disabled={busy}>Open case</button>
          </form>
        </details>
        {record ? <section className="panel control-form case-record">
          <div className="case-record-heading">
            <div><h2>Case #{record.id}</h2><strong>{record.plate}</strong></div>
            <span className="card-status" data-state={record.closed_at ? 'Closed' : 'Open'}>
              {record.closed_at ? 'Closed' : 'Open'}
            </span>
          </div>
          <dl className="case-summary">
            <div><dt>Last reported location</dt><dd>{record.last_known_location}
              {record.last_known_at && <><br />{new Date(record.last_known_at).toLocaleString()}</>}</dd></div>
            <div><dt>Last verified camera sighting</dt><dd>{record.last_verified_sighting ? <>
              {record.last_verified_sighting.capture_order_uncertain ? <>Multiple sightings share the latest timestamp<br /></> : <>
                {record.last_verified_sighting.camera}<br />
                {record.last_verified_sighting.location ?? 'Camera location unavailable'}<br />
              </>}
              {captureTime(record.last_verified_sighting)}
            </> : 'No confirmed camera sighting yet'}</dd></div>
          </dl>
          <div>
            <div className="camera-actions">
              <button type="button" onClick={() => downloadRedactedCase(record)}>Download redacted summary</button>
              <button type="button" onClick={() => printRedactedCase(record)}>Print redacted summary</button>
            </div>
            <p>Includes confirmed sighting times, but no plates, locations, images, or owner details.</p>
          </div>
          <EvidenceRedaction key={record.id} record={record} token={token} />
          <HistoricalInvestigation key={record.id} caseId={record.id} closed={Boolean(record.closed_at)}
            access={token} viewToken={viewToken} review={review} unlockReview={unlockReview}
            refreshCase={async () => {
              const updated = await readJson<CaseRecord>(`cases/${record.id}`, token)
              setRecord(current => current?.id === updated.id ? updated : current)
            }} />
          <ReporterUpdates key={`updates-${record.id}`} path={`cases/${record.id}`} issueCode={`cases/${record.id}`} token={token} />
          <CaseDiary key={record.id} id={record.id} token={token} closed={Boolean(record.closed_at)}
            sightings={record.timeline} openSighting={openSighting} />
          <CaseEmail key={record.id} record={record} access={token} viewToken={viewToken} open={openSighting}
            initialSightingId={destination?.id === record.id ? destination.sightingId : undefined}
            report={<dl className="case-summary">
              <div><dt>Vehicle</dt><dd>{record.vehicle_description}</dd></div>
              <div><dt>Reported</dt><dd>{new Date(record.reported_at).toLocaleString()}</dd></div>
              <div><dt>Owner contact</dt><dd>{record.owner_contact}</dd></div>
              <div><dt>Contact verified</dt><dd>{new Date(record.contact_verified_at).toLocaleString()}</dd></div>
            </dl>}
            onChange={updated => {
              setRecord(current => current?.id === updated.id ? { ...current, ...updated } : current)
              setRecords(current => current.map(item => item.id === updated.id ? { ...item, closed_at: updated.closed_at } : item))
            }} />
        </section> : opening || (destination && busy) ? <Skeleton label="case details" />
          : <p className="panel empty">Select a saved case to see sightings and evidence.</p>}
      </div>
    </div>
    </>}
  </>
}
