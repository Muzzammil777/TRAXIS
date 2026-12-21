import { Corrections } from './corrections'
import { Feedback, Activity, ActivityContext, Skeleton } from './feedback'
import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import { labels, readJson, request, sightingTime } from './api'
import type { Sighting } from './api'
import { Operations, Settings, useCameras } from './operations'
import { Cases } from './cases'
import { confidence, EvidenceImage } from './evidence'
import { Incidents, PlateSearch, Watchlist, reviewText } from './reviews'
import type { ReviewAccess } from './reviews'
import { CameraIntelligence } from './cameraIntelligence'
import { Traffic } from './traffic'
import { PageHeading } from './pageHeading'
import { StaffAccess } from './staffAccess'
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

const PhotoSearch = lazy(() => import('./photoSearch').then(module => ({ default: module.PhotoSearch })))
const DemoStory = lazy(() => import('./demo'))

function App() {
  const tabs = ['Operations', 'Sightings', 'Plate search', 'Cases', 'Watchlist', 'Traffic', 'Camera intelligence', 'Settings'] as const
  const [tab, setTab] = useState<typeof tabs[number]>('Operations')
  const [demo, setDemo] = useState(false)
  const [token, setToken] = useState('')
  const [staffLogin, setStaffLogin] = useState(false)
  const [staff, setStaff] = useState<{ token: string; roles: string[]; name: string; expiresAt: number } | null>(null)
  useEffect(() => {
    if (!staff) return
    function expired(event?: Event) {
      if (event && (event as CustomEvent<string>).detail !== staff?.token) return
      lock(false)
      setError('Your staff session expired. Sign in again.')
    }
    const timer = setTimeout(expired, Math.max(0, staff.expiresAt - Date.now()))
    window.addEventListener('traxis:session-expired', expired)
    return () => {
      clearTimeout(timer)
      window.removeEventListener('traxis:session-expired', expired)
    }
  }, [staff])
  const [showToken, setShowToken] = useState(false)
  const [admin, setAdmin] = useState('')
  const [caseAccess, setCaseAccess] = useState('')
  const [caseDestination, setCaseDestination] = useState<{ id: number; sightingId: number } | null>(null)
  const [review, setReview] = useState<ReviewAccess | null>(null)
  const session = useRef(0)
  const currentSession = session.current
  const [rows, setRows] = useState<Sighting[]>([])
  const [selected, setSelected] = useState<number | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [refreshed, setRefreshed] = useState(false)
  const [more, setMore] = useState(false)
  const [detail, setDetail] = useState<Sighting | null>(null)
  const [photoEnabled, setPhotoEnabled] = useState(false)
  const [photoOpen, setPhotoOpen] = useState(false)
  useEffect(() => {
    if (tab !== 'Plate search' || !staff?.roles.includes('case') || demo) return
    const controller = new AbortController()
    readJson<{ enabled: boolean }>('search/image', staff.token, controller.signal).then(result => {
      if (!controller.signal.aborted) setPhotoEnabled(result.enabled)
    }).catch(() => {})
    return () => controller.abort()
  }, [tab, staff, demo])
  const [searchOpened, setSearchOpened] = useState(false)
  const [fromSearch, setFromSearch] = useState(false)
  const searchScroll = useRef(0)
  const [trafficOpened, setTrafficOpened] = useState(false)
  const [evidenceFromTraffic, setEvidenceFromTraffic] = useState(false)
  const active = detail ?? rows.find(row => row.id === selected)
  const cameraState = useCameras(token, !demo && (tab === 'Operations' || tab === 'Settings' || tab === 'Camera intelligence'))

  async function openSighting(id: number, fromTraffic = false) {
    const origin = tab
    if (origin === 'Plate search') searchScroll.current = window.scrollY
    setError('')
    try {
      const sighting = await readJson<Sighting>(`sightings/${id}`, token)
      if (session.current !== currentSession) return
      setFromSearch(origin === 'Plate search')
      setDetail(sighting)
      requestAnimationFrame(() => document.querySelector<HTMLElement>('.vehicle-panel')?.focus())
      setSelected(id)
      setEvidenceFromTraffic(fromTraffic)
      setTab('Sightings')
    } catch (err) {
      if (session.current === currentSession) setError((err as Error).message)
    }
  }

  async function unlockReview(access: string) {
    const result = await readJson<{ reviewer: string }>('review/access', access)
    if (session.current === currentSession) setReview({ token: access, name: result.reviewer })
  }

  async function load(accessToken: string, before?: number) {
    setBusy(true)
    setError('')
    try {
      const items = await readJson<Sighting[]>(`sightings${before ? `?before=${before}` : ''}`, accessToken)
      if (session.current !== currentSession) return false
      setRows(previous => before ? [...previous, ...items] : items)
      setSelected(previous => before || items.some(item => item.id === previous) ? previous : items[0]?.id ?? null)
      setMore(items.length === 100)
      setToken(accessToken)
      if (token && !before) setRefreshed(true)
      return true
    } catch (err) {
      if (session.current !== currentSession) return false
      setRefreshed(false)
      setError(err instanceof Error ? err.message : 'Could not load sightings.')
      return false
    } finally {
      setBusy(false)
    }
  }

  async function unlock(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const fields = new FormData(event.currentTarget)
    if (staffLogin) {
      setBusy(true)
      setError('')
      try {
        const response = await request('staff/login', '', AbortSignal.timeout(15000), {
          email: fields.get('email'), password: fields.get('password'),
        })
        const account: { token: string; roles: string[]; name: string; expires_in: number } = await response.json()
        if (!await load(account.token)) return
        setStaff({ ...account, expiresAt: Date.now() + account.expires_in * 1000 })
        setAdmin(account.roles.includes('admin') ? account.token : '')
        setCaseAccess(account.roles.includes('case') ? account.token : '')
        setReview(account.roles.includes('review') ? { token: account.token, name: account.name } : null)
      } catch (failure) {
        setError((failure as Error).message)
      } finally { setBusy(false) }
      return
    }
    const value = String(fields.get('token')).trim()
    if (!value) {
      setError('Enter your evidence access token.')
      return
    }
    setShowToken(false)
    void load(value)
  }

  function lock(revoke = true) {
    setDemo(false)
    setPhotoEnabled(false)
    setPhotoOpen(false)
    if (revoke && staff) void request('staff/logout', staff.token, AbortSignal.timeout(8000), {}).catch(() => {})
    setStaff(null)
    session.current += 1
    setRefreshed(false)
    setToken('')
    setAdmin('')
    setCaseAccess('')
    setCaseDestination(null)
    setReview(null)
    setRows([])
    setSelected(null)
    setMore(false)
    setError('')
    setDetail(null)
    setTrafficOpened(false)
    setSearchOpened(false)
    setFromSearch(false)
    setEvidenceFromTraffic(false)
    setTab('Operations')
  }

  if (demo && token && admin) return <Suspense fallback={<main>
    <Skeleton label="fictional demo" /><button onClick={() => setDemo(false)}>Return to Settings</button>
  </main>}><DemoStory exit={() => setDemo(false)} /></Suspense>

  if (!token) {
    return (
      <main className="workspace-sign-in">
        <div className="sign-in-content">
          <header className="identity"><strong>TRAXIS</strong></header>
          <div className="sign-in-controls">
            <form className="sign-in-form" onSubmit={unlock} aria-labelledby="sign-in-title">
              <div className="sign-in-heading">
                <h1 id="sign-in-title">Unlock TRAXIS</h1>
                <p>{staffLogin ? 'Sign in with your invited staff account.' : 'Enter your evidence access token to open the control room.'}</p>
              </div>
              {staffLogin ? <>
                <div className="sign-in-field"><label htmlFor="staff-email">Staff email</label>
                  <input className="sign-in-input" id="staff-email" name="email" type="email" autoComplete="username" required /></div>
                <div className="sign-in-field"><label htmlFor="staff-password">Password</label>
                  <input className="sign-in-input" id="staff-password" name="password" type="password" autoComplete="current-password" required /></div>
              </> : <div className="sign-in-field">
                <label htmlFor="token">Evidence access token</label>
                <div className="sign-in-secret">
                  <input id="token" name="token" type={showToken ? 'text' : 'password'} required
                    autoComplete="off" autoCapitalize="off" spellCheck={false} readOnly={busy} />
                  <button type="button" aria-controls="token" disabled={busy}
                    onClick={() => setShowToken(value => !value)}>{showToken ? 'Hide token' : 'Show token'}</button>
                </div>
              </div>}
              {error && <Feedback>{error}</Feedback>}
              <button className="primary sign-in-submit" disabled={busy}>{busy ? 'Unlocking…' : staffLogin ? 'Sign in' : 'Unlock evidence'}</button>
            </form>
            <button type="button" className="staff-sign-in-switch" disabled={busy} onClick={() => {
              setError('')
              setStaffLogin(value => !value)
            }}>{staffLogin ? 'Use an access token' : 'Staff sign-in'}</button>
            <div className="sign-in-report"><a href="./report.html">Report a missing vehicle</a></div>
          </div>
        </div>
        <div className="sign-in-visual" aria-hidden="true" />
      </main>
    )
  }

  return (
    <StaffAccess.Provider value={staff}><div className="app-shell workspace-open">
      <header className="masthead">
        <div className="identity"><strong>TRAXIS</strong></div>
        <nav className="main-nav" aria-label="Workspace">{tabs.map(item =>
          <button key={item} aria-current={tab === item ? 'page' : undefined} onClick={() => {
            setError('')
            setRefreshed(false)
            if (item !== 'Cases' || tab !== 'Cases') setCaseDestination(null)
            if (item === 'Plate search') setSearchOpened(true)
            if (item === 'Traffic') setTrafficOpened(true)
            setTab(item)
          }}>{item}</button>)}</nav>
        <Activity />
        <button className="workspace-lock" onClick={() => lock()} disabled={busy}>{staff ? 'Sign out' : 'Lock workspace'}</button>
      </header>
      <main><ActivityContext.Provider value={tab}>
        {tab === 'Sightings' && <PageHeading title="Recorded sightings">
          {fromSearch && <button onClick={() => {
            setTab('Plate search')
            requestAnimationFrame(() => window.scrollTo(0, searchScroll.current))
          }}>Back to Plate search</button>}
          {evidenceFromTraffic && <button onClick={() => setTab('Traffic')}>Back to Traffic</button>}
          <button onClick={() => void load(token)} disabled={busy}>{busy ? 'Loading…' : 'Refresh'}</button>
        </PageHeading>}
        {tab === 'Sightings' && refreshed && !error && <Feedback tone="info" dismiss={() => setRefreshed(false)}>Sighting list refreshed.</Feedback>}
        {error && <Feedback>{error}</Feedback>}
        {(tab === 'Operations' || tab === 'Settings') && cameraState.error &&
          <Feedback tone="warning">{cameraState.error}</Feedback>}
        {tab === 'Operations' ? <Operations ready={cameraState.ready} token={token} cameras={cameraState.cameras} statusUnavailable={Boolean(cameraState.error)}
          open={id => void openSighting(id)}
          incidents={<Incidents token={token} review={review} unlockReview={unlockReview}
            openCase={(id, sightingId) => { setError(''); setCaseDestination({ id, sightingId }); setTab('Cases') }} />} />
          : tab === 'Settings' ? <Settings statusUnavailable={Boolean(cameraState.error)} token={token} cameras={cameraState.cameras} showOperations={() => setTab('Operations')}
            startDemo={() => setDemo(true)} admin={admin} setAdmin={value => { if (session.current === currentSession) setAdmin(value) }} />
          : tab === 'Cases' ? <Cases destination={caseDestination} clearDestination={() => setCaseDestination(null)} viewToken={token} openSighting={id => void openSighting(id)}
            review={review} unlockReview={unlockReview} token={caseAccess} setToken={value => { if (session.current === currentSession) setCaseAccess(value) }} />
          : tab === 'Watchlist' ? <Watchlist access={review?.token ?? ''} unlockReview={unlockReview} lockReview={() => setReview(null)} />
          : tab === 'Camera intelligence' ? <CameraIntelligence token={token} cameras={cameraState.cameras} />
          : tab === 'Traffic' ? null
          : tab === 'Plate search' ? null : (
          <div className="workspace evidence-workspace">
            <section className="panel list evidence-list" aria-label="Sighting list">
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
            <section tabIndex={-1} className="panel vehicle-panel" aria-label="Selected vehicle">
              <div className="panel-heading">
                <h2>{active ? active.camera : 'Vehicle evidence'}</h2>
                {active && <span className="replay">{active.captured_at ? 'LIVE' : 'REPLAY'}</span>}
              </div>
              {active ? <EvidenceImage key={active.id} id={active.id} kind="vehicle" token={token} />
                : <div className="image-stage vehicle"><p>Process a clip from the laptop, then refresh to view its evidence.</p></div>}
              {active && <div className="capture-time"><strong>Sighting #{active.id}</strong>
                <span>{active.observed_at || active.captured_at ? 'Captured' : 'Clip time'} <code>{sightingTime(active)}</code></span>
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
                  <Corrections key={active.id} id={active.id} access={review?.token} unlock={unlockReview} />
                </div>
              </aside>
            )}
          </div>
        )}
        {searchOpened && <div hidden={tab !== 'Plate search'}>
          {photoEnabled && staff?.roles.includes('case') && <nav className="camera-actions" aria-label="Vehicle search">
            <button aria-pressed={!photoOpen} onClick={() => setPhotoOpen(false)}>By plate</button>
            <button aria-pressed={photoOpen} onClick={() => setPhotoOpen(true)}>By photo</button>
          </nav>}
          {photoEnabled && photoOpen && staff?.roles.includes('case') && tab === 'Plate search'
            ? <Suspense fallback={<Skeleton label="photo search" />}>
              <PhotoSearch access={staff.token} viewToken={token} open={id => void openSighting(id)} />
            </Suspense>
            : <PlateSearch token={token} open={id => void openSighting(id)} />}
        </div>}
        {trafficOpened && <div hidden={tab !== 'Traffic'}>
          <Traffic token={token} open={id => void openSighting(id, true)} />
        </div>}
      </ActivityContext.Provider></main>
    </div></StaffAccess.Provider>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
