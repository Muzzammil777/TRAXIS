import { Feedback, Skeleton } from './feedback'
import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { ReporterUpdates } from './reporterUpdates'
import { SearchWindowFields, searchWindow } from './investigations'
import { readJson, request } from './api'

type Report = {
  id: number
  receipt: string
  plate: string
  vehicle_description: string
  last_seen_at: string
  last_known_location: string
  owner_contact: string
  submitted_at: string
}

export function CitizenInbox({ access, viewToken, onCaseOpened }: { access: string; viewToken: string; onCaseOpened: (id: number) => void }) {
  const [rows, setRows] = useState<Report[] | null>(null)
  const [next, setNext] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const [open, setOpen] = useState(false)

  async function load(signal?: AbortSignal, before?: number) {
    setBusy(true)
    setError('')
    try {
      const page = await readJson<{ items: Report[]; next_before: number | null }>(
        before === undefined ? 'citizen-reports' : `citizen-reports?before=${before}`, access, signal)
      if (signal?.aborted) return
      setRows(current => before === undefined ? page.items : [...current ?? [], ...page.items])
      setNext(page.next_before)
    } catch (failure) {
      if (!signal?.aborted) setError((failure as Error).message)
    } finally {
      if (!signal?.aborted) setBusy(false)
    }
  }

  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    void load(controller.signal)
    return () => controller.abort()
  }, [access, open])

  async function act(event: FormEvent<HTMLFormElement>, id: number, action: 'open-case' | 'dismiss') {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    setStatus('')
    try {
      const path = `citizen-reports/${id}/${action}`
      if (action === 'open-case') {
        const reply = await request(path, access, undefined, { contact_verified: fields.has('verified'), investigation: searchWindow(fields) })
        const result: { case_id: number } = await reply.json()
        setStatus(`Opened case #${result.case_id}.`)
        onCaseOpened(result.case_id)
      } else {
        await request(path, access, undefined, { reason: fields.get('reason') })
        setStatus('Report dismissed.')
      }
      setRows(current => current?.filter(row => row.id !== id) ?? null)
    } catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  return <details className="panel control-form citizen-inbox" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Citizen reports</summary>
    <button disabled={busy} onClick={() => void load()}>Refresh reports</button>
    {error && <Feedback>{error}</Feedback>}
    {status && <Feedback tone="success" dismiss={() => setStatus('')}>{status}</Feedback>}
    {open && !rows && !error && <Skeleton label="reports" />}
    {!error && rows?.length === 0 && <p>No reports awaiting review.</p>}
    {rows?.map(row => <details className="citizen-report-review" key={row.id}>
      <summary><strong>{row.plate}</strong> · {row.last_known_location}
        <small>Received {new Date(row.submitted_at).toLocaleString()}</small></summary>
      <dl className="case-summary">
        <div><dt>Reference</dt><dd className="report-reference">{row.receipt}</dd></div>
        <div><dt>Vehicle</dt><dd>{row.vehicle_description}</dd></div>
        <div><dt>Last seen</dt><dd>{new Date(row.last_seen_at).toLocaleString()}</dd></div>
        <div><dt>Contact supplied</dt><dd>{row.owner_contact}</dd></div>
        <div><dt>Submitted</dt><dd>{new Date(row.submitted_at).toLocaleString()}</dd></div>
      </dl>
      <ReporterUpdates path={`reports/${row.id}`} issueCode={`reports/${row.id}`} token={access} />
      <div className="settings-grid">
        <form className="control-form" onSubmit={event => void act(event, row.id, 'open-case')}>
          <label className="checkbox"><input name="verified" type="checkbox" required /> I verified the owner contact.</label>
          <SearchWindowFields viewToken={viewToken} />
          <button className="primary" disabled={busy}>Open case from report</button>
        </form>
        <form className="control-form" onSubmit={event => void act(event, row.id, 'dismiss')}>
          <label>Dismissal reason<input name="reason" required maxLength={300} /></label>
          <button disabled={busy}>Dismiss report</button>
        </form>
      </div>
    </details>)}
    {next !== null && <button disabled={busy} onClick={() => void load(undefined, next)}>Load older reports</button>}
  </details>
}
