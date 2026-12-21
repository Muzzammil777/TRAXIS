import { useEffect, useRef, useState } from 'react'
import { LngLatBounds, Map } from 'maplibre-gl'
import type { GeoJSONSourceSpecification } from 'maplibre-gl'
import { mapStyle } from './mapSetup'

type Location = { latitude: number | null; longitude: number | null; passages: number }

export default function TrafficHeatmap({ locations }: { locations: readonly Location[] }) {
  const container = useRef<HTMLDivElement>(null)
  const [status, setStatus] = useState<'loading' | 'ready' | 'unavailable'>('loading')
  useEffect(() => {
    if (!container.current) return
    setStatus('loading')
    const points = locations.flatMap(place => place.longitude === null || place.latitude === null
      ? [] : [{ coordinates: [place.longitude, place.latitude] as [number, number], count: place.passages }])
    if (!points.length) return
    let map: Map
    try {
      map = new Map({ container: container.current, style: mapStyle, center: points[0].coordinates, zoom: 13,
        attributionControl: { compact: false },
        transformRequest: url => ({ url, credentials: 'same-origin', referrerPolicy: 'no-referrer' }) })
    } catch {
      setStatus('unavailable')
      return
    }
    map.on('error', event => {
      if (!('sourceId' in event) || event.sourceId === 'traffic-volumes') setStatus('unavailable')
    })
    map.on('webglcontextlost', () => setStatus('unavailable'))
    map.on('load', () => {
      const data: GeoJSONSourceSpecification['data'] = {
        type: 'FeatureCollection',
        features: points.map(point => ({ type: 'Feature', geometry: { type: 'Point', coordinates: point.coordinates },
          properties: { weight: Math.max(.18, point.count / Math.max(1, locations[0].passages)) } })),
      }
      map.addSource('traffic-volumes', { type: 'geojson', data })
      map.addLayer({ id: 'traffic-heat', type: 'heatmap', source: 'traffic-volumes', paint: {
        'heatmap-weight': ['get', 'weight'], 'heatmap-intensity': 1.2, 'heatmap-radius': 38,
        'heatmap-opacity': .8, 'heatmap-color': ['interpolate', ['linear'], ['heatmap-density'],
          0, 'rgba(7,40,42,0)', .2, '#3e777b', .45, '#51b195', .7, '#b6eb94', 1, '#ffba77'],
      } })
      const onRender = () => {
        if (!map.isSourceLoaded('traffic-volumes')) return
        setStatus('ready')
        map.off('render', onRender)
      }
      map.on('render', onRender)
      if (points.length > 1) {
        const bounds = new LngLatBounds()
        for (const point of points) bounds.extend(point.coordinates)
        map.fitBounds(bounds, { padding: 46, duration: 0, maxZoom: 14 })
      }
    })
    return () => map.remove()
  }, [locations])
  return <figure className="traffic-heatmap" aria-label="Geographic passage volume">
    <div className="traffic-heatmap-canvas" ref={container} />
    <figcaption role="status">{status === 'unavailable' ? 'Map unavailable. Passage volumes are listed below.'
      : status === 'loading' ? 'Loading geographic heatmap…'
        : 'Color intensity represents saved passages near recorded camera positions.'}</figcaption>
  </figure>
}
