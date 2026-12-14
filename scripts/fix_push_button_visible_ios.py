"""Keep the Push activation button visible on iPhone/iPad Safari and explain setup.
Run from the Smart Attendance project root. Makes a timestamped backup.
"""
from datetime import datetime
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app" / "static" / "js" / "push-notifications.js"
BACKUP_DIR = ROOT / "backups" / f"push_button_ios_visibility_{datetime.now():%Y%m%d_%H%M%S}"
OLD = """  const button = document.getElementById('pushEnableButton');
  if (!button || !('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
    if (button) button.hidden = true;
    return;
  }
"""
NEW = """  const button = document.getElementById('pushEnableButton');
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
        window.alert('Untuk mengaktifkan notifikasi di iPhone/iPad:\\n\\n1. Tekan tombol Bagikan (Share) di browser.\\n2. Pilih Tambahkan ke Layar Utama (Add to Home Screen).\\n3. Buka Smart Attendance dari ikon baru di Layar Utama.\\n4. Masuk ke menu Notifikasi, lalu tekan Aktifkan Notifikasi.\\n\\nWeb Push di iPhone/iPad memerlukan iOS/iPadOS 16.4 atau lebih baru.');
      } else if (isIOSDevice) {
        window.alert('Web Push belum tersedia pada browser/perangkat ini. Pastikan iOS/iPadOS sudah versi 16.4 atau lebih baru, lalu buka aplikasi dari ikon di Layar Utama.');
      } else {
        window.alert('Browser ini belum mendukung Web Push pada sesi ini. Coba gunakan Chrome atau Edge versi terbaru melalui alamat HTTPS.');
      }
    });
    return;
  }
"""

def main() -> int:
    if not JS.exists():
        print("PATCH GAGAL: app/static/js/push-notifications.js tidak ditemukan.")
        print("Pastikan skrip dijalankan dari folder utama proyek Smart Attendance UTI.")
        return 1
    content = JS.read_text(encoding="utf-8")
    if "Keep the activation control" in content or "not a normal Safari tab" in content:
        print("Tidak ada perubahan: perbaikan visibilitas tombol sudah terpasang.")
        return 0
    if OLD not in content:
        print("PATCH GAGAL: bagian pemeriksaan dukungan Web Push tidak sesuai versi skrip ini.")
        print("Tidak ada file yang diubah. Kirim output ini agar patch disesuaikan.")
        return 1
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    backup_path = BACKUP_DIR / "app" / "static" / "js" / "push-notifications.js"
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(JS, backup_path)
    JS.write_text(content.replace(OLD, NEW, 1), encoding="utf-8", newline="\n")
    print("Diperbarui: app/static/js/push-notifications.js")
    print(f"Backup tersimpan di: {backup_path.relative_to(ROOT)}")
    print("Selesai. Restart Flask dan muat ulang halaman Notifikasi di HP.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
