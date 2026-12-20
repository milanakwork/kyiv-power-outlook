/* Сайт без інтернету: під час відключення зв'язок часто зникає, а графік потрібен саме тоді.
 * Спершу завжди мережа, збережена копія — лише коли мережа не відповіла. Тому нова версія
 * сайту й свіжі дані ніколи не чекають на кеш. Чужі адреси (тривога, адреси, карта) не чіпаємо. */
const CACHE = "kpo-1", WAIT_MS = 8000;
const CORE = ["./", "style.css", "app.js", "data.json", "favicon.svg", "manifest.webmanifest"];
// Ключ без ?v=…: у кеші одна, остання копія кожного файла
const key = (url) => { const u = new URL(url, self.registration.scope); return u.origin + u.pathname.replace(/index\.html$/, ""); };

self.addEventListener("install", (e) => {
  self.skipWaiting();
  e.waitUntil(caches.open(CACHE).then((c) => Promise.all(CORE.map(async (f) => {
    const r = await fetch(f, { cache: "no-cache" });
    if (r.ok) await c.put(key(f), r);
  }))));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k.startsWith("kpo-") && k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET" || !req.url.startsWith(self.registration.scope)) return;
  e.respondWith((async () => {
    const cache = await caches.open(CACHE), saved = await cache.match(key(req.url));
    const net = fetch(req).then((r) => {
      if (r.ok) { const copy = r.clone(); e.waitUntil(cache.put(key(req.url), copy)); }
      return r;
    });
    if (!saved) return net;
    const slow = new Promise((ok) => setTimeout(() => ok(saved), WAIT_MS));   // «ледь живий» зв'язок
    return Promise.race([net.then((r) => (r.ok ? r : saved)), slow]).catch(() => saved);
  })());
});
