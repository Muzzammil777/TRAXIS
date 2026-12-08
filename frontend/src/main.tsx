import { useState } from 'react'
import type { FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import { labels, request as get, sightingTime } from './api'
import type { Sighting } from './api'
import { Operations, Settings, useCameras } from './operations'
import { Cases } from './cases'
import { confidence, EvidenceImage } from './evidence'
import { Incidents, PlateSearch, Watchlist, reviewText } from './reviews'
import { Traffic } from './traffic'
import './style.css'

function groupSightings(rows: Sighting[]) {
  const clips = new Map<string, Sighting[]>()
  for (const row of rows) {
    const key = row.observed_at || row.captured_at ? 'timed' : `${row.clip_sha256}/${row.camera_id ?? row.camera}`
    const group = clips.get(key) ?? []
    group.push(row)
    clips.set(key, group)
  }
  return [...clips.values()].map(group =>
    group.sort((a, b) => ((a.observed_at ?? a.captured_at) && (b.observed_at ?? b.captured_at)
      ? Date.parse((a.observed_at ?? a.captured_at)!) - Date.parse((b.observed_at ?? b.captured_at)!) : a.timestamp_ms - b.timestamp_ms)
      || a.id - b.id),
  )
}

function App() {
  const tabs = ['Operations', 'Sightings', 'Plate search', 'Cases', 'Watchlist', 'Traffic', 'Settings'] as const
  const [tab, setTab] = useState<typeof tabs[number]>('Operations')
  const [token, setToken] = useState('')
  const [rows, setRows] = useState<Sighting[]>([])
  const [selected, setSelected] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [more, setMore] = useState(false)
  const [detail, setDetail] = useState<Sighting | null>(null)
  const [trafficOpened, setTrafficOpened] = useState(false)
  const [evidenceFromTraffic, setEvidenceFromTraffic] = useState(false)
  const active = detail ?? rows.find(row => row.id === selected)
  const cameraState = useCameras(token, tab === 'Operations' || tab === 'Settings')

  async function openSighting(id: number, fromTraffic = false) {
    setError('')
    try {
      const response = await get(`sightings/${id}`, token)
      setDetail(await response.json())
      setSelected(id)
      setEvidenceFromTraffic(fromTraffic)
      setTab('Sightings')
    } catch (err) { setError((err as Error).message) }
  }

  async function load(accessToken: string, before?: number) {
    setBusy(true)
    setError('')
    try {
      const response = await get(`sightings${before ? `?before=${before}` : ''}`, accessToken)
      const items: Sighting[] = await response.json()
      setRows(previous => before ? [...previous, ...items] : items)
      setSelected(previous => before || items.some(item => item.id === previous) ? previous : items[0]?.id ?? null)
      setMore(items.length === 100)
      setToken(accessToken)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load sightings.')
    } finally {
      setBusy(false)
    }
  }

  function unlock(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const value = String(new FormData(event.currentTarget).get('token')).trim()
    if (value) void load(value)
  }

  function lock() {
    setToken('')
    setRows([])
    setSelected(null)
    setMore(false)
    setError('')
    setDetail(null)
    setTrafficOpened(false)
    setEvidenceFromTraffic(false)
    setTab('Operations')
  }

  return (
    <>
      <header className="masthead">
        <div className="identity"><strong>TRAXIS</strong></div>
        {token && <nav className="main-nav" aria-label="Workspace">{tabs.map(item =>
          <button key={item} aria-current={tab === item ? 'page' : undefined} onClick={() => {
            setError('')
            if (item === 'Traffic') setTrafficOpened(true)
            setTab(item)
          }}>{item}</button>)}</nav>}
        {token && <button onClick={lock} disabled={busy}>Lock evidence</button>}
      </header>
      <main>
        {(!token || tab === 'Sightings') && <div className="page-heading">
          <h1>Recorded sightings</h1>
          {token && evidenceFromTraffic && <button onClick={() => setTab('Traffic')}>Back to Traffic</button>}
          {token && <button onClick={() => void load(token)} disabled={busy}>{busy ? 'Loading…' : 'Refresh'}</button>}
        </div>}
        {error && <p className="notice" role="alert">{error}</p>}
        {token && (tab === 'Operations' || tab === 'Settings') && cameraState.error &&
          <p className="notice" role="status">{cameraState.error}</p>}
        {!token ? (
          <form className="panel unlock" onSubmit={unlock}>
            <h2>Unlock evidence</h2>
            <label htmlFor="token">Evidence access token</label>
            <input id="token" name="token" type="password" required autoComplete="off" />
            <button className="primary" disabled={busy}>{busy ? 'Unlocking…' : 'Unlock evidence'}</button>
          </form>
        ) : tab === 'Operations' ? <Operations token={token} cameras={cameraState.cameras} open={id => void openSighting(id)}
          incidents={<Incidents token={token} />} />
          : tab === 'Settings' ? <Settings token={token} cameras={cameraState.cameras} showOperations={() => setTab('Operations')} />
          : tab === 'Cases' ? <Cases viewToken={token} openSighting={id => void openSighting(id)} />
          : tab === 'Watchlist' ? <Watchlist />
          : tab === 'Traffic' ? null
          : tab === 'Plate search' ? <PlateSearch token={token} open={id => void openSighting(id)} /> : (
          <div className="workspace">
            <section className="panel vehicle-panel" aria-label="Selected vehicle">
              <div className="panel-heading">
                <h2>{active ? active.camera : 'Vehicle evidence'}</h2>
                {active && <span className="replay">{active.captured_at ? 'LIVE' : 'REPLAY'}</span>}
              </div>
              {active ? <EvidenceImage key={active.id} id={active.id} kind="vehicle" token={token} />
                : <div className="image-stage vehicle"><p>Process a clip from the laptop, then refresh to view its evidence.</p></div>}
              {active && <div className="capture-time">{active.observed_at || active.captured_at ? 'Captured' : 'Clip time'} <code>{sightingTime(active)}</code>
                {active.location && <span className="sighting-location">{active.location}</span>}</div>}
            </section>
            {active && (
              <aside className="panel details" aria-label="Plate evidence and observation details">
                <div className="panel-heading"><h2>Plate evidence</h2></div>
                <div className="detail-content">
                  <p className={`read-state ${active.read_status}`}>{labels[active.read_status]}</p>
                  {active.has_plate_crop
                    ? <EvidenceImage key={active.id} id={active.id} kind="plate" token={token} />
                    : <div className="image-stage plate"><p>No plate crop detected</p></div>}
                  <dl>
                    <div className="ocr"><dt>Raw OCR</dt><dd>{active.raw_ocr || 'No text returned'}</dd></div>
                    <div><dt>Normalized plate</dt><dd>{active.normalized_plate ?? 'Unavailable'}</dd></div>
                    <div><dt>OCR confidence</dt><dd>{confidence(active.ocr_confidence)}</dd></div>
                    <div><dt>Plate detector</dt><dd>{confidence(active.plate_confidence)}</dd></div>
                    <div><dt>Vehicle detector</dt><dd>{confidence(active.vehicle_confidence)}</dd></div>
                    <div><dt>Frames grouped</dt><dd>{active.frame_count}</dd></div>
                    <div><dt>Review status</dt><dd>{reviewText(active)}</dd></div>
                  </dl>
                </div>
              </aside>
            )}
            <section className="panel list" aria-label="Sighting list">
              <div className="panel-heading"><h2>Sightings</h2><span>{rows.length} loaded</span></div>
              {rows.length > 0 ? (
                groupSightings(rows).map((clip, index) => (
                  <div key={clip[0].id}>
                    {index > 0 && <p className="clip-gap">Time between these sources is unknown</p>}
                    <ul>
                      {clip.map(row => (
                        <li key={row.id}>
                          <button className="sighting" aria-pressed={selected === row.id} onClick={() => {
                            setDetail(null)
                            setSelected(row.id)
                          }}>
                            <span>{row.camera}<small>Sighting #{row.id}</small></span>
                            <code>{sightingTime(row)}</code>
                            <span>{row.normalized_plate ?? labels[row.read_status]}
                              {row.normalized_plate && row.read_status === 'uncertain' && <small>Uncertain read</small>}
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))
              ) : <p className="empty">No recorded sightings yet.</p>}
              {more && <button className="more" disabled={busy} onClick={() => void load(token, rows.at(-1)?.id)}>Load older sightings</button>}
            </section>
          </div>
        )}
        {token && trafficOpened && <div hidden={tab !== 'Traffic'}>
          <Traffic token={token} open={id => void openSighting(id, true)} />
        </div>}
      </main>
    </>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
