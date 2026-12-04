const CACHE_NAME = "sight-one-pwa-v1";
const STATIC_ASSETS = [
  "/manifest.json",
  "/static/style.css",
  "/static/app.js",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(STATIC_ASSETS))
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key !== CACHE_NAME)
          .map((key) => caches.delete(key))
      )
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  // Never intercept dynamic IVR webhooks, uploads, or live audio streams
  if (
    url.pathname.startsWith("/exotel") ||
    url.pathname.startsWith("/voice") ||
    url.pathname.startsWith("/gather") ||
    url.pathname.startsWith("/upload") ||
    url.pathname.startsWith("/audio") ||
    url.pathname.startsWith("/api/")
  ) {
    return;
  }

  // Network-first strategy for HTML & fresh content, falling back to cache when offline
  event.respondWith(
    fetch(req)
      .then((res) => {
        if (res && res.status === 200 && url.origin === self.location.origin) {
          const clone = res.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(req, clone));
        }
        return res;
      })
      .catch(() => caches.match(req))
  );
});
