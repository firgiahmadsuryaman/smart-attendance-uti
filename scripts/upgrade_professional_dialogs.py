"""Install professional confirmation dialogs and notices for Smart Attendance UTI.

Run from the project root:
    python scripts/upgrade_professional_dialogs.py

The script creates a timestamped backup of app/templates/base.html before changing it.
It does not touch the database or application business logic.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "app" / "templates" / "base.html"
CSS_FILE = ROOT / "app" / "static" / "css" / "professional-dialogs.css"
JS_FILE = ROOT / "app" / "static" / "js" / "professional-dialogs.js"
BACKUP_DIR = ROOT / "backups" / f"professional_dialogs_{datetime.now():%Y%m%d_%H%M%S}"
CSS_MARKER = "css/professional-dialogs.css"
JS_MARKER = "js/professional-dialogs.js"


def main() -> int:
    if not BASE.is_file():
        print("PATCH GAGAL: app/templates/base.html tidak ditemukan. Jalankan skrip dari folder utama proyek.")
        return 1
    if not CSS_FILE.is_file() or not JS_FILE.is_file():
        print("PATCH GAGAL: file CSS/JavaScript patch tidak lengkap. Ekstrak ulang ZIP ke folder utama proyek.")
        return 1

    content = BASE.read_text(encoding="utf-8")
    original = content
    changed = False

    if CSS_MARKER not in content:
        css_tag = '<link rel="stylesheet" href="{{ url_for(\'static\', filename=\'css/professional-dialogs.css\') }}">\n'
        if "</head>" not in content.lower():
            print("PATCH GAGAL: tag </head> tidak ditemukan di app/templates/base.html.")
            return 1
        idx = content.lower().rfind("</head>")
        content = content[:idx] + "  " + css_tag + content[idx:]
        changed = True

    if JS_MARKER not in content:
        js_tag = '<script src="{{ url_for(\'static\', filename=\'js/professional-dialogs.js\') }}"></script>\n'
        app_script = '<script src="{{ url_for(\'static\', filename=\'js/app.js\') }}"></script>'
        if app_script in content:
            content = content.replace(app_script, js_tag + app_script, 1)
        elif "</body>" in content.lower():
            idx = content.lower().rfind("</body>")
            content = content[:idx] + "  " + js_tag + content[idx:]
        else:
            print("PATCH GAGAL: tidak menemukan lokasi aman untuk memuat JavaScript dialog.")
            return 1
        changed = True

    if changed:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        backup_path = BACKUP_DIR / "app" / "templates" / "base.html"
        backup_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(BASE, backup_path)
        BASE.write_text(content, encoding="utf-8", newline="\n")
        print(f"Backup dibuat: {backup_path.relative_to(ROOT)}")
        print("base.html diperbarui dengan CSS dan JavaScript dialog profesional.")
    else:
        print("Dialog profesional sudah terpasang. Tidak ada perubahan tambahan.")

    # Report existing patterns the global handler can polish automatically.
    template_root = ROOT / "app" / "templates"
    data_confirm_count = 0
    inline_confirm_count = 0
    alert_count = 0
    if template_root.exists():
        for file in template_root.rglob("*.html"):
            try:
                source = file.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            data_confirm_count += source.count("data-confirm=")
            inline_confirm_count += source.lower().count("confirm(")
            alert_count += source.lower().count("alert(")
    js_root = ROOT / "app" / "static" / "js"
    if js_root.exists():
        for file in js_root.rglob("*.js"):
            if file.name == "professional-dialogs.js":
                continue
            try:
                source = file.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            alert_count += source.lower().count("alert(")

    print(f"Pola data-confirm ditemukan di template: {data_confirm_count}")
    print(f"Pola confirm() inline ditemukan di template: {inline_confirm_count}")
    print(f"Pola alert() ditemukan di template/JavaScript: {alert_count}")
    print("Pemasangan selesai. Tidak ada perubahan database atau data akademik.")
    print("Restart Flask: tekan Ctrl+C lalu jalankan python run.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
