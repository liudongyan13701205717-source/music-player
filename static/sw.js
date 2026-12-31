const CACHE_NAME = 'music-aggregator-v3';
const PRECACHE = [
  '/static/manifest.webmanifest',
  '/static/js/qrcode.min.js'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(PRECACHE)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET') return;
  if (url.origin !== location.origin) return;
  if (url.pathname === '/api/' || url.pathname.startsWith('/api/')) return;

  // 静态资源：网络优先（旧 CSS/JS 配新 HTML 会错版），失败才回退缓存。
  // 版本更替靠 CACHE_NAME 晋级清旧缓存；CSS/JS 永远拿最新。
  if (url.pathname.startsWith('/static/')) {
    event.respondWith(
      fetch(event.request).then((resp) => {
        if (resp.ok) {
          const clone = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(event.request, clone));
        }
        return resp;
      }).catch(() => caches.match(event.request))
    );
    return;
  }

  // 页面：网络优先，失败时回退缓存
  event.respondWith(
    fetch(event.request).then((resp) => {
      if (resp.ok) {
        const clone = resp.clone();
        caches.open(CACHE_NAME).then((cache) => cache.put(event.request, clone));
      }
      return resp;
    }).catch(() => caches.match(event.request).then((cached) => cached || caches.match('/')))
  );
});
