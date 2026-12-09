import { setWorkerUrl } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import 'maplibre-gl/dist/maplibre-gl.css'

setWorkerUrl(workerUrl)

export const mapStyle = import.meta.env.VITE_CASE_MAP_STYLE_URL || 'https://tiles.openfreemap.org/styles/liberty'
