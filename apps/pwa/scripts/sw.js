// The build replaces both placeholders. The allowlist excludes API results, HLS and third-party requests.
const cacheId = 'xstream-' + '__VERSION__'
const assets = new Set(__ASSETS__)
self.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(cacheId)
      await cache.addAll([...assets].map((path) => new Request(path, { cache: 'reload' })))
      await self.skipWaiting()
    })(),
  )
})
self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      for (const id of await caches.keys()) {
        if (id.startsWith('xstream-') && id !== cacheId) await caches.delete(id)
      }
      await self.clients.claim()
    })(),
  )
})
self.addEventListener('fetch', (event) => {
  const { request } = event
  if (request.method !== 'GET' || request.headers.has('Range')) return
  const url = new URL(request.url)
  if (url.origin !== self.location.origin) return
  const key = url.pathname === '/' ? '/index.html' : url.pathname
  if (request.mode === 'navigate' && (key === '/index.html' || key === '/suscripcion.html')) {
    event.respondWith((async () => {
      try {
        const response = await fetch(request, { cache: 'no-cache' })
        if (response.ok) return response
      } catch { /* Open the last installed shell when offline. */ }
      const cached = await (await caches.open(cacheId)).match('/index.html')
      return cached || Response.error()
    })())
    return
  }
  const onDemand = /^\/art\/[a-z0-9-]+\.webp$/i.test(key) ||
    /^\/assets\/(?:hls|Details)-[\w-]+\.(?:js|css)$/.test(key) ||
    /^\/assets\/[\w-]+-latin-ext-[\w-]+\.woff2$/.test(key)
  if (!assets.has(key) && !onDemand) return
  event.respondWith(
    caches.open(cacheId).then(async (cache) => {
      const hit = await cache.match(key)
      if (hit) return hit
      const response = await fetch(request)
      if (onDemand && response.ok && response.status === 200) {
        await cache.put(key, response.clone()).catch(() => {})
      }
      return response
    }),
  )
})
