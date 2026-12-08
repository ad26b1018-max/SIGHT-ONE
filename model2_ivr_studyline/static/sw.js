const CACHE_NAME = "sight-one-pwa-v7";
const STATIC_ASSETS = [
  "/manifest.json",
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
  // Never intercept dynamic pages, API sync, IVR webhooks, uploads, downloads, or live audio streams
  if (
    url.pathname === "/" ||
    url.pathname.startsWith("/studio") ||
    url.pathname.startsWith("/library") ||
    url.pathname.startsWith("/notes") ||
    url.pathname.startsWith("/voice") ||
    url.pathname.startsWith("/login") ||
    url.pathname.startsWith("/auth") ||
    url.pathname.startsWith("/exotel") ||
    url.pathname.startsWith("/gather") ||
    url.pathname.startsWith("/upload") ||
    url.pathname.startsWith("/practice") ||
    url.pathname.startsWith("/download") ||
    url.pathname.startsWith("/audio") ||
    url.pathname.startsWith("/api/")
  ) {
    return;
  }

  // Network-first only for static shell assets (never serve stale JS/CSS across deploys)
  event.respondWith(
    fetch(req, { cache: "no-cache" })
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
