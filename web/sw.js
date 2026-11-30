// Halo service worker: shows Halo notifications (with the Halo icon) even when the
// app is closed, and keeps a copy of the app so it opens away from home (it then
// talks to Halo through ntfy). Always tries the Pi first, so it never shows an old
// version of Halo while the Pi can be reached.
"use strict";

const CACHE = "halo-app";

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));

self.addEventListener("fetch", event => {
  const req = event.request, url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;
  // Away from home the Pi's address may hang instead of failing: give up after 4 s and use the copy.
  const timeout = new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), 4000));
  event.respondWith(Promise.race([fetch(req), timeout]).then(res => {
    if (res.ok) { const copy = res.clone(); caches.open(CACHE).then(c => c.put(req, copy)); }
    return res;
  }).catch(() => caches.match(req).then(hit => hit || (req.mode === "navigate" ? caches.match("/") : Response.error()))));
});

self.addEventListener("push", event => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; }
  catch (e) { data = { title: "Halo", body: event.data ? event.data.text() : "" }; }
  const actions = Array.isArray(data.actions) ? data.actions : [];
  const options = {
    body: data.body || "",
    icon: "/icon-192.png",
    badge: "/icon-192.png",
    tag: data.tag || "halo",
    renotify: true,
    data: { url: data.url || "/", actions },
  };
  // Buttons show on Android and desktop; iPhone ignores them (tap opens Halo instead).
  if (actions.length) options.actions = actions.map(a => ({ action: a.action, title: a.title }));
  event.waitUntil(self.registration.showNotification(data.title || "Halo", options));
});

self.addEventListener("notificationclick", event => {
  event.notification.close();
  const info = event.notification.data || {};
  const button = (info.actions || []).find(a => a.action === event.action);
  if (button) {
    event.waitUntil(fetch(button.url, { method: "POST" }).catch(() => {}));
    return;
  }
  event.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(windows => {
    for (const w of windows) if ("focus" in w) return w.focus();
    return self.clients.openWindow(info.url || "/");
  }));
});
