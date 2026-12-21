import { useEffect, useRef, useState } from 'react'
import { PageHeading } from './pageHeading'
import north from './assets/demo/north.mp4'
import east from './assets/demo/east.mp4'
import parking from './assets/demo/parking.mp4'
import service from './assets/demo/service.mp4'
import northImage from './assets/demo/north.webp'
import eastImage from './assets/demo/east.webp'
import parkingImage from './assets/demo/parking.webp'
import serviceImage from './assets/demo/service.webp'
import './demo.css'

const cameras = [
  { id: 'A', name: 'North Gate', time: '10:00:03', minute: 3, clip: north, image: northImage, ocr: 'DEMO4826', type: 'Exact read' },
  { id: 'B', name: 'East Gate', time: '10:04:05', minute: 245, clip: east, image: eastImage, ocr: 'DEMO4826', type: 'Exact read' },
  { id: 'C', name: 'Parking Entrance', time: '10:10:00', minute: 600, clip: parking, image: parkingImage, ocr: 'DEMO4828', type: 'Different plate' },
  { id: 'D', name: 'Service Gate', time: '10:12:00', minute: 720, clip: service, image: serviceImage, ocr: 'Unreadable', type: 'No plate read' },
] as const
type Camera = typeof cameras[number]
type CameraId = Camera['id']
type MatchDecision = 'confirmed' | 'dismissed'

const scenes = [
  { title: 'Operations', caption: 'Four fictional camera clips show the available evidence.', duration: 24 },
  { title: 'Citizen report', caption: 'A fictional report arrives after the first sightings were recorded.', duration: 18 },
  { title: 'Historical search', caption: 'Choose which part of the archive to review.', duration: 0 },
  { title: 'Historical results', caption: 'The selected time window includes earlier observations.', duration: 19 },
  { title: 'Vehicle search by photo', caption: 'Explore simulated appearance results. Similar vehicles can still be different.', duration: 20 },
  { title: 'Review candidate sightings', caption: 'Compare the evidence and decide which sightings belong to this case.', duration: 0 },
  { title: 'Confirmed sightings', caption: 'Camera capture times determine the order. The road between cameras is unknown.', duration: 23 },
  { title: 'Camera coverage', caption: 'A simulated outage leaves part of the campus without camera coverage.', duration: 20 },
  { title: 'Traffic', caption: 'Each camera observation counts as a passage. Readable plates are counted separately.', duration: 19 },
  { title: 'Owner update', caption: 'The fictional workflow records an update after verification.', duration: 18 },
  { title: 'Verify recovery', caption: 'Record the simulated recovery outcome to close the case or leave it open.', duration: 0 },
  { title: 'Recovery summary', caption: 'Review the outcome of this run. Replay starts from the beginning.', duration: 0 },
] as const

function CameraWall({ paused, reducedMotion }: { paused: boolean; reducedMotion: boolean }) {
  const wall = useRef<HTMLDivElement>(null)
  useEffect(() => {
    for (const video of wall.current?.querySelectorAll('video') ?? []) {
      if (paused || reducedMotion) video.pause()
      else void video.play().catch(() => {})
    }
  }, [paused, reducedMotion])
  return <div className="camera-wall demo-wall" ref={wall}>{cameras.map(camera => <article className="panel" key={camera.id}>
    <div className="panel-heading"><h3>Camera {camera.id} · {camera.name}</h3><span className="card-status">Fictional replay</span></div>
    <video aria-label={`Simulated Camera ${camera.id} clip`} muted loop playsInline preload="metadata" poster={camera.image}>
      <source src={camera.clip} type="video/mp4" />
    </video>
  </article>)}</div>
}

function DemoMap({ entries, outage = false }: { entries: readonly Camera[]; outage?: boolean }) {
  const [selection, setSelection] = useState<CameraId | null>(entries.at(-1)?.id ?? null)
  const selected = entries.find(camera => camera.id === selection) ?? entries.at(-1)
  const positions = { A: [18, 62], B: [75, 33], C: [30, 26], D: [77, 75] } as const
  const [first, second] = entries
  const a = first ? positions[first.id] : null
  const b = second ? positions[second.id] : null
  const distance = a && b ? Math.hypot(b[0] - a[0], (b[1] - a[1]) * .55) : 0
  const angle = a && b ? Math.atan2((b[1] - a[1]) * .55, b[0] - a[0]) : 0
  return <div className="demo-map-layout">
    <section className="demo-map" aria-label="Fictional campus map">
      <div className="demo-campus" aria-hidden="true"><span>North Gate</span><span>East Gate</span><span>Parking</span><span>Service Gate</span></div>
      {a && b && !outage && <span className="demo-route" aria-hidden="true" style={{
        left: `${a[0]}%`, top: `${a[1]}%`, width: `${distance}%`, transform: `rotate(${angle}rad)`,
      }} />}
      {outage && <span className="demo-coverage-gap" aria-hidden="true" />}
      {entries.map((camera, index) => <button key={camera.id} className="demo-pin"
        style={{ left: `${positions[camera.id][0]}%`, top: `${positions[camera.id][1]}%` }}
        aria-label={outage ? `Camera ${camera.id} ${camera.id === 'B' ? 'offline' : 'available'}` : `Pin ${index + 1}, Camera ${camera.id}`}
        aria-pressed={selected?.id === camera.id} onClick={() => setSelection(camera.id)}>
        {outage ? camera.id : index + 1}
      </button>)}
    </section>
    <div className="panel control-form">
      {outage ? <>
        <h3>East Gate coverage gap</h3>
        <p>Camera B is offline in this scenario. The other feeds continue to provide evidence.</p>
        {selected && <p>Camera {selected.id} · {selected.id === 'B' ? 'Offline' : 'Available'}</p>}
      </> : <>
        <h3>Capture timeline</h3>
        {entries.length ? entries.map(camera =>
          <button key={camera.id} aria-pressed={selected?.id === camera.id} onClick={() => setSelection(camera.id)}>
            Camera {camera.id} · {camera.time}
          </button>) : <p>No sightings confirmed in this run.</p>}
        {first?.id === 'A' && second?.id === 'B' && <p>4m 02s between verified observations.</p>}
        {selected && <figure><img src={selected.image} alt={`Camera ${selected.id} evidence`} />
          <figcaption>Camera {selected.id} · {selected.name}</figcaption></figure>}
      </>}
    </div>
  </div>
}

function DemoStory({ exit }: { exit: () => void }) {
  const [step, setStep] = useState(0)
  const [paused, setPaused] = useState(false)
  const [window, setWindow] = useState('')
  const [decisions, setDecisions] = useState<Partial<Record<CameraId, MatchDecision>>>({})
  const [recovered, setRecovered] = useState<boolean | null>(null)
  const [zoom, setZoom] = useState(1)
  const [fullscreen, setFullscreen] = useState(false)
  const [reducedMotion, setReducedMotion] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches)
  const container = useRef<HTMLDivElement>(null)
  const scene = scenes[step]
  const found = cameras.filter(camera => window === 'wide' || camera.minute >= 180)
  const confirmed = cameras.filter(camera => found.includes(camera) && decisions[camera.id] === 'confirmed')
  const canAdvance = step === 2 ? Boolean(window)
    : step === 5 ? found.every(camera => decisions[camera.id]) : step === 10 ? recovered !== null : step < scenes.length - 1

  useEffect(() => {
    const query = matchMedia('(prefers-reduced-motion: reduce)')
    const change = () => setReducedMotion(query.matches)
    query.addEventListener('change', change)
    return () => query.removeEventListener('change', change)
  }, [])

  useEffect(() => {
    if (paused || !scene.duration) return
    const timer = setTimeout(() => setStep(current => current === step ? current + 1 : current), scene.duration * 1000)
    return () => clearTimeout(timer)
  }, [step, paused, scene.duration])

  useEffect(() => {
    function syncFullscreen() { setFullscreen(document.fullscreenElement === container.current) }
    document.addEventListener('fullscreenchange', syncFullscreen)
    return () => document.removeEventListener('fullscreenchange', syncFullscreen)
  }, [])

  async function toggleFullscreen() {
    try {
      if (document.fullscreenElement) await document.exitFullscreen()
      else await container.current?.requestFullscreen()
    } catch {
      // The walkthrough remains usable in its normal in-page layout.
    }
  }

  function leave() {
    if (document.fullscreenElement === container.current) void document.exitFullscreen().catch(() => {})
    exit()
  }

  return <div className="app-shell demo-shell" ref={container}>
    <header className="masthead demo-masthead">
      <div className="identity"><strong>TRAXIS</strong><span className="demo-badge">DEMO MODE</span></div>
      <div className="camera-actions">
        <button onClick={() => void toggleFullscreen()}>{fullscreen ? 'Exit fullscreen' : 'Fullscreen'}</button>
        <button role="switch" aria-checked="true" aria-label="Demo Mode" onClick={leave}>Exit Demo Mode</button>
      </div>
    </header>
    <main>
      <nav aria-label="Demo progress" className="demo-progress">
        {['Operations', 'Citizen report', 'Investigation', 'Coverage', 'Traffic', 'Recovery'].map((page, index) => {
          const current = step === 0 ? 0 : step === 1 ? 1 : step < 7 ? 2 : step === 7 ? 3 : step === 8 ? 4 : 5
          return <span key={page} aria-current={current === index ? 'step' : undefined}>{page}</span>
        })}
      </nav>
      <PageHeading title={scene.title} />
      <p className="demo-caption" role="status">{scene.caption}</p>
      {step === 0 && <CameraWall paused={paused} reducedMotion={reducedMotion} />}
      {step === 1 && <article className="panel control-form demo-receipt">
        <h3>Report received · DEMO-01</h3>
        <img src={northImage} alt="Fictional report reference photograph" />
        <dl className="case-summary"><div><dt>Registration</dt><dd>DEMO4826</dd></div>
          <div><dt>Reported at</dt><dd>10:20:00</dd></div><div><dt>Last reported location</dt><dd>North Gate</dd></div></dl>
      </article>}
      {step === 2 && <fieldset className="panel control-form demo-decision">
        <legend>Decision 1 of 3 · Search window</legend>
        {[['wide', '10:00 to 10:20 · Include North Gate'], ['narrow', '10:03 to 10:20 · More recent evidence']].map(([value, label]) =>
          <label className="checkbox" key={value}><input type="radio" name="demo-window" value={value} checked={window === value}
            onChange={() => { setWindow(value); setDecisions({}); setRecovered(null) }} /> {label}</label>)}
      </fieldset>}
      {step === 3 && <section className="panel control-form" aria-label="Fictional historical results">
        <p>Report filed at 10:20:00. Earlier evidence is available from the selected window.</p>
        {found.map(camera => <div className="investigation-candidate" key={camera.id}><strong>Camera {camera.id} · {camera.name}</strong>
          <span>{camera.time} · {camera.ocr}</span><span>{camera.type}</span></div>)}
      </section>}
      {(step === 4 || step === 5) && <section aria-label="Fictional evidence comparison">
        {step === 4 && <p><strong>Simulated ranking.</strong> The example compares the reference image with evidence from each camera.</p>}
        {step === 5 && <label className="demo-zoom">Image zoom <input type="range" min="1" max="2.5" step=".25" value={zoom}
          onChange={event => setZoom(Number(event.target.value))} /></label>}
        <div className="investigation-compare demo-candidates">
          {[...found].sort((a, b) => a.id === 'B' ? -1 : b.id === 'B' ? 1 : 0).map(camera =>
            <article className="panel control-form" key={camera.id}>
              <h3>Camera {camera.id} · {camera.name}</h3>
              <div className="comparison-image" style={{ '--evidence-zoom': zoom } as React.CSSProperties}>
                <img src={camera.image} alt={`Camera ${camera.id} evidence`} />
              </div>
              <p>{camera.ocr} · {camera.time}</p>
              <small>{camera.id === 'A' || camera.id === 'B'
                ? 'Similar colour and body shape in this simulation.'
                : camera.id === 'C' ? 'Different colour and final plate digit.'
                  : 'No readable plate. Appearance evidence is limited.'}</small>
              {step === 5 && <div className="camera-actions">
                <button aria-label={`Confirm Camera ${camera.id}`} aria-pressed={decisions[camera.id] === 'confirmed'}
                  onClick={() => setDecisions(current => ({ ...current, [camera.id]: 'confirmed' }))}>Confirm</button>
                <button aria-label={`Dismiss Camera ${camera.id}`} aria-pressed={decisions[camera.id] === 'dismissed'}
                  onClick={() => setDecisions(current => ({ ...current, [camera.id]: 'dismissed' }))}>Dismiss</button>
              </div>}
            </article>)}
        </div>
      </section>}
      {step === 6 && <DemoMap entries={confirmed} />}
      {step === 7 && <DemoMap entries={cameras} outage />}
      {step === 8 && <section className="panel control-form" aria-label="Fictional traffic totals">
        <dl className="traffic-totals">
          <div><dt>Passages</dt><dd>4</dd></div><div><dt>Distinct readable plates</dt><dd>2</dd></div>
          <div><dt>Unreadable passages</dt><dd>1</dd></div>
        </dl>
        <p>North Gate, East Gate, Parking Entrance, and Service Gate each recorded one passage.</p>
      </section>}
      {step === 9 && <section className="panel control-form">
        <h3>{confirmed.length ? 'Simulated owner update recorded' : 'No owner update'}</h3>
        <p>{confirmed.length ? 'A fictional delivery record is shown for the verified evidence. No email left this demo.'
          : 'An owner update requires a confirmed sighting.'}</p>
      </section>}
      {step === 10 && <fieldset className="panel control-form demo-decision">
        <legend>Decision 3 of 3 · Recovery outcome</legend>
        <label className="checkbox"><input type="radio" name="demo-recovery" checked={recovered === true}
          onChange={() => setRecovered(true)} /> Verify recovery and close the fictional case</label>
        <label className="checkbox"><input type="radio" name="demo-recovery" checked={recovered === false}
          onChange={() => setRecovered(false)} /> Leave the fictional case open</label>
      </fieldset>}
      {step === 11 && <section className="panel control-form">
        <h3>{recovered ? 'Fictional case closed' : 'Fictional case remains open'}</h3>
        <p>{confirmed.length} confirmed {confirmed.length === 1 ? 'sighting' : 'sightings'} in capture order{confirmed.length ? ` · ${confirmed.map(camera => `Camera ${camera.id}`).join(' → ')}` : ''}.</p>
        <button className="primary" onClick={leave}>Exit to Settings</button>
      </section>}
      <footer className="panel demo-controls">
        <div className="camera-actions">
          <button disabled={!step} onClick={() => setStep(current => current - 1)}>Back</button>
          <button disabled={!scene.duration} onClick={() => setPaused(current => !current)}>{paused ? 'Resume' : 'Pause'}</button>
          <button disabled={!canAdvance} className="primary" onClick={() => setStep(current => current + 1)}>
            {step === 10 ? 'Finish demo' : scene.duration ? 'Next' : 'Continue'}
          </button>
        </div>
        <button onClick={() => { setStep(0); setPaused(false); setWindow(''); setDecisions({}); setRecovered(null); setZoom(1) }}>
          {step === 11 ? 'Replay' : 'Restart'}
        </button>
      </footer>
    </main>
  </div>
}

export default DemoStory
