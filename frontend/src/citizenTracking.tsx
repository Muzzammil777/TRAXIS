import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Feedback } from './feedback'
import { readJson, request } from './api'

const translations = {
  en: {
    title: 'Track a missing vehicle report', reference: 'Report reference', contact: 'Email used in the report',
    code: 'Verification code', email: 'Email a code', verify: 'Verify and view progress', received: 'Report received',
    case_open: 'Case opened', case_closed: 'Case closed', review_complete: 'Report review complete',
    locked: 'Enter the reference and six-digit code. Ask case staff for a code if you supplied a phone number.',
    queued: 'If the reference and email match, a code will be sent.',
    unavailable: 'Online tracking is unavailable. Contact case staff.',
    add: 'Send an update', note: 'Details for case staff', kind: 'Update type', more_information: 'Additional information',
    withdrawal_requested: 'Request withdrawal', recovery_requested: 'Report possible recovery', signOut: 'Sign out of report',
    progress: 'Report progress', failure: 'The request failed. Check your details and try again.', sent: 'Your update was received.',
  },
  ta: {
    title: 'காணாமல் போன வாகனப் புகாரைக் கண்காணிக்கவும்', reference: 'புகார் குறிப்பு எண்', contact: 'புகாரில் அளித்த மின்னஞ்சல்',
    code: 'சரிபார்ப்புக் குறியீடு', email: 'குறியீட்டை மின்னஞ்சலில் அனுப்பவும்', verify: 'சரிபார்த்து நிலையைக் காண்க',
    received: 'புகார் பெறப்பட்டது', case_open: 'வழக்கு திறக்கப்பட்டது', case_closed: 'வழக்கு முடிக்கப்பட்டது',
    review_complete: 'புகார் பரிசீலனை முடிந்தது',
    locked: 'புகார் எண்ணையும் ஆறு இலக்கக் குறியீட்டையும் உள்ளிடவும். தொலைபேசி எண்ணை அளித்தவர்கள் அலுவலரிடம் குறியீட்டைப் பெறலாம்.',
    queued: 'புகார் எண்ணும் மின்னஞ்சலும் பொருந்தினால் குறியீடு அனுப்பப்படும்.',
    unavailable: 'இணைய வழிக் கண்காணிப்பு கிடைக்கவில்லை. அலுவலரைத் தொடர்புகொள்ளவும்.',
    add: 'புதிய தகவலை அனுப்பவும்', note: 'அலுவலருக்கான விவரங்கள்', kind: 'தகவல் வகை',
    more_information: 'கூடுதல் தகவல்', withdrawal_requested: 'புகாரைத் திரும்பப் பெறக் கோரிக்கை',
    recovery_requested: 'வாகனம் கிடைத்த தகவல்', signOut: 'புகாரிலிருந்து வெளியேறவும்',
    progress: 'புகார் நிலை', failure: 'விவரங்களைச் சரிபார்த்து மீண்டும் முயற்சிக்கவும்.', sent: 'உங்கள் தகவல் பெறப்பட்டது.',
  },
} as const
export type CitizenLanguage = keyof typeof translations
type Progress = {
  receipt: string; phase: 'received' | 'case_open' | 'case_closed' | 'review_complete';
  updates: ('more_information' | 'withdrawal_requested' | 'recovery_requested')[]
}

export function CitizenTracking({ language, reference }: { language: CitizenLanguage; reference: string }) {
  const t = translations[language]
  const [availability, setAvailability] = useState<{ enabled: boolean; email: boolean }>()
  const [attachment, setAttachment] = useState(false)
  const [receipt, setReceipt] = useState(reference)
  const [email, setEmail] = useState('')
  const [token, setToken] = useState('')
  const [report, setReport] = useState<Progress>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(false)
  const [info, setInfo] = useState<'queued' | 'sent'>()

  useEffect(() => {
    const controller = new AbortController()
    readJson<{ enabled: boolean; email: boolean }>('citizen/availability', '', controller.signal)
      .then(data => { if (!controller.signal.aborted) setAvailability(data) })
      .catch(() => { if (!controller.signal.aborted) setError(true) })
    return () => controller.abort()
  }, [])

  async function perform(action: () => Promise<void>) {
    setBusy(true)
    setError(false)
    setInfo(undefined)
    try { await action() }
    catch { setError(true) }
    finally { setBusy(false) }
  }

  function verify(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const code = new FormData(event.currentTarget).get('code')
    void perform(async () => {
      const response = await request('citizen/verification/confirm', '', undefined, { receipt: receipt.trim(), code })
      const session: { token: string } = await response.json()
      setReport(await readJson<Progress>('citizen/status', session.token))
      setToken(session.token)
    })
  }

  function update(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)
    void perform(async () => {
      await request('citizen/updates', token, undefined, { kind: data.get('kind'), note: data.get('note') })
      setReport(await readJson<Progress>('citizen/status', token))
      form.reset()
      setInfo('sent')
    })
  }

  function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)
    void perform(async () => {
      await request('citizen/attachments', token, undefined, data)
      setAttachment(true)
      form.reset()
    })
  }

  return <section className="panel control-form" aria-label={t.title}>
    <h2>{t.title}</h2>
    {error && <Feedback>{t.failure}</Feedback>}
    {info && <Feedback tone="info">{t[info]}</Feedback>}
    {availability?.enabled === false && <p>{t.unavailable}</p>}
    {availability?.enabled && !report && <>
      <p>{t.locked}</p>
      <form className="control-form" onSubmit={verify}>
        <label>{t.reference}<input value={receipt} maxLength={36} required onChange={event => setReceipt(event.target.value)} /></label>
        <label>{t.code}<input name="code" autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{6}" required /></label>
        <button className="primary" disabled={busy}>{t.verify}</button>
      </form>
      {availability.email && <form className="control-form" onSubmit={event => {
        event.preventDefault()
        void perform(async () => {
          await request('citizen/verification/email', '', undefined, { receipt: receipt.trim(), email })
          setInfo('queued')
        })
      }}>
        <label>{t.contact}<input type="email" value={email} maxLength={254} required onChange={event => setEmail(event.target.value)} /></label>
        <button disabled={busy || !receipt.trim()}>{t.email}</button>
      </form>}
    </>}
    {report && <>
      <h3>{t.progress}</h3>
      <p role="status">{t[report.phase]}</p>
      {!!report.updates.length && <ul>{report.updates.map(kind => <li key={kind}>{t[kind]}</li>)}</ul>}
      {(report.phase === 'received' || report.phase === 'case_open') && <form className="control-form" onSubmit={update}>
        <label>{t.kind}<select name="kind">
          <option value="more_information">{t.more_information}</option>
          <option value="withdrawal_requested">{t.withdrawal_requested}</option>
          <option value="recovery_requested">{t.recovery_requested}</option>
        </select></label>
        <label>{t.note}<textarea name="note" maxLength={300} required /></label>
        <button disabled={busy}>{t.add}</button>
      </form>}
      {(report.phase === 'received' || report.phase === 'case_open') && <form className="control-form" onSubmit={upload}>
        <label>{language === 'ta' ? 'இணைப்பு வகை' : 'Attachment type'}<select name="kind">
          <option value="vehicle_photo">{language === 'ta' ? 'வாகனப் படம்' : 'Vehicle photo'}</option>
          <option value="document_scan">{language === 'ta' ? 'ஆவணப் படம்' : 'Document scan'}</option>
        </select></label>
        <label>{language === 'ta' ? 'படத்தைத் தேர்ந்தெடுக்கவும்' : 'Choose attachment image'}<input
          name="image" type="file" accept="image/jpeg,image/png,image/webp" required /></label>
        <button disabled={busy}>{language === 'ta' ? 'படத்தை அனுப்பவும்' : 'Upload attachment'}</button>
        {attachment && <p role="status">{language === 'ta' ? 'படம் பெறப்பட்டது.' : 'Attachment received.'}</p>}
      </form>}
      <button disabled={busy} onClick={() => {
        const current = token
        setToken('')
        setReport(undefined)
        setInfo(undefined)
        setAttachment(false)
        void request('citizen/status', current, undefined, undefined, 'DELETE').catch(() => {})
      }}>{t.signOut}</button>
    </>}
  </section>
}
