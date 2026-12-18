import { useEffect, useState } from 'react'
import { Feedback } from './feedback'
import { readJson, readiness } from './api'

const messages: Record<string, string> = {
  ready: 'Ready',
  schema_migration_required: 'Apply the database migration for this release.',
  database_unavailable: 'Check the database connection.',
  private_storage_unavailable: 'Check the private evidence bucket.',
}

export function SystemHealth({ admin }: { admin: string }) {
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
    <WorkerPanel admin={admin} />
  </section>
}

type Worker = {
  status: string
  last_seen_at: string | null
  queued_uploads?: number
  rejected_uploads?: number
  last_upload_at?: string | null
  low_disk?: boolean
  queue_error?: boolean
}

export const workerLabels: Record<string, string> = {
  connected: 'Connected', offline: 'Offline', waiting: 'Waiting for laptop',
  unsupported: 'Update the laptop worker',
}

function WorkerPanel({ admin }: { admin: string }) {
  const [worker, setWorker] = useState<Worker>()
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function poll() {
      try {
        const data = await readJson<Worker>('worker-status', admin, controller.signal)
        if (controller.signal.aborted) return
        setWorker(data)
        setFailed(false)
      } catch {
        if (!controller.signal.aborted) setFailed(true)
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(poll, 5000)
      }
    }
    void poll()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [admin])
  return <>
    <dl className="case-summary">
      <div><dt>Camera worker</dt><dd>{failed ? 'Unavailable · retrying' : worker ? workerLabels[worker.status] : 'Checking…'}</dd></div>
      <div><dt>Last check-in</dt><dd>{worker?.last_seen_at ? new Date(worker.last_seen_at).toLocaleString() : '—'}</dd></div>
      <div><dt>Uploads at check-in</dt><dd>{worker?.queued_uploads == null ? '—' :
        `${worker.queued_uploads} queued · ${worker.rejected_uploads} rejected`}</dd></div>
      <div><dt>Last upload this run</dt><dd>{worker?.last_upload_at ? new Date(worker.last_upload_at).toLocaleString() : '—'}</dd></div>
    </dl>
    {worker?.status === 'offline' && <Feedback tone="warning">Check the laptop network and restart the worker if it stopped.</Feedback>}
    {worker?.low_disk && <Feedback tone="warning">Less than 512 MiB available on the laptop. Free disk space.</Feedback>}
    {(worker?.queue_error || Boolean(worker?.rejected_uploads)) &&
      <Feedback tone="warning">Inspect the laptop evidence queue. Keep rejected files for review.</Feedback>}
  </>
}
