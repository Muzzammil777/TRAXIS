import { Feedback } from './feedback'
import { lazy, Suspense, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import { localDateTime, request } from './api'
import { CitizenTracking } from './citizenTracking'
import type { CitizenLanguage } from './citizenTracking'
import { PageHeading } from './pageHeading'
import './style.css'

const LocationPicker = lazy(() => import('./locationPicker'))

if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  void navigator.serviceWorker.register('./citizen-sw.js').catch(() => {})
}

function CitizenReport() {
  const draftId = useRef('')
  const [language, setLanguage] = useState<CitizenLanguage>('en')
  const [showMap, setShowMap] = useState(false)
  const [pin, setPin] = useState<[number, number]>()
  const [tracking, setTracking] = useState(false)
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
        last_known_location: String(fields.get('last_known_location')).slice(0, pin ? 245 : 300) +
          (pin ? ` (${pin[1].toFixed(5)}, ${pin[0].toFixed(5)})` : ''),
        owner_contact: fields.get('owner_contact'),
      })
      const result: { receipt: string } = await reply.json()
      setReceipt(result.receipt)
    } catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  const tamil = language === 'ta'
  return <div lang={language}>
    <header className="masthead">
      <div className="identity"><strong>TRAXIS</strong></div>
      <div className="camera-actions">
        <label>{tamil ? 'மொழி' : 'Language'} <select aria-label="Language" value={language}
          onChange={event => setLanguage(event.target.value as CitizenLanguage)}>
          <option value="en">English</option><option value="ta">தமிழ்</option>
        </select></label>
        <a href="./">{tamil ? 'அலுவலர் தளம்' : 'Staff dashboard'}</a>
      </div>
    </header>
    <main className="citizen-page">
      <PageHeading title={tamil ? 'காணாமல் போன வாகனத்தைப் புகாரளிக்கவும்' : 'Report a missing vehicle'}>
        <button onClick={() => setTracking(current => !current)}>{tracking ? (tamil ? 'புதிய புகார்' : 'New report')
          : (tamil ? 'புகார் நிலையைக் காண்க' : 'Track a report')}</button>
      </PageHeading>
      {tracking ? <CitizenTracking language={language} reference={receipt} /> : receipt ? <section className="panel control-form" role="status">
        <h2>{tamil ? 'புகார் பெறப்பட்டது' : 'Report received'}</h2>
        <p>{tamil ? 'உங்கள் புகாரை அலுவலர் பரிசீலிப்பார். இந்தக் குறிப்பு எண்ணை வைத்திருக்கவும்.' : 'Case staff will review your submission. Keep this reference if you need to follow up.'}</p>
        <strong className="report-reference">{receipt}</strong>
        <button onClick={() => { draftId.current = ''; setReceipt(''); setPin(undefined); setShowMap(false) }}>{tamil ? 'மற்றொரு புகார்' : 'Submit another report'}</button>
      </section> : <>
        <p>{tamil ? 'இந்தத் தகவல்களைப் பயன்படுத்தி அலுவலர் உங்களைத் தொடர்புகொள்வார். அவசர உதவிக்கு உள்ளூர் அவசர சேவையை அணுகவும்.' : 'Case staff use these details to review your report and contact you. If you need an emergency response, contact your local emergency services.'}</p>
        <form className="panel control-form" onSubmit={submit}>
          <div className="form-fields">
            <label>{tamil ? 'வாகனப் பதிவு எண்' : 'Registration plate'}<input name="plate" required maxLength={32} pattern="[A-Za-z0-9 \-]+" /></label>
            <label>{tamil ? 'கடைசியாகப் பார்த்த நேரம்' : 'Last seen time'}<input name="last_seen_at" type="datetime-local" required max={localDateTime(new Date().toISOString())} /></label>
          </div>
          <label>{tamil ? 'வாகன விவரம்' : 'Vehicle description'}<textarea name="vehicle_description" required maxLength={300}
            placeholder="Make, model, colour, and identifying details" /></label>
          <label>{tamil ? 'கடைசியாகத் தெரிந்த இடம்' : 'Last known location'}<input name="last_known_location" required maxLength={300} /></label>
          <button type="button" onClick={() => setShowMap(current => !current)}>{tamil ? 'கடைசியாகப் பார்த்த இடத்தைக் குறிக்கவும்' : 'Mark last-seen location on map'}</button>
          {showMap && <Suspense fallback={<p role="status">Loading location map…</p>}>
            <LocationPicker longitude={pin?.[0].toString() ?? ''} latitude={pin?.[1].toString() ?? ''} onPick={setPin} />
          </Suspense>}
          {pin && <button type="button" onClick={() => setPin(undefined)}>{tamil ? 'இடக் குறியை அகற்றவும்' : 'Clear location pin'}</button>}
          <label>{tamil ? 'தொலைபேசி அல்லது மின்னஞ்சல்' : 'Phone or email'}<input name="owner_contact" required maxLength={300} autoComplete="off" /></label>
          {error && <Feedback>{error}</Feedback>}
          <button className="primary" disabled={busy}>{tamil ? (busy ? 'அனுப்பப்படுகிறது…' : 'புகாரை அனுப்பவும்') : busy ? 'Submitting…' : 'Submit report'}</button>
        </form>
      </>}
    </main>
  </div>
}

createRoot(document.getElementById('root')!).render(<CitizenReport />)
