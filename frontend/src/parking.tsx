import { useState } from 'react'
import type { FormEvent } from 'react'
import { readJson, request } from './api'
import { Feedback } from './feedback'

export function ParkingSettings({ admin, cameras }: { admin: string; cameras: readonly { id: number; name: string; source_type: string }[] }) {
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  async function setBaseline(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const fields = new FormData(form)
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await request('admin/parking', admin, undefined, {
        name: fields.get('name'), capacity: Number(fields.get('capacity')), occupied: Number(fields.get('occupied')),
        camera_ids: fields.getAll('gate').map(Number), gates_verified: fields.has('verified'),
      })
      form.reset()
      setMessage('Parking baseline recorded.')
    } catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  return <details className="panel control-form">
    <summary>Parking monitoring</summary>
    <p>Record an on-site count while every entrance and exit is running with a calibrated direction line. Saving the same area name establishes a new baseline.</p>
    {error && <Feedback>{error}</Feedback>}
    {message && <Feedback tone="success" dismiss={() => setMessage('')}>{message}</Feedback>}
    <form className="control-form" onSubmit={setBaseline}>
      <label>Parking area name<input name="name" required maxLength={80} /></label>
      <div className="form-fields">
        <label>Capacity<input name="capacity" type="number" min="1" max="100000" required /></label>
        <label>Occupied spaces now<input name="occupied" type="number" min="0" max="100000" required /></label>
      </div>
      <label>Gate cameras<select name="gate" multiple required>
        {cameras.filter(camera => camera.source_type === 'mjpeg').map(camera =>
          <option value={camera.id} key={camera.id}>{camera.name}</option>)}
      </select></label>
      <label className="checkbox"><input name="verified" type="checkbox" required /> Every entrance and exit is covered and directions have been verified.</label>
      <button className="primary" disabled={busy}>Record parking baseline</button>
    </form>
  </details>
}

type Occupancy = { id: number; name: string; capacity: number; estimated_occupied: number | null
  available_spaces: number | null; reason: string | null; baseline_at: string }
type Forecast = { slot: string; weeks: number; estimate: number | null; low: number | null; high: number | null }

export function TrafficEstimates({ token, query }: { token: string; query: string }) {
  const [parking, setParking] = useState<Occupancy[]>()
  const [forecast, setForecast] = useState<Forecast>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const params = new URLSearchParams(query)
  const replay = params.get('mode') === 'replay'

  async function load() {
    const end = params.get('end')
    setBusy(true)
    setError('')
    try {
      const [areas, baseline] = await Promise.all([
        readJson<Occupancy[]>('traffic/parking', token),
        !replay && end ? readJson<Forecast>(`traffic/forecast?after=${encodeURIComponent(end)}`, token) : null,
      ])
      setParking(areas)
      if (baseline) setForecast(baseline)
    } catch (failure) { setError((failure as Error).message) }
    finally { setBusy(false) }
  }

  return <section className="panel traffic-panel" aria-label="Parking and traffic forecasts">
    <h2>Parking and traffic forecasts</h2>
    {error && <Feedback retry={() => void load()}>{error}</Feedback>}
    <button disabled={busy} onClick={() => void load()}>{busy ? 'Loading estimates…' : 'Load parking and forecast'}</button>
    {parking && (parking.length ? <ul className="case-activity">{parking.map(area => <li key={area.id}>
      <strong>{area.name}</strong>
      {area.reason ? <p>Estimate unavailable. {area.reason}</p>
        : <p>{area.available_spaces} estimated open spaces · {area.estimated_occupied} occupied of {area.capacity}</p>}
      <small>Starting count · {new Date(area.baseline_at).toLocaleString()}</small>
    </li>)}</ul> : <p>No parking starting counts have been recorded.</p>)}
    {forecast && <>
      <h3>Weekly traffic baseline</h3>
      <p>{new Date(forecast.slot).toLocaleString()} · One-hour estimate from {forecast.weeks} comparable weeks.</p>
      {forecast.estimate !== null ? <p>{forecast.estimate} expected passages · Observed range {forecast.low}–{forecast.high}</p>
        : <p>At least three comparable weeks with running camera coverage are needed.</p>}
    </>}
  </section>
}
