"""Move Web Push activation from the global top bar into notification pages.
Run from the Smart Attendance project root after extracting this patch ZIP there.
The script creates timestamped backups and is safe to run more than once.
"""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
BACKUP_DIR = ROOT / "backups" / f"push_button_notification_page_{datetime.now():%Y%m%d_%H%M%S}"

PANEL = '''
<section class="push-notification-card" aria-label="Pengaturan notifikasi perangkat">
  <div class="push-notification-card-copy">
    <div class="push-notification-card-icon"><i class="bi bi-bell-fill" aria-hidden="true"></i></div>
    <div>
      <h3>Notifikasi di perangkat ini</h3>
      <p>Aktifkan agar pengumuman kelas, perubahan jadwal, dan informasi perkuliahan dapat muncul sebagai notifikasi meskipun halaman aplikasi tidak sedang dibuka.</p>
    </div>
  </div>
  <button type="button" id="pushEnableButton" class="push-enable-btn push-enable-btn-panel"
    data-config-url="{{ url_for('updates.push_public_key') }}"
    data-subscribe-url="{{ url_for('updates.push_subscribe') }}"
    data-unsubscribe-url="{{ url_for('updates.push_unsubscribe') }}"
    data-worker-url="{{ url_for('service_worker') }}"
    aria-label="Aktifkan notifikasi pada perangkat ini">
    <i class="bi bi-bell" aria-hidden="true"></i><span>Aktifkan Notifikasi</span>
  </button>
</section>
'''

STYLE = '''
    .push-notification-card{display:flex;align-items:center;justify-content:space-between;gap:18px;margin:0 0 20px;padding:18px;border:1px solid #d9e5f3;border-radius:16px;background:linear-gradient(135deg,#f8fbff,#fff)}
    .push-notification-card-copy{display:flex;align-items:flex-start;gap:12px;min-width:0}
    .push-notification-card-icon{width:42px;height:42px;flex:0 0 42px;display:flex;align-items:center;justify-content:center;border-radius:12px;background:#e6efff;color:#2456a6;font-size:1.15rem}
    .push-notification-card h3{font-size:1rem;font-weight:800;color:#173866;margin:0 0 5px}
    .push-notification-card p{font-size:.88rem;line-height:1.5;color:#62728a;margin:0;max-width:640px}
    .push-enable-btn.push-enable-btn-panel{flex:0 0 auto;min-height:46px;padding:11px 16px;justify-content:center;border-radius:11px;font-size:.88rem;white-space:normal}
    .push-enable-btn.push-enable-btn-panel span{display:inline}
    @media(max-width:575.98px){.push-notification-card{display:block;padding:15px;margin-bottom:16px}.push-notification-card-copy{margin-bottom:14px}.push-enable-btn.push-enable-btn-panel{display:flex;width:100%;min-height:48px;padding:12px 14px}.push-enable-btn.push-enable-btn-panel span{display:inline!important;font-size:.9rem}}
'''


def backup(path: Path) -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / path.relative_to(ROOT)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, target)


def insert_panel(content: str, path: Path) -> tuple[str, bool]:
    if 'id="pushEnableButton"' in content or "id='pushEnableButton'" in content:
        return content, False
    block = re.search(r"\{%\s*block\s+content\s*%\}", content)
    if not block:
        raise RuntimeError(f"Tag {{% block content %}} tidak ditemukan di {path.relative_to(ROOT)}")

    # Prefer placing the panel after the page intro heading, while balancing nested divs.
    intro = re.search(r'<div\b(?=[^>]*\bclass\s*=\s*["\'][^"\']*\bpage-intro\b[^"\']*["\'])[^>]*>', content, re.I)
    if intro:
        token_re = re.compile(r'<div\b[^>]*>|</div\s*>', re.I)
        depth = 0
        end = None
        for token in token_re.finditer(content, intro.start()):
            if token.group(0).lower().startswith("</div"):
                depth -= 1
                if depth == 0:
                    end = token.end()
                    break
            else:
                depth += 1
        insertion = end if end is not None else block.end()
    else:
        insertion = block.end()
    return content[:insertion] + "\n" + PANEL + content[insertion:], True


def main() -> int:
    base = ROOT / "app/templates/base.html"
    student_template = ROOT / "app/templates/student/notifications.html"
    lecturer_template = ROOT / "app/templates/updates/notification_center.html"
    js_path = ROOT / "app/static/js/push-notifications.js"
    required = [base, student_template, lecturer_template, js_path]
    missing = [p.relative_to(ROOT).as_posix() for p in required if not p.exists()]
    if missing:
        print("PATCH DIBATALKAN. File berikut tidak ditemukan:")
        for item in missing:
            print(f" - {item}")
        print("Pastikan ZIP diekstrak ke folder utama proyek Smart Attendance yang sudah mendapat upgrade notifikasi.")
        return 1

    changes: list[tuple[Path, str]] = []
    base_content = base.read_text(encoding="utf-8")
    updated = base_content
    # Remove only the push activation button; keep the bell icon/link that opens the inbox.
    updated, removed = re.subn(
        r'<button\b(?=[^>]*\bid\s*=\s*["\']pushEnableButton["\'])[^>]*>.*?</button>',
        '', updated, count=1, flags=re.I | re.S
    )
    if removed:
        updated = re.sub(r'(<div\s+class="topbar-actions">)\s*\n\s*\n', r'\1\n', updated, count=1)
    if ".push-notification-card" not in updated:
        if "</style>" not in updated:
            raise RuntimeError("Penutup </style> tidak ditemukan di base.html")
        updated = updated.replace("</style>", STYLE + "\n  </style>", 1)
    if "js/push-notifications.js" not in updated:
        app_js = '<script src="{{ url_for(\'static\', filename=\'js/app.js\') }}"></script>'
        push_js = '<script src="{{ url_for(\'static\', filename=\'js/push-notifications.js\') }}"></script>'
        if app_js in updated:
            updated = updated.replace(app_js, app_js + "\n" + push_js, 1)
        elif "</body>" in updated:
            updated = updated.replace("</body>", push_js + "\n</body>", 1)
        else:
            raise RuntimeError("Lokasi untuk memuat push-notifications.js tidak ditemukan di base.html")
    if updated != base_content:
        changes.append((base, updated))

    for path in (student_template, lecturer_template):
        content = path.read_text(encoding="utf-8")
        revised, changed = insert_panel(content, path)
        if changed:
            changes.append((path, revised))

    if not changes:
        print("Tidak ada perubahan: tombol sudah berada di halaman Notifikasi.")
        return 0

    for path, content in changes:
        backup(path)
        path.write_text(content, encoding="utf-8", newline="\n")
        print(f"Diperbarui: {path.relative_to(ROOT).as_posix()}")
    print(f"\nSelesai. Backup tersimpan di: {BACKUP_DIR.relative_to(ROOT)}")
    print("Restart Flask, lalu buka Menu Notifikasi di laptop/HP dan coba tombol Aktifkan Notifikasi.")
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"PATCH GAGAL: {type(exc).__name__}: {exc}")
        print("Periksa backup di folder backups jika perubahan sudah sempat dilakukan.")
        raise SystemExit(1)
