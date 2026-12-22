// Used only by the website version. Always tries the network first, so the page stays
// current, and falls back to the last copy when the phone is offline.
const CACHE = "pages";
const START = ["./", "app.js", "style.css", "data/hockey.json", "data/hockey-status.json"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(START)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    try {
      const reply = await fetch(e.request.url, { cache: "no-cache" });
      if (reply.ok) e.waitUntil(cache.put(e.request.url, reply.clone()));
      return reply;
    } catch (error) {
      const saved = await cache.match(e.request.url);
      if (saved) return saved;
      throw error;
    }
  })());
});
