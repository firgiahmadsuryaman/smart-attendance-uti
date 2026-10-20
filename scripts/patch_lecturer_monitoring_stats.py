"""Safely add the lecturer monitoring page route and fix its sidebar link.

Run from the project root (with the project's .venv active):
    python scripts/patch_lecturer_monitoring_stats.py

This script backs up the two edited source files and does not alter the database.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
LECTURER_FILE = ROOT / "app" / "blueprints" / "lecturer.py"
BASE_FILE = ROOT / "app" / "templates" / "base.html"

MONITORING_ROUTE = '''@lecturer_bp.route("/monitoring")
@login_required
@role_required("lecturer")
def monitoring():
    """List attendance sessions belonging only to the current lecturer's classes."""
    status_filter = (request.args.get("status") or "ALL").upper()
    if status_filter not in ("ALL", "ACTIVE", "CLOSED"):
        status_filter = "ALL"

    offerings = ClassOffering.query.filter_by(lecturer_id=current_user.id).all()
    offering_ids = [offering.id for offering in offerings]
    if offering_ids:
        sessions = (AttendanceSession.query
                    .filter(AttendanceSession.offering_id.in_(offering_ids))
                    .order_by(AttendanceSession.opened_at.desc())
                    .limit(100).all())
    else:
        sessions = []

    now = datetime.now()
    def is_active(session):
        return session.status == "ACTIVE" and session.closes_at is not None and session.closes_at > now

    if status_filter == "ACTIVE":
        sessions = [session for session in sessions if is_active(session)]
    elif status_filter == "CLOSED":
        sessions = [session for session in sessions if not is_active(session)]

    session_ids = [session.id for session in sessions]
    records = _attendance_rows(sessions)
    counts_by_session = {session_id: {"PRESENT": 0, "LATE": 0, "EXCUSED": 0, "ABSENT": 0} for session_id in session_ids}
    for record in records:
        if record.session_id in counts_by_session and record.status in counts_by_session[record.session_id]:
            counts_by_session[record.session_id][record.status] += 1

    approved_counts = {offering_id: 0 for offering_id in offering_ids}
    approved_enrollments = (CourseEnrollment.query.filter(
        CourseEnrollment.offering_id.in_(offering_ids), CourseEnrollment.status == "APPROVED"
    ).all() if offering_ids else [])
    for enrollment in approved_enrollments:
        approved_counts[enrollment.offering_id] = approved_counts.get(enrollment.offering_id, 0) + 1

    monitoring_rows = []
    for session in sessions:
        counts = counts_by_session.get(session.id, {"PRESENT": 0, "LATE": 0, "EXCUSED": 0, "ABSENT": 0})
        monitoring_rows.append({
            "session": session,
            "active_now": is_active(session),
            "participants": approved_counts.get(session.offering_id, 0),
            "recorded": sum(counts.values()),
            "present": counts["PRESENT"],
            "late": counts["LATE"],
            "excused": counts["EXCUSED"],
            "absent": counts["ABSENT"],
            "cancelled": session.status == "CANCELLED",
        })

    return render_template(
        "lecturer/monitoring.html",
        page_title="Monitoring Presensi",
        monitoring_rows=monitoring_rows,
        status_filter=status_filter,
        now=now,
    )


'''


def backup(path: Path) -> None:
    backup_path = path.with_suffix(path.suffix + ".before_monitoring_stats.bak")
    if not backup_path.exists():
        shutil.copy2(path, backup_path)
        print(f"Backup dibuat: {backup_path.relative_to(ROOT)}")


def patch_lecturer() -> bool:
    if not LECTURER_FILE.exists():
        raise FileNotFoundError(f"File tidak ditemukan: {LECTURER_FILE}")
    content = LECTURER_FILE.read_text(encoding="utf-8")
    if "def monitoring():" in content and 'route("/monitoring")' in content:
        original = content
        content = content.replace(
            '{"PRESENT": 0, "LATE": 0, "ABSENT": 0}',
            '{"PRESENT": 0, "LATE": 0, "EXCUSED": 0, "ABSENT": 0}',
        )
        content = content.replace(
            '            "late": counts["LATE"],\n            "absent": counts["ABSENT"],',
            '            "late": counts["LATE"],\n            "excused": counts["EXCUSED"],\n            "absent": counts["ABSENT"],\n            "cancelled": session.status == "CANCELLED",',
        )
        if content != original:
            backup(LECTURER_FILE)
            LECTURER_FILE.write_text(content, encoding="utf-8", newline="\n")
            print("Route lecturer.monitoring diperbarui untuk status Izin dan kelas ditiadakan.")
            return True
        print("Route lecturer.monitoring sudah tersedia dan mendukung status terbaru.")
        return False

    anchor = '@lecturer_bp.route("/sessions/<int:session_id>")\n@login_required\n@role_required("lecturer")\ndef session_detail(session_id):'
    if anchor not in content:
        raise RuntimeError(
            "Titik sisip route sesi tidak ditemukan di lecturer.py. File tidak diubah; "
            "kirimkan file app/blueprints/lecturer.py yang sedang dipakai."
        )

    backup(LECTURER_FILE)
    content = content.replace(anchor, MONITORING_ROUTE + anchor, 1)
    LECTURER_FILE.write_text(content, encoding="utf-8", newline="\n")
    print("Route /lecturer/monitoring ditambahkan ke app/blueprints/lecturer.py.")
    return True


def patch_base() -> bool:
    if not BASE_FILE.exists():
        raise FileNotFoundError(f"File tidak ditemukan: {BASE_FILE}")
    content = BASE_FILE.read_text(encoding="utf-8")
    lines = content.splitlines(keepends=True)
    changed = False
    for index, line in enumerate(lines):
        if "Monitoring Presensi" not in line:
            continue
        updated = line
        updated = updated.replace(
            "{% if request.endpoint == 'lecturer.session_detail' %}active{% endif %}",
            "{% if request.endpoint in ['lecturer.monitoring','lecturer.session_detail'] %}active{% endif %}",
        )
        updated = updated.replace(
            "href=\"{{ url_for('lecturer.classes') }}\"",
            "href=\"{{ url_for('lecturer.monitoring') }}\"",
        )
        if updated != line:
            lines[index] = updated
            changed = True
        break

    if not changed:
        if "url_for('lecturer.monitoring')" in content and "Monitoring Presensi" in content:
            print("Link sidebar Monitoring Presensi sudah diarahkan ke route monitoring.")
            return False
        raise RuntimeError(
            "Link sidebar 'Monitoring Presensi' tidak ditemukan atau formatnya berbeda. "
            "File base.html tidak diubah."
        )

    backup(BASE_FILE)
    BASE_FILE.write_text("".join(lines), encoding="utf-8", newline="\n")
    print("Link sidebar Monitoring Presensi diperbaiki di app/templates/base.html.")
    return True


def main() -> int:
    try:
        patch_lecturer()
        patch_base()
    except Exception as exc:
        print(f"PATCH GAGAL: {type(exc).__name__}: {exc}")
        return 1

    print("Selesai. Database dan paket Python tidak diubah.")
    print("Restart Flask dengan Ctrl+C lalu python run.py.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
