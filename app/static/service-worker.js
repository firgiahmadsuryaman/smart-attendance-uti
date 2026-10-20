/* Smart Attendance UTI service worker: handles background Web Push notifications. */
self.addEventListener('install', (event) => { self.skipWaiting(); });
self.addEventListener('activate', (event) => { event.waitUntil(self.clients.claim()); });
self.addEventListener('push', (event) => {
  let payload = {};
  try { payload = event.data ? event.data.json() : {}; } catch (_) { payload = {body: event.data ? event.data.text() : ''}; }
  const title = payload.title || 'Smart Attendance UTI';
  const options = {
    body: payload.body || 'Ada pembaruan di Smart Attendance.',
    icon: '/static/images/logo-teknokrat.png',
    badge: '/static/images/logo-teknokrat.png',
    tag: payload.tag || 'smart-attendance-update',
    renotify: false,
    data: {url: payload.url || '/', receivedAt: Date.now()},
    vibrate: [100, 50, 100],
  };
  event.waitUntil(self.registration.showNotification(title, options));
});
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const target = new URL(event.notification.data && event.notification.data.url || '/', self.location.origin);
  if (target.origin !== self.location.origin) target.href = self.location.origin + '/';
  event.waitUntil((async () => {
    const openClients = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
    for (const client of openClients) {
      if (new URL(client.url).origin === self.location.origin) {
        if ('navigate' in client) await client.navigate(target.href);
        return client.focus();
      }
    }
    return self.clients.openWindow(target.href);
  })());
});
