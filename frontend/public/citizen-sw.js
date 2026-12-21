/* Cache public application files only. Private requests always go to the API. */
const cacheName = 'traxis-citizen-shell-v1'
const scope = new URL(self.registration.scope)
const shell = new URL('report.html', scope).href

function publicAsset(url) {
  return url.origin === scope.origin &&
    /^assets\/[\w./-]+\.(css|js|png|webp|woff2)$/.test(url.pathname.slice(scope.pathname.length))
}

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    const cache = await caches.open(cacheName)
    const response = await fetch(shell, { cache: 'reload' })
    if (!response.ok) throw new Error('Citizen shell is unavailable.')
    const html = await response.clone().text()
    const assets = [...html.matchAll(/(?:src|href)="([^"]+)"/g)]
      .map(match => new URL(match[1], shell)).filter(publicAsset).map(url => url.href)
    await cache.addAll([...new Set(assets)])
    await cache.put(shell, response)
  })())
})
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys
    .filter(key => key.startsWith('traxis-citizen-shell-') && key !== cacheName)
    .map(key => caches.delete(key)))).then(() => self.clients.claim()))
})
self.addEventListener('fetch', event => {
  const request = event.request
  const url = new URL(request.url)
  if (request.method !== 'GET' || url.origin !== scope.origin || request.headers.has('Authorization')) return
  const pathname = url.pathname.slice(scope.pathname.length)
  const report = pathname === 'report.html' && request.mode === 'navigate'
  const asset = publicAsset(url)
  if (!report && !asset) return
  event.respondWith((async () => {
    const cache = await caches.open(cacheName)
    const key = report ? shell : request
    if (!report) {
      const saved = await cache.match(key, { ignoreVary: true })
      if (saved) return saved
    }
    try {
      const response = await fetch(request)
      if (response.ok && response.type === 'basic') await cache.put(key, response.clone())
      return response
    } catch {
      return await cache.match(key, { ignoreVary: true }) ?? new Response('TRAXIS needs a connection to start.', { status: 503 })
    }
  })())
})
