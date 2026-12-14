"""Enable safe server-side traceback logging for face enrollment failures.

Run from the Smart Attendance project root with the project's .venv active:
    python scripts/enable_face_enroll_error_logging.py

Creates a one-time backup of app/blueprints/student.py before editing.
Does not touch the database or biometric records.
"""
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "app" / "blueprints" / "student.py"
BACKUP = TARGET.with_suffix(".py.before_face_debug.bak")

OLD = '''    except Exception:
        db.session.rollback()
        return jsonify(ok=False, message="Pendaftaran wajah gagal karena kesalahan sistem. Silakan coba kembali."), 500
'''
NEW = '''    except Exception:
        db.session.rollback()
        import logging
        logging.exception(
            "FACE_ENROLL_ERROR: endpoint /student/api/face/enroll failed for user_id=%s",
            current_user.id,
        )
        return jsonify(ok=False, message="Pendaftaran wajah gagal karena kesalahan sistem. Periksa CMD untuk detail error."), 500
'''


def main() -> int:
    if not TARGET.is_file():
        print(f"ERROR: File target tidak ditemukan: {TARGET}")
        print("Jalankan skrip ini dari paket yang diekstrak ke folder utama proyek.")
        return 1

    source = TARGET.read_text(encoding="utf-8")
    if "FACE_ENROLL_ERROR: endpoint /student/api/face/enroll" in source:
        print("Logging diagnostik sudah aktif; tidak ada perubahan dilakukan.")
        return 0

    if OLD not in source:
        print("ERROR: Blok error pendaftaran wajah tidak cocok dengan versi student.py ini.")
        print("Tidak ada file yang diubah. Kirim app/blueprints/student.py versi sekarang untuk disesuaikan.")
        return 2

    if not BACKUP.exists():
        BACKUP.write_text(source, encoding="utf-8", newline="\n")
        print(f"Backup dibuat: {BACKUP}")

    updated = source.replace(OLD, NEW, 1)
    TARGET.write_text(updated, encoding="utf-8", newline="\n")
    compile(updated, str(TARGET), "exec")
    print("Berhasil mengaktifkan traceback pada endpoint pendaftaran wajah.")
    print("Tidak ada database atau data wajah yang diubah.")
    print("Berikutnya: hentikan Flask dengan Ctrl+C, jalankan python run.py, ulangi pendaftaran wajah,")
    print("lalu salin traceback yang diawali FACE_ENROLL_ERROR dari CMD.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
