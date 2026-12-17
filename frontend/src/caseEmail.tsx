import { Feedback } from './feedback'
import { useEffect, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { request } from './api'
import { Timeline } from './trajectory'
import type { Observation } from './trajectory'

type EmailAttempt = {
  id: number
  requested_by: string
  recipient: string
  status: 'pending' | 'submitted' | 'failed' | 'delivered' | 'suppressed'
  detail: string | null
  delivered_at: string | null
  updated_at: string
}
type Notification = {
  id: number; sighting_id: number; requested_at: string; requested_by: string; attempts: EmailAttempt[]
}
export type CaseEmailData = {
  id: number
  owner_email: string | null
  email_verified_at: string | null
  email_verified_by: string | null
  closed_at: string | null
  closed_by: string | null
  recovery_verified_at: string | null
  recovery_reason: string | null
  notifications: Notification[]
  email_provider_configured: boolean
  timeline: Observation[]
}
const attemptLabels = { pending: 'Pending', submitted: 'Submitted', failed: 'Failed',
  delivered: 'Delivered', suppressed: 'Suppressed' }

export function CaseEmail({ record, access, viewToken, open, onChange, report, initialSightingId }: {
  record: CaseEmailData; access: string; viewToken: string; initialSightingId?: number
  open: (id: number) => void; onChange: (record: CaseEmailData) => void; report: ReactNode
}) {
  const [email, setEmail] = useState(record.owner_email ?? '')
  const [verified, setVerified] = useState(false)
  const [notices, setNotices] = useState(record.notifications)
  const [closing, setClosing] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const path = `cases/${record.id}`
  const pending = notices.some(item => item.attempts[0]?.status === 'pending' || item.attempts[0]?.status === 'submitted')
  const inactive = record.closed_at !== null

  useEffect(() => {
    if (!pending || !record.email_provider_configured || busy) return
    const controller = new AbortController()
    const timer = setInterval(async () => {
      try {
        const reply = await request(path, access, controller.signal)
        const data: CaseEmailData = await reply.json()
        if (!controller.signal.aborted) setNotices(data.notifications)
      } catch { /* The manual refresh remains available when the network drops. */ }
    }, 4000)
    return () => { clearInterval(timer); controller.abort() }
  }, [access, busy, path, pending, record.email_provider_configured])

  async function act(resource?: string, data?: object) {
    setError('')
    setBusy(true)
    try {
      if (resource && data) await request(`${path}/${resource}`, access, undefined, data)
      const reply = await request(path, access)
      const result: CaseEmailData = await reply.json()
      setNotices(result.notifications)
      if (resource === 'owner-email' || resource === 'owner-email/verify') {
        setEmail(result.owner_email ?? '')
        setVerified(false)
      }
      if (result.closed_at) setClosing(false)
      onChange(result)
    } catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }

  function closeCase(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    void act('close', {
      verified_at: new Date(String(data.get('recovered'))).toISOString(),
      reason: data.get('reason'),
    })
  }

  function notifyAction(sighting: Observation) {
    if (inactive || notices.some(item => item.sighting_id === sighting.id)) return null
    if (!record.email_verified_at) return <small>Verified owner email needed.</small>
    if (!sighting.observed_at) return <small>Observation time needed for owner email.</small>
    return <button disabled={busy} onClick={() => void act(`sightings/${sighting.id}/notify`, {})}>Notify owner</button>
  }

  return <>
    {error && <Feedback>{error}</Feedback>}
    <Timeline entries={record.timeline} open={open} token={viewToken} actions={notifyAction} details={report}
      initialSightingId={initialSightingId} />
    <section className="case-email-section" aria-label="Owner email">
      <h3>Owner email</h3>
      {record.email_verified_at
        ? <p>Verified by {record.email_verified_by} on {new Date(record.email_verified_at).toLocaleString()}.</p>
        : <p>Verified owner email needed.</p>}
      {!inactive ? <>
        <form className="case-email-form" onSubmit={event => {
          event.preventDefault()
          void act('owner-email', { email })
        }}>
          <label>Email address<input type="email" required value={email} maxLength={254} onChange={event => {
            setEmail(event.target.value)
            setVerified(false)
          }} /></label>
          <button disabled={busy || !email || email === record.owner_email}>Save email</button>
        </form>
        {record.owner_email && email === record.owner_email && !record.email_verified_at &&
          <form className="case-email-form" onSubmit={event => {
            event.preventDefault()
            void act('owner-email/verify', { email, verified })
          }}>
            <label className="checkbox"><input type="checkbox" required checked={verified}
              onChange={event => setVerified(event.target.checked)} /> I verified this email address with the owner.</label>
            <button disabled={busy || !verified}>Verify owner email</button>
          </form>}
      </> : record.owner_email && <p>{record.owner_email}</p>}
    </section>
    <section className="case-email-section" aria-label="Notification history">
      <div className="incident-title"><h3>Notification history</h3>
        <button disabled={busy} onClick={() => void act()}>Refresh email status</button>
      </div>
      {pending && !record.email_provider_configured && <p>The email provider is awaiting configuration.</p>}
      {notices.length ? <ul className="email-notices">{notices.map(item => {
        const latest = item.attempts[0]
        return <li key={item.id}>
          <strong>Sighting #{item.sighting_id} · {attemptLabels[latest.status]}</strong>
          <p>Requested by {item.requested_by} · {new Date(item.requested_at).toLocaleString()}</p>
          <ol>{item.attempts.map(attempt => <li key={attempt.id}>
            <span>{attemptLabels[attempt.status]} · {new Date(attempt.updated_at).toLocaleString()} · {attempt.recipient}</span>
            {attempt.detail && <small>{attempt.detail}</small>}
          </li>)}</ol>
          {!inactive && record.email_verified_at && (latest.status === 'failed' || latest.status === 'suppressed') &&
            <button disabled={busy} onClick={() => void act(`notifications/${item.id}/retry`, { attempt_id: latest.id })}>
              {latest.status === 'failed' ? 'Retry failed email' : 'Notify owner at verified address'}
            </button>}
        </li>
      })}</ul> : <p>No owner notifications yet.</p>}
    </section>
    <section className="case-email-section" aria-label="Verified recovery">
      <h3>Verified recovery</h3>
      {inactive ? <>
        <p>Case closed by {record.closed_by} on {new Date(record.closed_at!).toLocaleString()}.</p>
        <p>Recovery verified on {new Date(record.recovery_verified_at!).toLocaleString()}.</p>
        <p>{record.recovery_reason}</p>
      </> : closing ? <form className="case-email-form" onSubmit={closeCase}>
        <label>Recovery verified at<input type="datetime-local" name="recovered" required /></label>
        <label>Recovery explanation<textarea name="reason" maxLength={300} required /></label>
        <p>Closing the case stops new missing-vehicle alerts and suppresses unsent owner email.</p>
        <div className="camera-actions">
          <button type="button" disabled={busy} onClick={() => setClosing(false)}>Cancel</button>
          <button className="primary" disabled={busy}>Confirm recovery and close</button>
        </div>
      </form> : <button disabled={busy} onClick={() => setClosing(true)}>Record recovery and close case</button>}
    </section>
  </>
}
