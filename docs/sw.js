// Lets the home-screen app open offline with the last prices it saw.
// Always asks the network first (skipping the browser's own cache), so a new
// version or a new scan shows up right away; the saved copy is only a fallback.
const CACHE = "yhz-1";
const SHELL = ["./", "app.css", "lib.js", "land.js", "art.js", "app.js", "data/deals.json", "manifest.webmanifest", "icons/icon-192.png"];
self.addEventListener("install", e => { self.skipWaiting(); e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL))); });
self.addEventListener("activate", e => e.waitUntil(
  caches.keys().then(ks => Promise.all(ks.filter(k => k.startsWith("yhz-") && k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  const key = url.origin + url.pathname;
  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const net = fetch(url.href, {cache: "no-cache"}).then(r => { if (r.ok) e.waitUntil(cache.put(key, r.clone())); return r; });
    net.catch(() => {});
    const slow = new Promise(ok => setTimeout(ok, 6000));  // on a very weak signal, show the saved copy
    try {
      const r = await Promise.race([net, slow]);
      if (r) return r;
    } catch {}
    return (await cache.match(key)) || net;
  })());
});
