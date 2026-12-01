// Lets the app open without internet. Only the app's own files are kept (the page, scripts, styles, icon), never
// anything from /api: no money data is stored by this worker. Network first, so online always gets the newest files.
const CACHE = 'app-v1'
const SCOPE = self.registration.scope // the page itself: every app address serves the same index.html
const API = new URL('api/', SCOPE).pathname

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => {
  event.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()))
})

// shortcut: old hashed files from earlier deploys stay in the cache until CACHE is renamed; prune if storage matters
self.addEventListener('fetch', (event) => {
  const req = event.request
  const url = new URL(req.url)
  if (req.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith(API)) return
  const key = req.mode === 'navigate' ? SCOPE : req
  event.respondWith(fetch(req).then((res) => {
    if (res.ok) {
      const copy = res.clone()
      event.waitUntil(caches.open(CACHE).then((cache) => cache.put(key, copy)))
    }
    return res
  }).catch(() => caches.match(key).then((hit) => hit ?? Response.error())))
})
