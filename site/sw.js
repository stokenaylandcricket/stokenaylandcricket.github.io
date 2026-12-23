// Keeps a copy of the app on the phone so the clicker and last-seen stats open without reception.
const CACHE = 'sncc-v1';
const SHELL = ['./', 'data/stats.json', 'manifest.webmanifest', 'icons/crest.png', 'icons/icon-192.png'];
self.addEventListener('install', e => e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(
  caches.keys().then(ks => Promise.all(ks.filter(k => k.startsWith('sncc-') && k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  const font = /^fonts\.(googleapis|gstatic)\.com$/.test(url.hostname);
  if (e.request.method !== 'GET' || (url.origin !== location.origin && !font)) return;
  const key = e.request.mode === 'navigate' ? './' : e.request;
  const fromNet = fetch(e.request).then(r => {
    if (r.ok) { const copy = r.clone(); e.waitUntil(caches.open(CACHE).then(c => c.put(key, copy))); }
    return r;
  });
  if (font) { fromNet.catch(() => {}); e.respondWith(caches.match(key).then(hit => hit || fromNet)); return; }
  // Fresh copy first, but don't leave someone waiting on one bar of reception.
  const slow = new Promise(res => setTimeout(res, 4000)).then(() => caches.match(key));
  e.respondWith(Promise.race([fromNet, slow.then(hit => hit || fromNet)]).catch(() => caches.match(key).then(hit => hit || Response.error())));
});
