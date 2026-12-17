import { useEffect, useState, type ReactNode } from 'react'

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
