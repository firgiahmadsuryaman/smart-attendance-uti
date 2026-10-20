"""Create new academic-update tables without dropping/recreating old tables."""
from pathlib import Path
import sys

# Python invoked as `python scripts/migrate_academic_updates.py` may put only
# the scripts/ directory on sys.path. Add project root before importing app.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app
from app.extensions import db


def main() -> int:
    app = create_app()
    with app.app_context():
        # This creates only missing tables. Existing tables/records are not rewritten.
        db.create_all()
        required = {"class_announcements", "leave_requests", "push_subscriptions"}
        existing = set(db.metadata.tables)
        missing = required - existing
        if missing:
            print("Peringatan: model belum dimuat, tabel belum tersedia: " + ", ".join(sorted(missing)))
            return 1
        print("Migrasi selesai: class_announcements, leave_requests, push_subscriptions tersedia.")
        print("Tabel lama dan data presensi tidak dihapus.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
