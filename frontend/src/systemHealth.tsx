import { useEffect, useState } from 'react'
import { readiness } from './api'

const messages: Record<string, string> = {
  ready: 'Ready',
  schema_migration_required: 'Apply the database migration for this release.',
  database_unavailable: 'Check the database connection.',
  private_storage_unavailable: 'Check the private evidence bucket.',
}

export function SystemHealth() {
  const [api, setApi] = useState({ build: '—', status: 'Checking…' })
  useEffect(() => {
    const controller = new AbortController()
    const timeout = setTimeout(() => controller.abort(), 15000)
    readiness(controller.signal).then(setApi)
      .catch(() => setApi({ build: '—', status: 'Readiness unavailable' }))
      .finally(() => clearTimeout(timeout))
    return () => { controller.abort(); clearTimeout(timeout) }
  }, [])
  return <section className="panel control-form system-health" aria-label="System health">
    <h2>System health</h2>
    <dl className="case-summary">
      <div><dt>Dashboard build</dt><dd>{import.meta.env.VITE_BUILD_SHA.slice(0, 10)}</dd></div>
      <div><dt>API build</dt><dd>{api.build.slice(0, 10)}</dd></div>
      <div><dt>Service readiness</dt><dd role="status">{messages[api.status] ?? api.status}</dd></div>
    </dl>
  </section>
}
