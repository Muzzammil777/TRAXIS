type ExportObservation = {
  captured_at: string | null
  observed_at: string | null
  elapsed_seconds: number | null
}
type ExportCase = { id: number; closed_at: string | null; timeline: readonly ExportObservation[] }

function utc(value: string | null) {
  const time = value ? Date.parse(value) : NaN
  return Number.isFinite(time) ? new Date(time).toISOString() : 'Time unavailable'
}

export function redactedCaseText(record: ExportCase) {
  const lines = [
    'TRAXIS | Redacted case summary',
    `Case #${record.id} · ${record.closed_at ? 'Closed' : 'Open'}`,
    '',
    'Confirmed observations only. The route between cameras is unknown.',
    'Timestamps are UTC. Camera locations, plate data, images and owner details are excluded.',
    '',
  ]
  record.timeline.forEach((entry, index) => {
    const elapsed = entry.elapsed_seconds
    const gap = index > 0 && elapsed !== null && Number.isFinite(elapsed) && elapsed >= 0
      ? ` · ${Math.round(elapsed)} s since prior observation` : ''
    lines.push(`${index + 1}. ${entry.captured_at ? 'LIVE' : 'REPLAY'} · ${utc(entry.observed_at ?? entry.captured_at)}${gap}`)
  })
  if (!record.timeline.length) lines.push('No confirmed observations.')
  return lines.join('\n') + '\n'
}

export function downloadRedactedCase(record: ExportCase) {
  const url = URL.createObjectURL(new Blob([redactedCaseText(record)], { type: 'text/plain;charset=utf-8' }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `traxis-case-${record.id}-redacted.txt`
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function printRedactedCase(record: ExportCase) {
  const frame = document.createElement('iframe')
  frame.title = 'Redacted case print preview'
  frame.className = 'case-print-frame'
  document.body.append(frame)
  const documentToPrint = frame.contentDocument
  const destination = frame.contentWindow
  if (!documentToPrint || !destination) {
    frame.remove()
    return
  }
  documentToPrint.title = `TRAXIS case ${record.id} redacted summary`
  const container = documentToPrint.createElement('main')
  container.style.cssText = 'font: 14px system-ui, sans-serif; margin: 2rem; white-space: pre-wrap; line-height: 1.65;'
  container.textContent = redactedCaseText(record)
  documentToPrint.body.append(container)
  destination.addEventListener('afterprint', () => frame.remove(), { once: true })
  destination.focus()
  destination.print()
}
