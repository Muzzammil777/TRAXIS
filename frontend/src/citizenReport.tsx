import { Feedback } from './feedback'
import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import { localDateTime, request } from './api'
import { PageHeading } from './pageHeading'
import './style.css'

function CitizenReport() {
  const draftId = useRef('')
  const [receipt, setReceipt] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      draftId.current ||= crypto.randomUUID()
      const reply = await request('citizen-reports', '', undefined, {
        receipt: draftId.current,
        plate: fields.get('plate'),
        vehicle_description: fields.get('vehicle_description'),
        last_seen_at: new Date(String(fields.get('last_seen_at'))).toISOString(),
        last_known_location: fields.get('last_known_location'),
        owner_contact: fields.get('owner_contact'),
      })
      const result: { receipt: string } = await reply.json()
      setReceipt(result.receipt)
    } catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  return <>
    <header className="masthead">
      <div className="identity"><strong>TRAXIS</strong></div>
      <a href="./">Staff dashboard</a>
    </header>
    <main className="citizen-page">
      <PageHeading title="Report a missing vehicle" />
      {receipt ? <section className="panel control-form" role="status">
        <h2>Report received</h2>
        <p>Case staff will review your submission. Keep this reference if you need to follow up.</p>
        <strong className="report-reference">{receipt}</strong>
        <button onClick={() => { draftId.current = ''; setReceipt('') }}>Submit another report</button>
      </section> : <>
        <p>Case staff use these details to review your report and contact you. If you need an emergency response, contact your local emergency services.</p>
        <form className="panel control-form" onSubmit={submit}>
          <div className="form-fields">
            <label>Registration plate<input name="plate" required maxLength={32} pattern="[A-Za-z0-9 \-]+" /></label>
            <label>Last seen time<input name="last_seen_at" type="datetime-local" required max={localDateTime(new Date().toISOString())} /></label>
          </div>
          <label>Vehicle description<textarea name="vehicle_description" required maxLength={300}
            placeholder="Make, model, colour, and identifying details" /></label>
          <label>Last known location<input name="last_known_location" required maxLength={300} /></label>
          <label>Phone or email<input name="owner_contact" required maxLength={300} autoComplete="off" /></label>
          {error && <Feedback>{error}</Feedback>}
          <button className="primary" disabled={busy}>{busy ? 'Submitting…' : 'Submit report'}</button>
        </form>
      </>}
    </main>
  </>
}

createRoot(document.getElementById('root')!).render(<CitizenReport />)
