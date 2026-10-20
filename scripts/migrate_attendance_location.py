"""Non-destructive, idempotent migration for attendance-session location radius fields.

Run from the project root with the project's virtual environment active:
    python scripts/migrate_attendance_location.py

The script adds missing columns only. It does not delete or rewrite existing attendance data.
"""
from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import inspect  # noqa: E402
from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402


NEW_COLUMNS = {
    "location_enabled": "BOOLEAN NOT NULL DEFAULT 0",
    "location_lat": "FLOAT NULL",
    "location_lon": "FLOAT NULL",
    "radius_m": "INTEGER NOT NULL DEFAULT 100",
}


def main() -> int:
    app = create_app()
    with app.app_context():
        inspector = inspect(db.engine)
        if "attendance_sessions" not in inspector.get_table_names():
            print("Tabel attendance_sessions belum ditemukan. Jalankan inisialisasi database dahulu.")
            return 1

        existing_columns = {column["name"] for column in inspector.get_columns("attendance_sessions")}
        missing_columns = [(name, ddl) for name, ddl in NEW_COLUMNS.items() if name not in existing_columns]
        if not missing_columns:
            print("Kolom radius lokasi sudah tersedia. Tidak ada perubahan yang diperlukan.")
            return 0

        dialect = db.engine.dialect.name
        print(f"Database terdeteksi: {dialect}. Menambahkan kolom tanpa menghapus data lama...")
        with db.engine.begin() as connection:
            for name, ddl in missing_columns:
                connection.exec_driver_sql(f"ALTER TABLE attendance_sessions ADD COLUMN {name} {ddl}")
                print(f"  + {name}")

        print("Migrasi selesai. Sesi lama tetap tersimpan dan radius lokasi dinonaktifkan untuk sesi lama.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
