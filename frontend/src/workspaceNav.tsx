import { useLayoutEffect, useRef, useState } from 'react'
import { Activity } from './feedback'

const sections = [
  { title: 'Workspace', pages: ['Operations', 'Sightings', 'Plate search'] },
  { title: 'Casework', pages: ['Cases', 'Watchlist'] },
  { title: 'Analytics', pages: ['Traffic', 'Camera intelligence'] },
  { title: '', pages: ['Settings'] },
] as const

export type WorkspacePage = typeof sections[number]['pages'][number]

const icons = {
  Operations: <><rect x="3" y="4" width="18" height="14" rx="2" /><path d="M12 4v14M3 11h18M9 21h6" /></>,
  Sightings: <><path d="M2 12s3.8-7 10-7 10 7 10 7-3.8 7-10 7-10-7-10-7Z" /><circle cx="12" cy="12" r="3" /></>,
  'Plate search': <><circle cx="10.5" cy="10.5" r="7.25" /><path d="m16 16 5 5" /></>,
  Cases: <><rect x="3" y="7" width="18" height="13" rx="2" /><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 12h18M12 11v3" /></>,
  Watchlist: <path d="M12 2.5c3 2 6 3 8 3v6c0 4-3 7.5-8 10-5-2.5-8-6-8-10v-6c2 0 5-1 8-3Zm0 5.5v4.5m0 3h.01" />,
  Traffic: <path d="M3 3v17h18M8 15v-5m5 5V4m5 11V8" />,
  'Camera intelligence': <><rect x="2" y="6" width="13" height="12" rx="2" /><path d="m15 10 6-3v10l-6-3M6 10h.01" /></>,
  Settings: <><path d="M3 6h3m4 0h11M3 12h11m4 0h3M3 18h5m4 0h9" />
    <circle cx="8" cy="6" r="2" /><circle cx="16" cy="12" r="2" /><circle cx="10" cy="18" r="2" /></>,
  Activity: <path d="M2 12h5l3.5-9L15 21l3-9h4" />,
  Lock: <><rect x="4.5" y="10" width="15" height="11" rx="2" /><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v1" /></>,
  Logout: <path d="M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5m0-8h11m-5-5 5 5-5 5" />,
  Menu: <path d="M3 6h18M3 12h18M3 18h18" />,
  Close: <path d="m5 5 14 14M5 19 19 5" />,
}

function Icon({ name }: { name: keyof typeof icons }) {
  return <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">{icons[name]}</svg>
}

export function WorkspaceNav({ current, select, signOut, lock, busy }: {
  current: WorkspacePage
  select: (page: WorkspacePage) => void
  signOut: boolean
  lock: () => void
  busy: boolean
}) {
  const [expanded, setExpanded] = useState(false)
  const nav = useRef<HTMLElement>(null)
  const toggle = useRef<HTMLButtonElement>(null)
  const previous = useRef<HTMLButtonElement | null>(null)
  const lockLabel = signOut ? 'Sign out' : 'Lock workspace'

  useLayoutEffect(() => {
    const list = nav.current!
    const active = list.querySelector<HTMLButtonElement>('[aria-current="page"]')!
    const last = previous.current
    previous.current = active
    // Move only the highlight. A route change keeps keyboard focus on the chosen control.
    if (expanded) {
      active.focus({ preventScroll: true })
      return
    }
    if (last && last !== active && matchMedia('(prefers-reduced-motion: no-preference)').matches) {
      const dx = last.offsetLeft - active.offsetLeft
      const dy = last.offsetTop - active.offsetTop
      active.querySelector('.nav-selection')?.animate([
        { transform: `translate(${dx}px, ${dy}px)` },
        { transform: 'translate(0, 0)' },
      ], { duration: 240, easing: 'cubic-bezier(.2,.75,.25,1)' })
    }
    // Only scroll the compact tab strip, never the page or an evidence panel.
    function centerTab() {
      if (list.scrollWidth > list.clientWidth) {
        list.scrollLeft = active.offsetLeft - (list.clientWidth - active.offsetWidth) / 2
      }
    }
    centerTab()
    const resize = new ResizeObserver(centerTab)
    resize.observe(list)
    return () => resize.disconnect()
  }, [current, expanded])

  return <header className="masthead workspace-nav" onKeyDown={event => {
    if (event.key === 'Escape' && expanded) {
      setExpanded(false)
      toggle.current?.focus()
    }
  }}>
    <div className="identity"><strong>TRAXIS</strong></div>
    <nav className="main-nav" id="workspace-pages" aria-label="Workspace" data-expanded={expanded} ref={nav}>
      {sections.map(section => <div className="nav-group" key={section.title}>
        {section.title && <span className="nav-group-title">{section.title}</span>}
        {section.pages.map(page => <button type="button" key={page}
          aria-current={current === page ? 'page' : undefined}
          onClick={() => { setExpanded(false); select(page) }}>
          {current === page && <span className="nav-selection" aria-hidden="true" />}
          <Icon name={page} /><span>{page}</span>
        </button>)}
      </div>)}
    </nav>
    <div className="workspace-tools">
      <Activity icon={<Icon name="Activity" />} />
      <button className="workspace-lock" onClick={lock} disabled={busy} title={lockLabel}>
        <Icon name={signOut ? 'Logout' : 'Lock'} /><span>{lockLabel}</span>
      </button>
      <button type="button" className="nav-toggle" aria-label="All pages" aria-expanded={expanded}
        aria-controls="workspace-pages" ref={toggle} onClick={() => setExpanded(value => !value)}>
        <Icon name={expanded ? 'Close' : 'Menu'} />
      </button>
    </div>
  </header>
}
