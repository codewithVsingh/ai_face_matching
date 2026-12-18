/*
 * EventLens guest app shell worker (provisional).
 *
 * Safety rules, on purpose:
 *  - It only ever stores the hashed build files under /assets/ and the app icons. These are the same for every visitor.
 *  - It never touches /api (photos, thumbnails, sessions, downloads, selfies), navigations, or anything with a query string.
 *    Pages and data always come from the network, so logging out, expiry and revoked access cannot be defeated by a cache.
 *  - Old caches are deleted when a new version activates.
 */
const CACHE = 'eventlens-shell-v1'
const SHELL_OK = (url) => url.origin === self.location.origin && !url.search && (url.pathname.startsWith('/assets/') || url.pathname.startsWith('/icons/'))

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  )
})
self.addEventListener('fetch', (event) => {
  const req = event.request
  if (req.method !== 'GET' || req.mode === 'navigate') return
  const url = new URL(req.url)
  if (url.pathname.startsWith('/api') || !SHELL_OK(url)) return
  event.respondWith(
    caches.open(CACHE).then(async (cache) => {
      const hit = await cache.match(req)
      if (hit) return hit
      const res = await fetch(req)
      if (res.ok && res.type === 'basic') void cache.put(req, res.clone())
      return res
    }),
  )
})

/* Web push (22.3): show what the server sent, and open the linked page on a tap. The message holds a
 * short title, a line of text and a link to this site; nothing else is read or stored. */
self.addEventListener('push', (event) => {
  let data = {}
  try {
    data = event.data ? event.data.json() : {}
  } catch {
    return
  }
  event.waitUntil(
    self.registration.showNotification(String(data.title || 'EventLens').slice(0, 100), {
      body: String(data.body || '').slice(0, 300),
      icon: '/icons/guest-192.png',
      data: { url: String(data.url || '/') },
    }),
  )
})
self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const target = new URL(event.notification.data?.url || '/', self.location.origin)
  if (target.origin !== self.location.origin) return
  event.waitUntil(self.clients.openWindow(target.href))
})
