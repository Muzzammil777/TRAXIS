import { useState, type FormEvent } from 'react'
import { readJson, request } from './api'
import { Feedback, Skeleton } from './feedback'

type Preview = { days: number | null; holds: number[]; candidates?: number; protected?: number; dismissed?: number }
type Audit = { id: number; actor: string; action: string; resource_id: number | null; occurred_at: string; http_status: number | null }

export function Governance({ admin }: { admin: string }) {
  const [preview, setPreview] = useState<Preview>()
  const [audit, setAudit] = useState<Audit[]>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError('')
    setMessage('')
    try { await action() }
    catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }
  async function refresh() {
    const [counts, events] = await Promise.all([
      readJson<Preview>('admin/retention', admin, AbortSignal.timeout(8000)),
      readJson<Audit[]>('admin/audit', admin, AbortSignal.timeout(8000)),
    ])
    setPreview(counts)
    setAudit(events)
  }
  function changeHold(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const active = data.get('action') === 'place'
    const id = String(data.get('id'))
    void run(async () => {
      await request(`admin/holds/${encodeURIComponent(id)}`, admin, AbortSignal.timeout(8000), { active })
      setMessage(active ? 'Evidence hold placed.' : 'Evidence hold released.')
      await refresh()
    })
  }
  return <details className="panel control-form system-health">
    <summary>Evidence retention and access log</summary>
    <button disabled={busy} onClick={() => void run(refresh)}>Refresh retention preview and access log</button>
    {busy && !preview && <Skeleton label="retention and access log" />}
    {error && <Feedback retry={() => void run(refresh)}>{error}</Feedback>}
    {message && <Feedback tone="success" dismiss={() => setMessage('')}>{message}</Feedback>}
    {preview && <>
      <p>{preview.days ? `Preview for records older than ${preview.days} days.` : 'Set a retention window to preview candidates.'}</p>
      {preview.days && <dl className="case-summary">
        <div><dt>Candidate sightings</dt><dd>{preview.candidates}</dd></div>
        <div><dt>Protected sightings</dt><dd>{preview.protected}</dd></div>
        <div><dt>Dismissed reports</dt><dd>{preview.dismissed}</dd></div>
      </dl>}
      <p>Active holds {preview.holds.length ? preview.holds.map(id => `#${id}`).join(', ') : '· None'}</p>
    </>}
    <form className="camera-actions" onSubmit={changeHold}>
      <label>Sighting ID<input name="id" inputMode="numeric" pattern="[1-9][0-9]{0,18}" required /></label>
      <label>Hold action<select name="action"><option value="place">Place hold</option><option value="release">Release hold</option></select></label>
      <button disabled={busy}>Save hold</button>
    </form>
    {audit && <section aria-label="Access log"><h3>Recent access events</h3>
      {audit.length ? <ul className="case-activity">{audit.map(row => <li key={row.id}>
        <strong>{row.action}</strong>{row.resource_id && ` #${row.resource_id}`}
        <p>{new Date(row.occurred_at).toLocaleString()} · {row.actor} · {row.http_status ?? 'Outcome unavailable'}</p>
      </li>)}</ul> : <p>No access events recorded.</p>}
    </section>}
  </details>
}
