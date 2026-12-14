(() => {
  'use strict';
  const button = document.getElementById('pushEnableButton');
  if (!button) return;

  // On iPhone/iPad, Web Push is available to web apps launched from the Home Screen,
  // not a normal Safari tab. Never hide the activation control; explain what to do.
  const isIOSDevice = /iPhone|iPad|iPod/i.test(navigator.userAgent) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const isStandalonePWA = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  const hasPushAPIs = ('serviceWorker' in navigator) && ('PushManager' in window) && ('Notification' in window);

  if ((isIOSDevice && !isStandalonePWA) || !hasPushAPIs) {
    button.hidden = false;
    button.disabled = false;
    button.addEventListener('click', () => {
      if (isIOSDevice && !isStandalonePWA) {
        window.alert('Untuk mengaktifkan notifikasi di iPhone/iPad:\n\n1. Tekan tombol Bagikan (Share) di browser.\n2. Pilih Tambahkan ke Layar Utama (Add to Home Screen).\n3. Buka Smart Attendance dari ikon baru di Layar Utama.\n4. Masuk ke menu Notifikasi, lalu tekan Aktifkan Notifikasi.\n\nWeb Push di iPhone/iPad memerlukan iOS/iPadOS 16.4 atau lebih baru.');
      } else if (isIOSDevice) {
        window.alert('Web Push belum tersedia pada browser/perangkat ini. Pastikan iOS/iPadOS sudah versi 16.4 atau lebih baru, lalu buka aplikasi dari ikon di Layar Utama.');
      } else {
        window.alert('Browser ini belum mendukung Web Push pada sesi ini. Coba gunakan Chrome atau Edge versi terbaru melalui alamat HTTPS.');
      }
    });
    return;
  }
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || '';
  const configUrl = button.dataset.configUrl;
  const subscribeUrl = button.dataset.subscribeUrl;
  const unsubscribeUrl = button.dataset.unsubscribeUrl;
  const workerUrl = button.dataset.workerUrl || '/service-worker.js';
  let registration = null;
  let pushConfig = {enabled: false, publicKey: ''};

  const setButton = (label, enabled = false) => {
    button.innerHTML = enabled
      ? '<i class="bi bi-bell-fill" aria-hidden="true"></i><span>Notifikasi Aktif</span>'
      : '<i class="bi bi-bell" aria-hidden="true"></i><span>' + label + '</span>';
    button.classList.toggle('is-enabled', enabled);
    button.title = enabled ? 'Push notification aktif pada perangkat ini' : label;
  };

  const requestJson = async (url, payload) => {
    const response = await fetch(url, {
      method: 'POST', credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrfToken},
      body: JSON.stringify(payload),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || data.ok === false) throw new Error(data.message || 'Permintaan notifikasi gagal.');
    return data;
  };

  const decodeVapidKey = (base64String) => {
    const padding = '='.repeat((4 - base64String.length % 4) % 4);
    const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
    const raw = window.atob(base64);
    return Uint8Array.from(raw, (character) => character.charCodeAt(0));
  };

  const syncSubscription = async (subscription) => {
    const json = subscription.toJSON();
    await requestJson(subscribeUrl, {endpoint: json.endpoint, keys: json.keys || {}});
  };

  const init = async () => {
    try {
      const configResponse = await fetch(configUrl, {credentials: 'same-origin', cache: 'no-store'});
      pushConfig = await configResponse.json();
      registration = await navigator.serviceWorker.register(workerUrl, {scope: '/'});
      await navigator.serviceWorker.ready;
      const existing = await registration.pushManager.getSubscription();
      if (existing && pushConfig.enabled) {
        await syncSubscription(existing);
        setButton('Notifikasi Aktif', true);
      } else if (Notification.permission === 'denied') {
        setButton('Izin Notifikasi Ditolak');
        button.title = 'Ubah izin notifikasi lewat pengaturan browser';
      }
    } catch (error) {
      console.warn('Push notification belum siap:', error);
      button.title = 'Notifikasi push belum tersedia pada koneksi/perangkat ini';
    }
  };

  button.addEventListener('click', async () => {
    button.disabled = true;
    try {
      if (!pushConfig.enabled || !pushConfig.publicKey) {
        window.alert('Push notification belum dikonfigurasi di server. Notifikasi dalam aplikasi tetap berfungsi. Admin perlu memasang VAPID key sesuai petunjuk upgrade.');
        return;
      }
      await navigator.serviceWorker.ready;
      const existing = await registration.pushManager.getSubscription();
      if (existing) {
        if (!window.confirm('Nonaktifkan push notification pada perangkat ini?')) return;
        await requestJson(unsubscribeUrl, {endpoint: existing.endpoint});
        await existing.unsubscribe();
        setButton('Aktifkan Notifikasi');
        return;
      }
      const permission = await Notification.requestPermission();
      if (permission !== 'granted') {
        setButton(permission === 'denied' ? 'Izin Notifikasi Ditolak' : 'Aktifkan Notifikasi');
        window.alert('Izin notifikasi belum diberikan. Anda tetap bisa melihat pemberitahuan di menu Notifikasi.');
        return;
      }
      const subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: decodeVapidKey(pushConfig.publicKey),
      });
      await syncSubscription(subscription);
      setButton('Notifikasi Aktif', true);
      window.alert('Berhasil! Perangkat ini terdaftar menerima notifikasi Smart Attendance.');
    } catch (error) {
      console.error(error);
      window.alert(error.message || 'Notifikasi belum dapat diaktifkan. Pastikan menggunakan HTTPS dan browser mendukung Web Push.');
    } finally {
      button.disabled = false;
    }
  });
  init();
})();
