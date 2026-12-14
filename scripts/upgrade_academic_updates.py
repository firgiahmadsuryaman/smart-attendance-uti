"""Patch the existing Smart Attendance UTI project with announcements, leave requests and Web Push.

Run this once from the project root after extracting the upgrade ZIP into that folder.
The script makes backups before editing existing source files. It does not delete data.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
BACKUP_DIR = ROOT / "backups" / f"academic_updates_{datetime.now():%Y%m%d_%H%M%S}"

MODELS_SNIPPET = r'''

class ClassAnnouncement(db.Model):
    """A lecturer announcement scoped to one class offering and optionally a meeting date."""
    __tablename__ = "class_announcements"

    id = db.Column(db.Integer, primary_key=True)
    offering_id = db.Column(db.Integer, db.ForeignKey("class_offerings.id"), nullable=False, index=True)
    meeting_date = db.Column(db.Date, nullable=True, index=True)
    kind = db.Column(db.String(24), nullable=False, default="GENERAL", index=True)
    title = db.Column(db.String(180), nullable=False)
    message = db.Column(db.Text, nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)

    offering = db.relationship("ClassOffering")
    created_by = db.relationship("User", foreign_keys=[created_by_id])


class LeaveRequest(db.Model):
    """Student leave request for a specific class offering and calendar date."""
    __tablename__ = "leave_requests"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    offering_id = db.Column(db.Integer, db.ForeignKey("class_offerings.id"), nullable=False, index=True)
    meeting_date = db.Column(db.Date, nullable=False, index=True)
    leave_type = db.Column(db.String(32), nullable=False)
    custom_type = db.Column(db.String(100), nullable=True)
    reason = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="PENDING", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    review_note = db.Column(db.String(255), nullable=True)

    student = db.relationship("User", foreign_keys=[student_id])
    offering = db.relationship("ClassOffering")
    reviewed_by = db.relationship("User", foreign_keys=[reviewed_by_id])

    __table_args__ = (db.UniqueConstraint("student_id", "offering_id", "meeting_date", name="uq_leave_student_offering_date"),)


class PushSubscription(db.Model):
    """Browser/device endpoint for Web Push. Endpoint itself is not indexed due to URL length."""
    __tablename__ = "push_subscriptions"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    endpoint = db.Column(db.Text, nullable=False)
    endpoint_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)
    p256dh = db.Column(db.String(200), nullable=False)
    auth = db.Column(db.String(100), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    user = db.relationship("User", foreign_keys=[user_id])
'''

CLOSE_SESSION_SNIPPET = '''    approved = CourseEnrollment.query.filter_by(offering_id=session.offering_id, status="APPROVED").all()
    from ..models import LeaveRequest
    approved_leave_ids = {item.student_id for item in LeaveRequest.query.filter_by(
        offering_id=session.offering_id, meeting_date=session.opened_at.date(), status="APPROVED"
    ).all()}
    existing = {a.student_id for a in Attendance.query.filter_by(session_id=session.id).all()}
'''


def backup(path: Path) -> None:
    if not path.exists():
        raise FileNotFoundError(f"File wajib tidak ditemukan: {path.relative_to(ROOT)}")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / path.relative_to(ROOT)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, target)


def patch_models() -> bool:
    path = ROOT / "app/models.py"
    content = path.read_text(encoding="utf-8")
    if "class LeaveRequest(db.Model)" in content and "class ClassAnnouncement(db.Model)" in content and "class PushSubscription(db.Model)" in content:
        print("Model pengumuman, izin, dan push sudah tersedia.")
        return False
    anchor = "class ActivityLog(db.Model):"
    if anchor not in content:
        raise RuntimeError("Titik sisip ClassAnnouncement/LeaveRequest tidak ditemukan pada app/models.py.")
    backup(path)
    content = content.replace(anchor, MODELS_SNIPPET + "\n\n" + anchor, 1)
    path.write_text(content, encoding="utf-8", newline="\n")
    print("Model ClassAnnouncement, LeaveRequest, dan PushSubscription ditambahkan.")
    return True


def patch_app_factory() -> bool:
    path = ROOT / "app/__init__.py"
    content = path.read_text(encoding="utf-8")
    changed = False
    if "from .blueprints.updates import updates_bp" not in content:
        anchor = "    from .blueprints.student import student_bp\n"
        if anchor not in content:
            raise RuntimeError("Import student_bp tidak ditemukan pada app/__init__.py.")
        content = content.replace(anchor, anchor + "    from .blueprints.updates import updates_bp\n", 1)
        changed = True
    if "app.register_blueprint(updates_bp)" not in content:
        anchor = "    app.register_blueprint(student_bp)\n"
        if anchor not in content:
            raise RuntimeError("Registrasi student_bp tidak ditemukan pada app/__init__.py.")
        content = content.replace(anchor, anchor + "    app.register_blueprint(updates_bp)\n", 1)
        changed = True
    if 'app.add_url_rule("/service-worker.js"' not in content:
        anchor = "    @app.before_request\n"
        routes = '''    # Root-scoped service worker enables push notifications while the website is closed.
    from flask import send_from_directory

    def _serve_service_worker():
        response = send_from_directory(app.static_folder, "service-worker.js", mimetype="application/javascript")
        response.headers["Service-Worker-Allowed"] = "/"
        response.headers["Cache-Control"] = "no-cache"
        return response

    def _serve_pwa_manifest():
        return send_from_directory(app.static_folder, "manifest.webmanifest", mimetype="application/manifest+json")

    app.add_url_rule("/service-worker.js", endpoint="service_worker", view_func=_serve_service_worker, methods=["GET"])
    app.add_url_rule("/manifest.webmanifest", endpoint="pwa_manifest", view_func=_serve_pwa_manifest, methods=["GET"])

'''
        if anchor not in content:
            raise RuntimeError("Hook before_request tidak ditemukan pada app/__init__.py.")
        content = content.replace(anchor, routes + anchor, 1)
        changed = True
    if changed:
        backup(path)
        path.write_text(content, encoding="utf-8", newline="\n")
        print("Blueprint updates dan route PWA didaftarkan.")
    else:
        print("App factory sudah terhubung ke blueprint updates dan route PWA.")
    return changed


def patch_base_template() -> bool:
    path = ROOT / "app/templates/base.html"
    content = path.read_text(encoding="utf-8")
    original = content

    if 'rel="manifest"' not in content:
        content = content.replace('  <meta name="csrf-token" content="{{ csrf_token() }}">',
            '  <meta name="csrf-token" content="{{ csrf_token() }}">\n  <meta name="theme-color" content="#173866">\n  <link rel="manifest" href="{{ url_for(\'pwa_manifest\') }}">', 1)

    # New lecturer navigation links after statistics; retain existing Monitoring Presensi routing.
    if "updates.lecturer_announcements" not in content:
        anchor = next((line for line in content.splitlines(keepends=True) if "url_for('lecturer.statistics')" in line and "Statistik Kehadiran" in line), None)
        if not anchor:
            raise RuntimeError("Menu Statistik Kehadiran tidak ditemukan di base.html.")
        addition = '''        <a class="side-link {% if request.endpoint == 'updates.lecturer_announcements' %}active{% endif %}" href="{{ url_for('updates.lecturer_announcements') }}"><i class="bi bi-megaphone"></i><span>Pengumuman Kelas</span></a>\n        <a class="side-link {% if request.endpoint in ['updates.lecturer_leave_requests','updates.review_leave_request'] %}active{% endif %}" href="{{ url_for('updates.lecturer_leave_requests') }}"><i class="bi bi-file-earmark-medical"></i><span>Pengajuan Izin Mahasiswa</span></a>\n        <a class="side-link {% if request.endpoint == 'updates.lecturer_notifications' %}active{% endif %}" href="{{ url_for('updates.lecturer_notifications') }}"><i class="bi bi-bell"></i><span>Notifikasi <span class="nav-count">{{ unread_notifications if unread_notifications else '' }}</span></span></a>\n'''
        content = content.replace(anchor, anchor + addition, 1)

    if "updates.student_leave_requests" not in content:
        anchor = next((line for line in content.splitlines(keepends=True) if "url_for('student.notifications')" in line and "side-link" in line), None)
        if not anchor:
            raise RuntimeError("Menu Notifikasi mahasiswa tidak ditemukan di base.html.")
        addition = '''        <a class="side-link {% if request.endpoint == 'updates.student_announcements' %}active{% endif %}" href="{{ url_for('updates.student_announcements') }}"><i class="bi bi-megaphone"></i><span>Pengumuman Kelas</span></a>\n        <a class="side-link {% if request.endpoint == 'updates.student_leave_requests' %}active{% endif %}" href="{{ url_for('updates.student_leave_requests') }}"><i class="bi bi-file-earmark-medical"></i><span>Ajukan Izin</span></a>\n'''
        content = content.replace(anchor, anchor + addition, 1)

    # Add in-app inbox access for lecturers as well as students.
    old_bell = "        {% if current_user.role == 'student' %}<a class=\"topbar-action\" href=\"{{ url_for('student.notifications') }}\" title=\"Notifikasi\"><i class=\"bi bi-bell\"></i></a>{% endif %}"
    new_bell = "        {% if current_user.role == 'student' %}<a class=\"topbar-action\" href=\"{{ url_for('student.notifications') }}\" title=\"Notifikasi\"><i class=\"bi bi-bell\"></i>{% if unread_notifications %}<span class=\"nav-count\">{{ unread_notifications }}</span>{% endif %}</a>{% elif current_user.role == 'lecturer' %}<a class=\"topbar-action\" href=\"{{ url_for('updates.lecturer_notifications') }}\" title=\"Notifikasi\"><i class=\"bi bi-bell\"></i>{% if unread_notifications %}<span class=\"nav-count\">{{ unread_notifications }}</span>{% endif %}</a>{% endif %}"
    if old_bell in content:
        content = content.replace(old_bell, new_bell, 1)

    if "id=\"pushEnableButton\"" not in content:
        content = content.replace('      <div class="topbar-actions">', '''      <div class="topbar-actions">
        <button type="button" id="pushEnableButton" class="push-enable-btn" data-config-url="{{ url_for('updates.push_public_key') }}" data-subscribe-url="{{ url_for('updates.push_subscribe') }}" data-unsubscribe-url="{{ url_for('updates.push_unsubscribe') }}" data-worker-url="{{ url_for('service_worker') }}" aria-label="Aktifkan notifikasi perangkat"><i class="bi bi-bell" aria-hidden="true"></i><span>Aktifkan Notifikasi</span></button>''', 1)

    if ".push-enable-btn" not in content:
        content = content.replace("  </style>", '''    .push-enable-btn{border:1px solid #c8d8ed;background:#fff;color:#1e4f91;border-radius:10px;padding:9px 11px;display:inline-flex;align-items:center;gap:7px;font-size:.78rem;font-weight:700;white-space:nowrap}
    .push-enable-btn:hover{background:#edf4ff;border-color:#8eafe0}.push-enable-btn.is-enabled{background:#e7f7ef;border-color:#a8dfc1;color:#147746}.push-enable-btn:disabled{opacity:.65;cursor:wait}
    @media(max-width:575.98px){.push-enable-btn{padding:9px;min-width:40px;justify-content:center}.push-enable-btn span{display:none}}
  </style>''', 1)

    if "js/push-notifications.js" not in content:
        content = content.replace('<script src="{{ url_for(\'static\', filename=\'js/app.js\') }}"></script>', '<script src="{{ url_for(\'static\', filename=\'js/app.js\') }}"></script>\n<script src="{{ url_for(\'static\', filename=\'js/push-notifications.js\') }}"></script>', 1)

    changed = content != original
    if changed:
        backup(path)
        path.write_text(content, encoding="utf-8", newline="\n")
        print("Menu pengumuman/izin, inbox dosen, tombol push, dan PWA ditambahkan ke base.html.")
    else:
        print("Template base.html sudah memuat menu akademik update dan push.")
    return changed


def patch_lecturer_logic() -> bool:
    path = ROOT / "app/blueprints/lecturer.py"
    content = path.read_text(encoding="utf-8")
    original = content

    close_anchor = '''    approved = CourseEnrollment.query.filter_by(offering_id=session.offering_id, status="APPROVED").all()
    existing = {a.student_id for a in Attendance.query.filter_by(session_id=session.id).all()}
'''
    close_new = CLOSE_SESSION_SNIPPET
    if "approved_leave_ids = {item.student_id for item in LeaveRequest.query.filter_by(" not in content:
        if close_anchor not in content:
            raise RuntimeError("Titik finalisasi pada lecturer.py tidak ditemukan; file tidak diubah untuk bagian ini.")
        content = content.replace(close_anchor, close_new, 1)
    old_absent = '''                    status="ABSENT", checked_in_at=None, verification_method="SESSION_FINALIZATION"))'''
    new_status = '''                    status=("EXCUSED" if enrollment.student_id in approved_leave_ids else "ABSENT"),
                    checked_in_at=None,
                    verification_method=("LEAVE_APPROVED" if enrollment.student_id in approved_leave_ids else "SESSION_FINALIZATION")))'''
    if old_absent in content:
        content = content.replace(old_absent, new_status, 1)

    # Analytics: count approved leave separately from absence and keep attendance-rate formula unchanged.
    if 'distribution = {"PRESENT": 0, "LATE": 0, "ABSENT": 0}' in content:
        content = content.replace('distribution = {"PRESENT": 0, "LATE": 0, "ABSENT": 0}',
                                  'distribution = {"PRESENT": 0, "LATE": 0, "EXCUSED": 0, "ABSENT": 0}', 1)
    content = content.replace('            present = late = 0\n', '            present = late = excused = 0\n', 1)
    status_anchor = '''                elif status == "LATE":
                    late += 1
            absent = max(course_total - present - late, 0)
'''
    status_new = '''                elif status == "LATE":
                    late += 1
                elif status == "EXCUSED":
                    excused += 1
            absent = max(course_total - present - late - excused, 0)
'''
    if status_anchor in content:
        content = content.replace(status_anchor, status_new, 1)
    # Percentage denominator remains all conducted/finalized sessions; excused is shown separately, not counted as attended.
    if '                "late": late,\n                "absent": absent,' in content:
        content = content.replace('                "late": late,\n                "absent": absent,',
                                  '                "late": late,\n                "excused": excused,\n                "absent": absent,', 1)
    if '            distribution["LATE"] += late\n            distribution["ABSENT"] += absent' in content:
        content = content.replace('            distribution["LATE"] += late\n            distribution["ABSENT"] += absent',
                                  '            distribution["LATE"] += late\n            distribution["EXCUSED"] += excused\n            distribution["ABSENT"] += absent', 1)
    if '            "late": sum(row["late"] for row in course_rows),\n            "absent": sum(row["absent"] for row in course_rows),' in content:
        content = content.replace('            "late": sum(row["late"] for row in course_rows),\n            "absent": sum(row["absent"] for row in course_rows),',
                                  '            "late": sum(row["late"] for row in course_rows),\n            "excused": sum(row["excused"] for row in course_rows),\n            "absent": sum(row["absent"] for row in course_rows),', 1)
    content = content.replace('distribution_values = [distribution["PRESENT"], distribution["LATE"], distribution["ABSENT"]]',
                              'distribution_values = [distribution["PRESENT"], distribution["LATE"], distribution["EXCUSED"], distribution["ABSENT"]]', 1)
    content = content.replace('"distributionLabels": ["Hadir", "Terlambat", "Tidak Hadir"]',
                              '"distributionLabels": ["Hadir", "Terlambat", "Izin", "Tidak Hadir"]', 1)
    content = re.sub(r'\{"PRESENT"\s*:\s*"Hadir",\s*"LATE"\s*:\s*"Terlambat",\s*"ABSENT"\s*:\s*"Tidak Hadir"\}',
                     '{"PRESENT":"Hadir", "LATE":"Terlambat", "EXCUSED":"Izin", "ABSENT":"Tidak Hadir"}', content)
    # Summary Excel section, when present in this revision.
    content = content.replace('("Tidak Hadir", distribution["ABSENT"])',
                              '("Izin", distribution["EXCUSED"]), ("Tidak Hadir", distribution["ABSENT"])')

    changed = content != original
    if changed:
        backup(path)
        path.write_text(content, encoding="utf-8", newline="\n")
        print("Finalisasi sesi dan statistik dosen mendukung status Izin.")
    else:
        print("Logika statistik/finalisasi dosen tidak berubah; kemungkinan sudah dipatch.")
    return changed


def patch_utils_finalizer() -> bool:
    path = ROOT / "app/utils.py"
    if not path.exists():
        print("PERINGATAN: app/utils.py tidak ditemukan; finalizer otomatis perlu ditinjau manual.")
        return False
    content = path.read_text(encoding="utf-8")
    original = content
    content = content.replace(
        'from .models import AttendanceSession, CourseEnrollment, Attendance, ActivityLog',
        'from .models import AttendanceSession, CourseEnrollment, Attendance, ActivityLog, LeaveRequest',
        1,
    )
    anchor = '''            existing_ids = {row.student_id for row in Attendance.query.filter_by(session_id=session.id).all()}
            missing = 0
            for enrollment in approved:
                if enrollment.student_id not in existing_ids:
                    db.session.add(Attendance(
                        session_id=session.id,
                        student_id=enrollment.student_id,
                        status="ABSENT",
                        checked_in_at=None,
                        verification_method="SESSION_FINALIZATION",
                    ))
                    missing += 1
'''
    replacement = '''            existing_ids = {row.student_id for row in Attendance.query.filter_by(session_id=session.id).all()}
            approved_leave_ids = {item.student_id for item in LeaveRequest.query.filter_by(
                offering_id=session.offering_id, meeting_date=session.opened_at.date(), status="APPROVED"
            ).all()}
            missing = 0
            for enrollment in approved:
                if enrollment.student_id not in existing_ids:
                    excused = enrollment.student_id in approved_leave_ids
                    db.session.add(Attendance(
                        session_id=session.id,
                        student_id=enrollment.student_id,
                        status="EXCUSED" if excused else "ABSENT",
                        checked_in_at=None,
                        verification_method="LEAVE_APPROVED" if excused else "SESSION_FINALIZATION",
                    ))
                    missing += 1
'''
    if anchor in content:
        content = content.replace(anchor, replacement, 1)
    elif "approved_leave_ids = {item.student_id for item in LeaveRequest.query.filter_by(" not in content:
        raise RuntimeError("Titik finalisasi otomatis di app/utils.py tidak ditemukan; belum bisa memasukkan izin otomatis.")

    changed = content != original
    if changed:
        backup(path)
        path.write_text(content, encoding="utf-8", newline="\n")
        print("Finalizer otomatis mendukung izin yang disetujui sebelum sesi ditutup.")
    else:
        print("Finalizer otomatis sudah mendukung izin.")
    return changed


def patch_student_counts() -> bool:
    path = ROOT / "app/blueprints/student.py"
    content = path.read_text(encoding="utf-8")
    original = content
    content = content.replace(
        '    late_count = sum(1 for a in attendance_records if a.status == "LATE")\n    finalized_total = len(finalized_sessions)\n',
        '    late_count = sum(1 for a in attendance_records if a.status == "LATE")\n    excused_count = sum(1 for a in attendance_records if a.status == "EXCUSED")\n    finalized_total = len(finalized_sessions)\n', 1)
    content = content.replace('    absent_count = max(finalized_total - present_count - late_count, 0)\n',
                              '    absent_count = max(finalized_total - present_count - late_count - excused_count, 0)\n', 1)
    content = content.replace('        present_count=present_count, late_count=late_count, absent_count=absent_count,\n',
                              '        present_count=present_count, late_count=late_count, excused_count=excused_count, absent_count=absent_count,\n', 1)
    # Student summary entries per course.
    content = content.replace('        late = sum(1 for a in records if a.status == "LATE")\n        total = len(sessions)\n        absent = max(total - present - late, 0)\n',
                              '        late = sum(1 for a in records if a.status == "LATE")\n        excused = sum(1 for a in records if a.status == "EXCUSED")\n        total = len(sessions)\n        absent = max(total - present - late - excused, 0)\n', 1)
    content = content.replace('"present": present, "late": late, "absent": absent, "percent": percent',
                              '"present": present, "late": late, "excused": excused, "absent": absent, "percent": percent', 1)
    if content != original:
        backup(path)
        path.write_text(content, encoding="utf-8", newline="\n")
        print("Ringkasan kehadiran mahasiswa memisahkan Izin dari Tidak Hadir.")
        return True
    print("Ringkasan kehadiran mahasiswa sudah mendukung status Izin atau format source berbeda.")
    return False


def patch_status_templates() -> bool:
    """Make every visible attendance status label recognize approved leave (EXCUSED)."""
    templates_dir = ROOT / "app" / "templates"
    if not templates_dir.exists():
        print("PERINGATAN: direktori template tidak ditemukan; label status perlu diperiksa manual.")
        return False
    mapping_old = "{'PRESENT':'Hadir','LATE':'Terlambat','ABSENT':'Tidak Hadir'}"
    mapping_new = "{'PRESENT':'Hadir','LATE':'Terlambat','EXCUSED':'Izin','ABSENT':'Tidak Hadir'}"
    changed_files = []
    for path in templates_dir.rglob("*.html"):
        content = path.read_text(encoding="utf-8")
        updated = content.replace(mapping_old, mapping_new)
        # Whitespace-tolerant equivalent seen in some template versions.
        if updated == content:
            updated = re.sub(
                r"\{\s*'PRESENT'\s*:\s*'Hadir'\s*,\s*'LATE'\s*:\s*'Terlambat'\s*,\s*'ABSENT'\s*:\s*'Tidak Hadir'\s*\}",
                mapping_new, content,
            )
        # Render approved leave differently from a failed/absent record.
        updated = updated.replace(
            "('warning' if att.status=='LATE' else 'danger')",
            "('warning' if att.status=='LATE' else ('info' if att.status=='EXCUSED' else 'danger'))",
        )
        updated = updated.replace(
            "('warning' if att.status == 'LATE' else 'danger')",
            "('warning' if att.status == 'LATE' else ('info' if att.status == 'EXCUSED' else 'danger'))",
        )
        updated = updated.replace(
            "{{ 'Presensi dibuka' if active else ('Ditutup' if s.status=='CLOSED' or s.closes_at<=now else 'Belum aktif') }}",
            "{{ 'Presensi dibuka' if active else ('Ditiadakan' if s.status=='CANCELLED' else ('Ditutup' if s.status=='CLOSED' or s.closes_at<=now else 'Belum aktif')) }}",
        )
        updated = updated.replace(
            "Permohonan dapat dibuat untuk hari ini atau maksimal 30 hari ke belakang.",
            "Permohonan dapat dibuat untuk tanggal hingga 30 hari sebelum atau sesudah hari ini.",
        )
        if updated != content:
            backup(path)
            path.write_text(updated, encoding="utf-8", newline="\n")
            changed_files.append(path.relative_to(ROOT).as_posix())
    if changed_files:
        print("Label status Izin ditambahkan pada: " + ", ".join(changed_files))
        return True
    print("Label status template sudah mendukung Izin atau tidak memakai mapping tersebut.")
    return False


def main() -> int:
    try:
        patch_models()
        patch_app_factory()
        patch_base_template()
        patch_lecturer_logic()
        patch_utils_finalizer()
        patch_student_counts()
        patch_status_templates()
    except Exception as exc:
        print(f"PATCH GAGAL: {type(exc).__name__}: {exc}")
        print("File yang sudah diubah sebelumnya memiliki backup pada folder backups/academic_updates_... .")
        return 1
    print(f"\nPatch source selesai. Backup file lama ada di: {BACKUP_DIR.relative_to(ROOT)}")
    print("Lanjutkan dengan: python scripts/migrate_academic_updates.py")
    print("Untuk push di luar aplikasi, ikuti VAPID_SETUP.txt dan pasang requirements-push.txt.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
