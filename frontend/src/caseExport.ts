import { mapCaption, renderPrintMap } from './printMap'

type ExportObservation = {
  captured_at: string | null
  observed_at: string | null
  elapsed_seconds: number | null
  latitude: number | null
  longitude: number | null
}
type ExportCase = { id: number; closed_at: string | null; timeline: readonly ExportObservation[] }

function utc(value: string | null) {
  const time = value ? Date.parse(value) : NaN
  return Number.isFinite(time) ? new Date(time).toISOString() : 'Time unavailable'
}

export function redactedCaseText(record: ExportCase, withImage = false) {
  const lines = [
    'TRAXIS | Redacted case summary',
    `Case #${record.id} · ${record.closed_at ? 'Closed' : 'Open'}`,
    '',
    'Confirmed observations only. The route between cameras is unknown.',
    withImage ? 'Timestamps are UTC. Review the approved image before sharing.'
      : 'Timestamps are UTC. Camera locations, plate data, images and owner details are excluded.',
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

export function downloadFile(file: Blob, name: string) {
  const url = URL.createObjectURL(file)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = name
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function downloadRedactedCase(record: ExportCase) {
  downloadFile(new Blob([redactedCaseText(record)], { type: 'text/plain;charset=utf-8' }),
    `traxis-case-${record.id}-redacted.txt`)
}

export function printRedactedCase(record: ExportCase, evidence?: { png: Blob; sha256: string; position: number; includeMap?: boolean }) {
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
  container.textContent = redactedCaseText(record, Boolean(evidence))
  documentToPrint.body.append(container)
  function print() {
    destination?.focus()
    destination?.print()
  }
  if (!evidence) {
    destination.addEventListener('afterprint', () => frame.remove(), { once: true })
    print()
    return
  }
  if (evidence.includeMap) {
    const map = documentToPrint.createElement('canvas')
    map.style.cssText = 'max-width: 100%; height: auto;'
    map.setAttribute('role', 'img')
    map.setAttribute('aria-label', 'Confirmed observation schematic')
    renderPrintMap(map, record.timeline)
    const description = documentToPrint.createElement('p')
    description.textContent = mapCaption
    container.append(map, description)
  }
  const caption = documentToPrint.createElement('p')
  caption.textContent = `Redacted image · Observation ${evidence.position}\nPNG SHA-256: ${evidence.sha256}`
  caption.style.overflowWrap = 'anywhere'
  const image = documentToPrint.createElement('img')
  image.alt = 'Approved redacted evidence'
  image.style.cssText = 'max-width: 100%; max-height: 60vh; object-fit: contain;'
  const url = URL.createObjectURL(evidence.png)
  function cleanUp() {
    URL.revokeObjectURL(url)
    frame.remove()
  }
  destination.addEventListener('afterprint', cleanUp, { once: true })
  image.addEventListener('error', cleanUp, { once: true })
  image.addEventListener('load', print, { once: true })
  container.append(caption, image)
  image.src = url
}
