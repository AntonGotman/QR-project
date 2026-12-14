const offlineCache = "qrtrail-offline-v2";
const offlinePage = new URL("static/interface/offline.html", self.registration.scope).href;
const offlineImage = new URL("static/interface/errors/offline.webp", self.registration.scope).href;
const themeScript = new URL("static/interface/theme.js", self.registration.scope).href;
const icon = new URL("static/interface/icons/icon-192.png", self.registration.scope).href;

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(offlineCache).then((cache) => cache.addAll([offlinePage, offlineImage, icon, themeScript])));
});
self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys
    .filter((key) => key.startsWith("qrtrail-offline-") && key !== offlineCache)
    .map((key) => caches.delete(key)))));
});
self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method === "GET" && request.mode === "navigate" && new URL(request.url).origin === self.location.origin) {
    event.respondWith(fetch(request).catch(async () => (await caches.match(offlinePage)) || Response.error()));
  } else if ([offlineImage, icon, themeScript].includes(request.url)) {
    event.respondWith(fetch(request).catch(async () => (await caches.match(request)) || Response.error()));
  }
});
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil((async () => {
    const tabs = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const tab = tabs.find((client) => client.url.startsWith(self.registration.scope));
    if (tab) await tab.focus();
    else await self.clients.openWindow(self.registration.scope);
  })());
});
