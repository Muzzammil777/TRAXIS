import { Feedback, Skeleton } from './feedback'
import { lazy, Suspense, useCallback, useContext, useEffect, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { labels, localDateTime, readJson, readWithDeadline, request, sightingTime } from './api'
import type { Sighting } from './api'
import { StaffAccess } from './staffAccess'
import { CameraCalibration } from './cameraIntelligence'
import { ParkingSettings } from './parking'
import { EvaluationWorkspace } from './evaluation'
import { Governance } from './governance'
import { SystemHealth, workerLabels } from './systemHealth'
import { CameraRegistration } from './cameraRegistration'
import type { Point } from './locationPicker'
import { PageHeading } from './pageHeading'

const LocationPicker = lazy(() => import('./locationPicker'))

type CameraMode = 'stopped' | 'test' | 'running'
type Camera = {
  id: number
  name: string
  location_id: number
  location: string
  source_type: 'replay' | 'mjpeg' | 'phone'
  sample_hz: number
  revision: number
  mode: CameraMode
  source_ref?: string
  recording_started_at?: string | null
  status?: 'stopped' | 'waiting' | 'connecting' | 'running' | 'tested' | 'ended' | 'stale' | 'unavailable'
  sequence?: number
  run_id?: string
  has_image?: boolean
  frame_at?: string | null
  frame_age_ms?: number | null
  worker_status?: string
  reason?: keyof typeof feedReasons | null
  malformed_frames?: number
  reconnects?: number
  rate_hz?: number
  mean_delay_ms?: number | null
  processed?: number
  dropped?: number
}

type Location = { id: number; name: string }
type CameraLink = { from_camera_id: number; to_camera_id: number; from_camera: string; to_camera: string }
const feedReasons = {
  invalid_source: 'Check the stream address or laptop source alias.',
  unreachable: 'The laptop could not reach the camera.',
  unauthorized: 'The camera rejected the stream credentials.',
  no_frame: 'The stream stopped delivering new MJPEG frames.',
  replay_unavailable: 'The laptop could not open or decode the replay.',
  preview_timeout: 'The worker stopped sending previews.',
}
const states = {
  stopped: 'Stopped', connecting: 'Connecting', running: 'Running', waiting: 'Waiting for laptop',
  tested: 'Frame received', ended: 'ENDED', stale: 'STALE', unavailable: 'Unavailable',
}

export function AccessForm({ label, purpose, unlock, permission }: {
  label: string; purpose: string; unlock: (token: string) => Promise<void>; permission: 'case' | 'admin' | 'review'
}) {
  const staff = useContext(StaffAccess)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const token = staff?.token ?? String(new FormData(event.currentTarget).get('token')).trim()
    setBusy(true)
    setError('')
    try { await unlock(token) } catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }
  if (staff && !staff.roles.includes(permission)) return <p className="empty">Your staff account lacks this permission.</p>
  return <form className="panel unlock" onSubmit={submit}>
    <p>{purpose}</p>
    {staff ? <p>Signed in with a staff account.</p> :
      <label>{label}<input type="password" name="token" autoComplete="off" required /></label>}
    {error && <Feedback>{error}</Feedback>}
    <button className="primary" disabled={busy}>{busy ? 'Unlocking…' : 'Unlock'}</button>
  </form>
}

export function useCameras(token: string, enabled: boolean) {
  const [ready, setReady] = useState(false)
  const [cameras, setCameras] = useState<Camera[]>([])
  const [error, setError] = useState('')
  useEffect(() => {
    if (!token) {
      setReady(false)
      setCameras([])
      setError('')
    }
    if (!token || !enabled) return
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function poll() {
      let delay = 450
      try {
        const rows = await readWithDeadline<Camera[]>('operations', token, controller.signal, response => response.json())
        if (controller.signal.aborted) return
        setReady(true)
        setCameras(rows)
        setError('')
      } catch {
        delay = 1500
        if (!controller.signal.aborted) setError('Camera status is unavailable. Retrying automatically…')
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(poll, delay)
      }
    }
    void poll()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [token, enabled])
  return { cameras, error, ready }
}

function Preview({ camera, token }: { camera: Camera; token: string }) {
  const [url, setUrl] = useState('')
  const [failed, setFailed] = useState(false)
  const { id, sequence, has_image: hasImage } = camera
  const latestSequence = useRef(sequence)
  useEffect(() => { latestSequence.current = sequence }, [sequence])
  useEffect(() => {
    if (!hasImage) {
      setUrl('')
      setFailed(false)
      return
    }
    let timer: ReturnType<typeof setTimeout>
    let displayedSequence: number | undefined
    let loaded = false
    const controller = new AbortController()
    async function load() {
      let delay = 250
      const requestedSequence = latestSequence.current
      try {
        if (!loaded || requestedSequence !== displayedSequence) {
          const data = await readWithDeadline(`cameras/${id}/preview`, token, controller.signal, response => response.blob())
          if (controller.signal.aborted) return
          setUrl(URL.createObjectURL(data))
          setFailed(false)
          displayedSequence = requestedSequence
          loaded = true
        }
      } catch {
        delay = 1000
        if (!controller.signal.aborted) setFailed(true)
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(load, delay)
      }
    }
    // Keep one fetch in flight even if newer frame numbers arrive.
    void load()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [id, token, hasImage])
  useEffect(() => () => { if (url) URL.revokeObjectURL(url) }, [url])
  return <>
    <div className="image-stage vehicle camera-preview">
      {hasImage && url ? <img src={url} alt={`${camera.name} camera frame`} /> :
        <p>{failed ? 'Preview unavailable. Retrying…' : 'Waiting for a camera frame'}</p>}
    </div>
    {failed && url && <Feedback tone="warning">Last frame shown. Retrying preview…</Feedback>}
  </>
}

function CameraTile({ camera, token, focus, focused = false, statusUnavailable = false }: {
  camera: Camera; token: string; focus?: () => void; focused?: boolean; statusUnavailable?: boolean
}) {
  const status = statusUnavailable ? 'stale' : camera.status ?? 'waiting'
  return <section className={focused ? 'panel camera-panel camera-focused' : 'panel camera-panel'} aria-label={camera.name}>
    <div className="panel-heading">
      <div><h2 title={camera.name}>{camera.name}</h2><small title={camera.location}>{camera.location} · Camera #{camera.id}</small></div>
      <div className="feed-labels">
        <span className="replay">{camera.source_type === 'phone' ? 'PHONE' : camera.source_type === 'mjpeg' ? 'LIVE' : 'REPLAY'}</span>
        {states[status] && <span className={`feed-status ${status}`}>{states[status]}</span>}
      </div>
    </div>
    <div className="camera-stage">
      {camera.source_type === 'phone' ? <p>Phone source. Preview disabled.</p>
        : <Preview camera={camera} token={token} key={`${camera.revision}:${camera.run_id ?? ''}`} />}
      {focus && <button type="button" className="camera-focus" aria-label={focused ? 'Back to camera grid' : `Focus ${camera.name}`}
        onClick={focus}>{focused ? 'Back to grid' : 'Focus'}</button>}
    </div>
    {camera.reason && <p className="feed-reason">{feedReasons[camera.reason]}</p>}
    <div className="camera-stats">
      <span>Last frame <code>{camera.frame_at ? new Date(camera.frame_at).toLocaleTimeString() : '—'}</code></span>
      <span>Frame age <code>{camera.frame_age_ms != null ? `${(camera.frame_age_ms / 1000).toFixed(1)} s` : '—'}</code></span>
      <span>Processing <code>{camera.rate_hz != null ? `${camera.rate_hz.toFixed(2)} / ${camera.sample_hz} fps` : '—'}</code></span>
      <span>Mean delay <code>{camera.mean_delay_ms != null ? `${Math.round(camera.mean_delay_ms)} ms` : '—'}</code></span>
    </div>
  </section>
}

function RecentSightings({ camera, token, open }: { camera: Camera; token: string; open: (id: number) => void }) {
  const [rows, setRows] = useState<Sighting[] | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function load() {
      try {
        const data = await readWithDeadline<Sighting[]>(`sightings?camera_id=${camera.id}&limit=8`, token,
          controller.signal, response => response.json())
        if (controller.signal.aborted) return
        setRows(data.sort((a, b) => a.clip_sha256 === b.clip_sha256
          ? b.timestamp_ms - a.timestamp_ms || b.id - a.id
          : (b.captured_at ?? '').localeCompare(a.captured_at ?? '') || b.id - a.id))
        setFailed(false)
      } catch {
        if (!controller.signal.aborted) setFailed(true)
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(load, 2500)
      }
    }
    void load()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [camera.id, token])
  return <div className="recent-camera">
    <h3>{camera.name}</h3>
    {failed && <Feedback tone="warning">Recent sightings unavailable. Retrying…</Feedback>}
    {rows?.length ? <ul>{rows.map(row =>
      <li key={row.id}><button className="sighting" onClick={() => open(row.id)}>
        <span>Sighting #{row.id}</span><code>{sightingTime(row)}</code><span>
          {row.normalized_plate ?? labels[row.read_status]}
          {row.read_status === 'uncertain' && <small>Uncertain read</small>}
        </span>
      </button></li>)}</ul> : !failed && (rows ? <p>No sightings yet.</p> : <Skeleton label="recent sightings" />)}
  </div>
}

export function Operations({ token, cameras, open, incidents, ready, statusUnavailable }: {
  token: string; cameras: Camera[]; open: (id: number) => void; incidents: ReactNode; ready: boolean; statusUnavailable: boolean
}) {
  const [location, setLocation] = useState('')
  const [source, setSource] = useState('')
  const [columns, setColumns] = useState('2')
  const [focusedId, setFocusedId] = useState<number | null>(null)
  const [locations, setLocations] = useState<Location[]>([])
  useEffect(() => {
    const controller = new AbortController()
    request('operations/locations', token, controller.signal)
      .then(response => response.json()).then(setLocations).catch(() => {})
    return () => controller.abort()
  }, [token, cameras.length])
  const visible = cameras.filter(camera =>
    (!location || String(camera.location_id) === location) && (!source || (source === 'live' ? camera.source_type !== 'replay' : camera.source_type === source)))
  const focused = visible.find(camera => camera.id === focusedId)
  const shown = focused ? [focused] : visible
  const running = shown.filter(camera => camera.status === 'running').length
  const offline = shown.filter(camera => camera.status === 'stale' || camera.status === 'unavailable').length
  const cameraView = useRef<HTMLSelectElement>(null)
  const wall = useRef<HTMLDivElement>(null)
  const [fullscreen, setFullscreen] = useState(false)
  useEffect(() => {
    function changed() { setFullscreen(document.fullscreenElement === wall.current) }
    document.addEventListener('fullscreenchange', changed)
    return () => document.removeEventListener('fullscreenchange', changed)
  }, [])

  function toggleFullscreen() {
    if (document.fullscreenElement === wall.current) void document.exitFullscreen().catch(() => {})
    else void wall.current?.requestFullscreen().catch(() => {})
  }

  function changeView(id: number | null) {
    setFocusedId(id)
    cameraView.current?.focus({ preventScroll: true })
  }

  return <>
    <div className="page-heading"><h1>Operations</h1></div>
    <section className="panel monitor-bar" aria-label="Camera wall controls">
      <p className="monitor-summary"><strong>{!ready ? 'Camera wall' : <>{shown.length} {shown.length === 1 ? 'camera' : 'cameras'}</>}</strong>
        {shown.length > 0 && !statusUnavailable && <><span className="monitor-running">{running} running</span>
          {offline > 0 && <span className="monitor-offline">{offline} stale or unavailable</span>}</>}
      </p>
      {cameras[0]?.worker_status && !statusUnavailable &&
        <small>Worker · {workerLabels[cameras[0].worker_status]}</small>}
      <div className="monitor-controls">
        <label className="wall-columns">Columns <select disabled={Boolean(focused)} value={columns}
          onChange={event => setColumns(event.target.value)}>
          <option>1</option><option>2</option><option>3</option>
        </select></label>
        <label className="location-filter">Locations <select value={location} onChange={event => {
          setLocation(event.target.value)
          setFocusedId(null)
        }}>
          <option value="">All locations</option>
          {locations.map(({ id, name }) => <option value={id} key={id}>{name}</option>)}
        </select></label>
        <label>Camera source <select value={source} onChange={event => {
          setSource(event.target.value)
          setFocusedId(null)
        }}>
          <option value="">Live and replay</option><option value="live">Live only</option>
          <option value="mjpeg">MJPEG only</option><option value="phone">Phone only</option>
          <option value="replay">Replay only</option>
        </select></label>
        <label>Camera view <select ref={cameraView} value={focused?.id ?? ''} onChange={event =>
          setFocusedId(event.target.value ? Number(event.target.value) : null)}>
          <option value="">Camera grid</option>
          {visible.map(camera => <option key={camera.id} value={camera.id}>{camera.name} · #{camera.id}</option>)}
        </select></label>
      </div>
    </section>
    <div className="operations-layout"><div className="monitoring-wall" ref={wall}>
      {ready && Boolean(shown.length) && document.fullscreenEnabled &&
        <button className="monitor-fullscreen" onClick={toggleFullscreen}>{fullscreen ? 'Exit monitor fullscreen' : 'Fullscreen cameras'}</button>}
      {!ready ? !statusUnavailable && <Skeleton layout="wall" label="camera wall" /> : shown.length ? <>
      <div data-columns={columns} className={focused ? 'camera-wall camera-wall-focused' : 'camera-wall'}>{shown.map(camera =>
        <CameraTile key={camera.id} camera={camera} token={token} focused={camera.id === focused?.id} statusUnavailable={statusUnavailable}
          focus={() => changeView(focused ? null : camera.id)} />)}</div>
      <section className="panel recent">
        <div className="panel-heading"><h2>Recent sightings</h2></div>
        <div data-columns={columns} className={focused ? 'recent-grid recent-grid-focused' : 'recent-grid'}>{shown.map(camera =>
          <RecentSightings key={camera.id} {...{ camera, token, open }} />)}</div>
      </section>
    </> : !statusUnavailable && <p className="panel empty">{cameras.length ? 'No cameras match these filters.'
      : 'Register a camera in Settings to see its preview here.'}</p>}</div>
      {incidents}
    </div>
  </>
}

export function Settings({ token, cameras, statusUnavailable, showOperations, admin, setAdmin, startDemo }: {
  token: string; cameras: Camera[]; statusUnavailable: boolean; showOperations: () => void; admin: string; setAdmin: (value: string) => void; startDemo: () => void
}) {
  const [locations, setLocations] = useState<Location[]>([])
  const [ready, setReady] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [saved, setSaved] = useState('')
  const [configs, setConfigs] = useState<Camera[]>([])
  const [links, setLinks] = useState<CameraLink[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [deleteId, setDeleteId] = useState<number | null>(null)
  const [locationName, setLocationName] = useState('')
  const [coordinates, setCoordinates] = useState({ latitude: '', longitude: '' })
  const [showMap, setShowMap] = useState(false)
  const pickLocation = useCallback(([longitude, latitude]: Point, label?: string) => {
    setCoordinates({ latitude: latitude.toFixed(6), longitude: longitude.toFixed(6) })
    if (label) setLocationName(current => current.trim() ? current : label.slice(0, 120))
  }, [])

  function resetLocation() {
    setLocationName('')
    setCoordinates({ latitude: '', longitude: '' })
    setShowMap(false)
  }

  async function removeCamera(id: number) {
    setBusy(true)
    setError('')
    try {
      await request(`cameras/${id}`, admin, undefined, undefined, 'DELETE')
      setConfigs(previous => previous.filter(camera => camera.id !== id))
      setDeleteId(null)
      setSaved('Camera deleted.')
    } catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }
  async function reload(role: string, signal?: AbortSignal) {
    const [places, cameraList, connections] = await Promise.all([
      readJson<Location[]>('locations', role, signal),
      readJson<Camera[]>('cameras', role, signal),
      readJson<CameraLink[]>('camera-links', role, signal),
    ])
    if (signal?.aborted) return
    setLocations(places)
    setConfigs(cameraList)
    setLinks(connections)
    setReady(true)
  }
  useEffect(() => {
    if (!admin) return
    const controller = new AbortController()
    void reload(admin, controller.signal).catch(err => {
      if (!controller.signal.aborted) setError((err as Error).message)
    })
    return () => controller.abort()
  }, [admin, attempt])
  async function save(path: string, body?: object, reset?: HTMLFormElement) {
    setBusy(true)
    setError('')
    try {
      await request(path, admin, undefined, body, body ? 'POST' : 'DELETE')
      await reload(admin)
      setSaved('Settings updated.')
      reset?.reset()
    } catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }
  return <>
    <PageHeading title="Settings">{admin && <button onClick={() => {
      setReady(false); setSaved('')
      setAdmin(''); setError(''); setConfigs([]); setLocations([]); setLinks([]); setDeleteId(null)
      resetLocation()
    }}>Lock settings</button>}</PageHeading>
    {!admin ? <AccessForm permission="admin" label="Administrator access token" purpose="Unlock camera and location settings for this session." unlock={async role => {
      await readJson('locations', role)
      setAdmin(role)
    }} /> : <>
      <section className="panel control-form" aria-label="Presentation">
        <h2>Presentation</h2>
        <p>Walk through a fictional recovery case with four bundled cameras and three presenter decisions.</p>
        <button role="switch" aria-checked="false" disabled={busy} onClick={startDemo}>Demo Mode</button>
      </section>
      <SystemHealth admin={admin} />
      <Governance admin={admin} />
      <ParkingSettings admin={admin} cameras={configs} />
      <EvaluationWorkspace key={admin} admin={admin} />
      {saved && <Feedback tone="success" dismiss={() => setSaved('')}>{saved}</Feedback>}
      {error && <Feedback retry={!ready ? () => {
        setError(''); setAttempt(value => value + 1)
      } : undefined}>{error}</Feedback>}
      {!ready ? !error && <Skeleton layout="settings" label="settings" /> : <>
      <div className="settings-grid settings-setup">
        <section className="settings-column" aria-labelledby="settings-locations">
          <h2 id="settings-locations">Locations</h2>
          <form className="panel control-form" onReset={resetLocation} onSubmit={event => {
            event.preventDefault()
            const fields = new FormData(event.currentTarget)
            const latitude = fields.get('latitude')
            const longitude = fields.get('longitude')
            void save('locations', { name: fields.get('name'), latitude: latitude ? Number(latitude) : null,
              longitude: longitude ? Number(longitude) : null }, event.currentTarget)
          }}>
            <h2>Add location</h2>
            <label>Location name<input name="name" value={locationName} onChange={event => setLocationName(event.target.value)}
              required maxLength={120} /></label>
            <button type="button" aria-expanded={showMap} onClick={() => setShowMap(value => !value)}>
              {showMap ? 'Hide location map' : 'Find location on map'}
            </button>
            {showMap && <Suspense fallback={<p role="status">Loading the location map…</p>}>
              <LocationPicker {...coordinates} onPick={pickLocation} />
            </Suspense>}
            <fieldset className="connection-fields">
              <legend>Camera plot coordinates (optional)</legend>
              <label>Latitude<input name="latitude" type="number" step="any" min="-90" max="90" value={coordinates.latitude}
                onChange={event => setCoordinates({ ...coordinates, latitude: event.target.value })} /></label>
              <label>Longitude<input name="longitude" type="number" step="any" min="-180" max="180" value={coordinates.longitude}
                onChange={event => setCoordinates({ ...coordinates, longitude: event.target.value })} /></label>
            </fieldset>
            <button className="primary" disabled={busy}>Add location</button>
          </form>
          <section className="panel control-form" aria-label="Rename a location">
            <h2>Rename a location</h2>
            <form className="control-form" onSubmit={event => {
              event.preventDefault()
              const fields = new FormData(event.currentTarget)
              void save(`locations/${fields.get('id')}/name`, { name: fields.get('new-name') }, event.currentTarget)
            }}>
              <label>Location <select name="id" aria-label="Location" required>
                {locations.map(place => <option key={place.id} value={place.id}>{place.name}</option>)}
              </select></label>
              <label>New location name <input name="new-name" required maxLength={120} /></label>
              <button disabled={busy || !locations.length}>Rename location</button>
            </form>
            <p>Past sightings keep the location name recorded at capture.</p>
          </section>
        </section>
        <section className="settings-column" aria-labelledby="settings-camera-setup">
          <h2 id="settings-camera-setup">Camera setup</h2>
          <CameraRegistration token={admin} locations={locations} save={async body => {
            await request('cameras', admin, undefined, body)
            if (body.start) showOperations()
            else {
              await reload(admin)
              setSaved('Camera registered.')
            }
          }} />
          <section className="panel control-form" aria-label="Camera connections">
            <h2>Camera connections</h2>
            <p>Add a connection in each permitted direction. Cases use these links to check coverage between sightings.</p>
            <form className="camera-actions" onSubmit={event => {
              event.preventDefault()
              const fields = new FormData(event.currentTarget)
              void save('camera-links', { from_camera_id: Number(fields.get('from')),
                to_camera_id: Number(fields.get('to')) }, event.currentTarget)
            }}>
              <label>From camera <select name="from" required defaultValue="">
                <option value="" disabled>Choose camera</option>
                {configs.map(camera => <option key={camera.id} value={camera.id}>{camera.name} (#{camera.id})</option>)}
              </select></label>
              <label>To camera <select name="to" required defaultValue="">
                <option value="" disabled>Choose camera</option>
                {configs.map(camera => <option key={camera.id} value={camera.id}>{camera.name} (#{camera.id})</option>)}
              </select></label>
              <button disabled={busy || configs.length < 2}>Add connection</button>
            </form>
            {links.length ? <ul className="camera-links">{links.map(link => <li
              key={`${link.from_camera_id}-${link.to_camera_id}`}>
              <span>{link.from_camera} (#{link.from_camera_id}) → {link.to_camera} (#{link.to_camera_id})</span>
              <button disabled={busy} onClick={() => void save(`camera-links/${link.from_camera_id}/${link.to_camera_id}`)}>
                Remove</button>
            </li>)}</ul> : <p>No camera connections configured.</p>}
          </section>
        </section>
      </div>
      <section className="settings-cameras" aria-labelledby="configured-camera-heading">
        <h2 id="configured-camera-heading">Configured cameras</h2>
        {configs.length ? <div className="camera-wall">{configs.map(config => {
            const live = cameras.find(camera => camera.id === config.id && camera.revision === config.revision)
            return <article className="panel camera-control" key={config.id}>
              <CameraTile statusUnavailable={statusUnavailable} camera={live ? { ...live, name: config.name, location: config.location } : config} token={token} />
              <div className="camera-control-body">
                <p>{config.source_ref}</p>
                {live && <small>Reconnects {live.reconnects ?? '—'} · Malformed frames {live.malformed_frames ?? '—'} · Dropped samples {live.dropped ?? '—'}</small>}
                <details className="panel camera-details">
                  <summary>Edit camera</summary>
                  <form className="control-form" aria-label="Camera details" onSubmit={event => {
                    event.preventDefault()
                    const fields = new FormData(event.currentTarget)
                    void save(`cameras/${config.id}/details`, { name: fields.get('name'),
                      location_id: Number(fields.get('location')) })
                  }}>
                    <label>Camera name <input name="name" key={config.name} defaultValue={config.name} required maxLength={120} /></label>
                    <label>Location <select name="location" key={config.location_id} defaultValue={config.location_id} required>
                      {locations.map(place => <option key={place.id} value={place.id}>{place.name}</option>)}
                    </select></label>
                    <button disabled={busy}>Save camera details</button>
                  </form>
                </details>
                <form className="camera-actions" onSubmit={event => {
                  event.preventDefault()
                  void save(`cameras/${config.id}/mode`, { mode: config.mode,
                    sample_hz: Number(new FormData(event.currentTarget).get('sample_hz')) })
                }}>
                  <label>Samples/s <input type="number" name="sample_hz" key={config.sample_hz} defaultValue={config.sample_hz}
                    min=".2" max="5" step=".1" required /></label>
                  <button disabled={busy}>Save rate</button>
                </form>
                {config.source_type !== 'phone' && <CameraCalibration id={config.id} admin={admin} view={token} onSaved={() => setAttempt(n => n + 1)} />}
                {config.source_type === 'replay' && <form className="camera-actions" onSubmit={event => {
                  event.preventDefault()
                  const value = new FormData(event.currentTarget).get('recording')
                  void save(`cameras/${config.id}/mode`, { mode: config.mode,
                    recording_started_at: value ? new Date(String(value)).toISOString() : null })
                }}>
                  <label>Recording start time <input className="recording-time" type="datetime-local" name="recording" step="1"
                    key={config.recording_started_at} defaultValue={localDateTime(config.recording_started_at)} /></label>
                  <button disabled={busy}>Save recording time</button>
                </form>}
                <div className="camera-actions">{([['test', 'Test frame'], ['running', 'Start'], ['stopped', 'Stop']] as const).map(([mode, label]) =>
                  config.source_type === 'phone' && mode === 'test' ? null :
                  <button key={mode} disabled={busy} onClick={() => void save(`cameras/${config.id}/mode`, { mode })}>{label}</button>)}
                  <button className="camera-delete" disabled={busy} onClick={() => setDeleteId(config.id)}>Delete camera</button>
                </div>
                {deleteId === config.id && <div className="panel control-form camera-delete-confirm" role="group" aria-label={`Delete ${config.name}`}>
                  <h3>Delete {config.name}?</h3>
                  <p>The feed will stop. Its saved sightings and evidence will remain available.</p>
                  <div className="camera-actions">
                    <button autoFocus disabled={busy} onClick={() => setDeleteId(null)}>Cancel</button>
                    <button className="camera-delete" disabled={busy} onClick={() => void removeCamera(config.id)}>Confirm delete</button>
                  </div>
                </div>}
              </div>
            </article>
        })}</div> : <p className="panel empty">No cameras configured.</p>}
      </section>
      </>}
    </>}
  </>
}
