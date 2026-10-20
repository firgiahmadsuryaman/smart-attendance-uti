#!/usr/bin/env python3
"""Non-destructive migration for per-meeting online/offline modes.

Run from the project root with the project's virtual environment active:
    python scripts/migrate_class_schedule_modes.py

Supports the configured database engine (including SQLite and MySQL). Adds
missing columns and backfills old rows; it never deletes attendance or schedule data.
"""
from __future__ import annotations

from pathlib import Path
import sys

# Ensure the project root (parent of scripts/) is importable when this file
# is executed as: python scripts\<script>.py on Windows.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


from sqlalchemy import inspect

from app import create_app
from app.extensions import db


def main() -> int:
    app = create_app()
    with app.app_context():
        inspector = inspect(db.engine)
        tables = set(inspector.get_table_names())
        required = {"class_schedules", "class_offerings"}
        if not required.issubset(tables):
            print("Tabel class_schedules/class_offerings tidak ditemukan. Jalankan init-db pada database yang benar terlebih dahulu.")
            return 1

        columns = {col["name"] for col in inspector.get_columns("class_schedules")}
        with db.engine.begin() as connection:
            if "delivery_mode" not in columns:
                connection.exec_driver_sql("ALTER TABLE class_schedules ADD COLUMN delivery_mode VARCHAR(20) NULL")
                print("Kolom class_schedules.delivery_mode ditambahkan.")
            if "online_url" not in columns:
                connection.exec_driver_sql("ALTER TABLE class_schedules ADD COLUMN online_url VARCHAR(500) NULL")
                print("Kolom class_schedules.online_url ditambahkan.")

            connection.exec_driver_sql("""
                UPDATE class_schedules
                SET delivery_mode = COALESCE(
                    (SELECT UPPER(COALESCE(class_offerings.delivery_mode, 'OFFLINE'))
                     FROM class_offerings
                     WHERE class_offerings.id = class_schedules.offering_id),
                    'OFFLINE'
                )
                WHERE delivery_mode IS NULL OR TRIM(delivery_mode) = ''
            """)
            connection.exec_driver_sql("""
                UPDATE class_schedules
                SET online_url = (
                    SELECT class_offerings.online_url
                    FROM class_offerings
                    WHERE class_offerings.id = class_schedules.offering_id
                )
                WHERE UPPER(COALESCE(delivery_mode, 'OFFLINE')) = 'ONLINE'
                  AND (online_url IS NULL OR TRIM(online_url) = '')
            """)

        final_inspector = inspect(db.engine)
        final_columns = {col["name"] for col in final_inspector.get_columns("class_schedules")}
        if not {"delivery_mode", "online_url"}.issubset(final_columns):
            print("Migrasi belum lengkap; periksa log database.")
            return 1
        print(f"Migrasi selesai pada database {db.engine.dialect.name}. Mode dan tautan per pertemuan tersedia.")
        print("Data jadwal dan presensi lama tetap dipertahankan.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
