/*
 * FieldWatch Service Worker (online-only App).
 * Cacht die App-Shell + gebaute Bundles, nie API-Antworten oder non-GET.
 * Version bei jedem Build mit neuen Hashes erhoehen.
 */
const CACHE = "fieldwatch-v0.5.0";
const PRECACHE = [
  "/",
  "/index.html",
  "/manifest.webmanifest",
  "/favicon.svg",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon-maskable-512.png",
  "/icons/apple-touch-icon-180.png",
];

async function precacheShell() {
  const cache = await caches.open(CACHE);
  await cache.addAll(PRECACHE);
  try {
    const res = await fetch("/index.html", { cache: "no-store" });
    if (!res.ok) return;
    const html = await res.text();
    const assets = [...html.matchAll(/(?:src|href)="(\/assets\/[^"]+)"/g)].map((m) => m[1]);
    await Promise.all(
      [...new Set(assets)].map((url) => cache.add(url).catch(() => undefined))
    );
  } catch {
    /* Assets werden beim ersten Online-Aufruf nachgecacht. */
  }
}

self.addEventListener("install", (event) => {
  event.waitUntil(precacheShell().then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key.startsWith("fieldwatch-") && key !== CACHE)
            .map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  const path = url.pathname;

  // API, Health und Service-Worker-Skript selbst nie cachen.
  if (
    path.startsWith("/api/") ||
    path === "/healthz" ||
    path === "/sw.js" ||
    path === "/manifest.webmanifest"
  ) {
    return;
  }

  // Navigation: Netz zuerst, bei Fehler die gecachte App-Shell (auch fuer Deep-Links).
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((res) => {
          if (!res.ok) throw new Error(`HTTP ${res.status}`);
          return res;
        })
        .catch(async () => {
          const cached =
            (await caches.match("/index.html")) || (await caches.match("/"));
          return (
            cached ||
            new Response("FieldWatch ist offline und die App-Shell wurde noch nicht geladen.", {
              status: 503,
              headers: { "content-type": "text/plain; charset=utf-8" },
            })
          );
        })
    );
    return;
  }

  // Statische Assets: Cache zuerst, online nachladen und ablegen.
  event.respondWith(
    caches.match(request).then((cached) => {
      if (cached) return cached;
      return fetch(request)
        .then((res) => {
          if (res.ok && res.type === "basic") {
            const copy = res.clone();
            caches.open(CACHE).then((cache) => cache.put(request, copy)).catch(() => undefined);
          }
          return res;
        })
        .catch(async () => {
          const fallback = await caches.match(request);
          if (fallback) return fallback;
          return new Response("", { status: 504, statusText: "Offline" });
        });
    })
  );
});
