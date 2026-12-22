import { createContext, useContext, useRef, useEffect, useState, type ReactNode } from 'react'

const labels = { success: 'Success', info: 'Info', warning: 'Warning', error: 'Error' }

// One inline slot per task. Identical state updates leave the live region alone.
// Polling warnings and errors stay visible until recovery or an explicit retry.
export function Feedback({ tone = 'error', children, dismiss, retry }: {
  tone?: keyof typeof labels
  children: ReactNode
  dismiss?: () => void
  retry?: () => void
}) {
  // Mount polite live regions before inserting their text.
  const section = useContext(ActivityContext)
  useEffect(() => {
    if (section) window.dispatchEvent(new CustomEvent('traxis:feedback', { detail: { section, tone } }))
  }, [section, tone])
  const [announcing, setAnnouncing] = useState(tone === 'error')
  useEffect(() => { setAnnouncing(true) }, [])
  return <div className="feedback" data-tone={tone}>
    <span role={tone === 'error' ? 'alert' : 'status'} aria-atomic="true">
      {announcing && <><strong>{labels[tone]}</strong> {children}</>}
    </span>
    {retry && <button type="button" onClick={retry}>Retry</button>}
    {dismiss && <button type="button" aria-label="Dismiss notification" onClick={dismiss}>Dismiss</button>}
  </div>
}

function Lines() {
  return <div className="placeholder-lines"><i /><i /><i /></div>
}

export function Skeleton({ label, layout = 'list' }: {
  label: string
  layout?: 'list' | 'wall' | 'traffic' | 'image' | 'settings'
}) {
  return <div role="status" className={`skeleton skeleton-${layout}`}>
    <span className="loading-label">Loading {label}…</span>
    <div aria-hidden="true">
      {layout === 'wall' ? <div className="camera-wall">
        {[0, 1, 2, 3].map(key => <div className="panel" key={key}>
          <div className="panel-heading"><i /><i /></div>
          <i className="camera-preview" />
          <div className="camera-stats"><i /><i /><i /><i /></div>
        </div>)}
      </div> : layout === 'traffic' ? <>
        <div className="panel traffic-panel"><i className="placeholder-title" />
          <div className="traffic-totals"><Lines /><Lines /><Lines /><Lines /></div>
        </div>
        <div className="traffic-layout">
          {[0, 1].map(key => <div className="panel traffic-panel" key={key}>
            <i className="placeholder-title" /><Lines /><Lines />
          </div>)}
        </div>
      </> : layout === 'settings' ? <div className="settings-grid">
        {[0, 1].map(key => <div key={key} className="panel"><Lines /><Lines /><Lines /></div>)}
      </div> : layout === 'image' ? <i /> : <><Lines /><Lines /><Lines /></>}
    </div>
  </div>
}

// Store only section and severity for this unlocked session. No free text, IDs or owner data.
export const ActivityContext = createContext('')
type Entry = { section: string; tone: keyof typeof labels; time: number }
export function Activity({ icon }: { icon: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [entries, setEntries] = useState<Entry[]>([])
  useEffect(() => {
    function add(event: Event) {
      const { section, tone } = (event as CustomEvent<Entry>).detail
      const time = Date.now()
      setEntries(rows => {
        if (rows.some(row => row.section === section && row.tone === tone && time - row.time < 30000)) return rows
        return [{ section, tone, time }, ...rows].slice(0, 30)
      })
    }
    window.addEventListener('traxis:feedback', add)
    return () => window.removeEventListener('traxis:feedback', add)
  }, [])
  return <>
    <button title="Activity" onClick={() => dialog.current?.showModal()}>{icon}<span>Activity</span></button>
    <dialog className="activity panel" ref={dialog} aria-label="Workspace activity">
      <div className="incident-title"><h2>Workspace activity</h2>
        <button onClick={() => dialog.current?.close()}>Close</button></div>
      <p>Recent feedback by screen for this session. Similar updates within 30 seconds are grouped.</p>
      {entries.length ? <ul>{entries.map(row => <li key={row.time + row.section + row.tone}>
        <strong>{row.section} · {labels[row.tone]}</strong>
        <time>{new Date(row.time).toLocaleTimeString()}</time>
      </li>)}</ul> : <p>No recent updates.</p>}
      <button disabled={!entries.length} onClick={() => setEntries([])}>Clear activity</button>
    </dialog>
  </>
}
