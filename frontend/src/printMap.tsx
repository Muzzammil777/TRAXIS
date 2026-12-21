import { useEffect, useRef } from 'react'

type Coordinate = { latitude: number | null; longitude: number | null; observed_at: string | null }
const width = 760
const height = 320
const pad = 42

export function mappedObservations(timeline: readonly Coordinate[]) {
  return timeline.flatMap((row, index) => row.latitude === null || row.longitude === null ||
    !Number.isFinite(row.latitude) || !Number.isFinite(row.longitude) || !row.observed_at
    ? [] : [{ number: index + 1, longitude: row.longitude, latitude: row.latitude, time: row.observed_at }])
}

export function renderPrintMap(canvas: HTMLCanvasElement, timeline: readonly Coordinate[]) {
  const points = mappedObservations(timeline)
  canvas.width = width
  canvas.height = height
  const context = canvas.getContext('2d')
  if (!context || !points.length) return
  const origin = points[0]
  const longScale = Math.cos(origin.latitude * Math.PI / 180)
  const projected = points.map(point => ({ ...point,
    x: (((point.longitude - origin.longitude + 540) % 360) - 180) * longScale,
    y: -(point.latitude - origin.latitude),
  }))
  const minX = Math.min(...projected.map(point => point.x))
  const maxX = Math.max(...projected.map(point => point.x))
  const minY = Math.min(...projected.map(point => point.y))
  const maxY = Math.max(...projected.map(point => point.y))
  const scale = Math.min((width - 2 * pad) / Math.max(maxX - minX, .000001),
    (height - 2 * pad) / Math.max(maxY - minY, .000001))
  const plot = projected.map(point => ({ ...point,
    x: width / 2 + (point.x - (minX + maxX) / 2) * scale,
    y: height / 2 + (point.y - (minY + maxY) / 2) * scale,
  }))
  context.fillStyle = '#f5f7fa'
  context.fillRect(0, 0, width, height)
  context.strokeStyle = '#255d67'
  context.lineWidth = 2
  context.setLineDash([6, 5])
  for (const [index, after] of plot.entries()) {
    const before = plot[index - 1]
    if (!before || after.number !== before.number + 1 || Date.parse(after.time) <= Date.parse(before.time)) continue
    context.beginPath()
    context.moveTo(before.x, before.y)
    context.lineTo(after.x, after.y)
    context.stroke()
  }
  context.setLineDash([])
  const groups = new Map<string, typeof plot>()
  for (const point of plot) {
    const key = `${point.x}:${point.y}`
    const group = groups.get(key)
    if (group) group.push(point)
    else groups.set(key, [point])
  }
  context.font = '600 14px system-ui'
  context.textAlign = 'center'
  context.textBaseline = 'middle'
  for (const group of groups.values()) {
    const { x, y } = group[0]
    const label = group.map(point => point.number).join(', ')
    const labelWidth = Math.min(width - 22, context.measureText(label).width + 14)
    const left = Math.max(11, Math.min(x - labelWidth / 2, width - 11 - labelWidth))
    context.fillStyle = '#173340'
    context.fillRect(left, y - 12, labelWidth, 24)
    context.fillStyle = '#fff'
    context.fillText(label, left + labelWidth / 2, y, labelWidth - 8)
  }
}

export const mapCaption = 'Schematic of confirmed camera observations. Numbers correspond to the timeline. Lines join observations. The road taken is unknown.'

export function PrintMapPreview({ timeline }: { timeline: readonly Coordinate[] }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    if (canvas.current) renderPrintMap(canvas.current, timeline)
  }, [timeline])
  return <figure className="print-map-preview">
    <canvas ref={canvas} role="img" aria-label="Confirmed observation schematic" />
    <figcaption>{mapCaption} This diagram shows relative camera placement.</figcaption>
  </figure>
}
