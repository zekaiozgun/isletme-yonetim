// Minimal PWA Service Worker: Android Chrome'da "Uygulamayı yükle"
// desteğini etkinleştirir. Kimlik doğrulamalı sayfaları ve API yanıtlarını
// asla eski (stale) önbellekten dönmez; her zaman ağdan güncel veriyi çeker.
self.addEventListener('install', () => {
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener('fetch', () => {
  // Ağdan normal geçiş (pass-through) - güncel sürü verisini korur.
});
