"""Announcements, excused-absence workflow, inbox, and browser push subscriptions."""
from __future__ import annotations

from datetime import date, datetime
import hashlib
import os
from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import (
    Attendance, AttendanceSession, ClassAnnouncement, ClassOffering,
    CourseEnrollment, LeaveRequest, Notification, PushSubscription, User,
)
from ..push_service import send_web_push
from ..utils import get_active_semester, log_action, role_required

updates_bp = Blueprint("updates", __name__)

LEAVE_TYPES = {
    "IZIN": "Izin",
    "SAKIT": "Sakit",
    "KELUARGA": "Keperluan keluarga",
    "LAINNYA": "Lainnya",
}
ANNOUNCEMENT_TYPES = {
    "CANCELLED": "Kelas ditiadakan",
    "RESCHEDULED": "Perubahan jadwal",
    "ONLINE": "Perkuliahan dialihkan ke online",
    "GENERAL": "Informasi kelas",
}


def _notify(user_id: int, title: str, message: str) -> None:
    db.session.add(Notification(user_id=user_id, title=title[:140], message=message[:500]))


def _push(user_ids, title: str, message: str, url: str) -> None:
    # Called after the transaction commits, so a browser never receives a push for a rolled-back record.
    for user_id in set(user_ids):
        try:
            send_web_push(user_id, title, message, url)
        except Exception:
            current_app.logger.exception("Pengiriman Web Push gagal untuk user_id=%s.", user_id)


def _owned_offering(offering_id: int) -> ClassOffering:
    offering = db.session.get(ClassOffering, offering_id)
    if offering is None:
        abort(404)
    if current_user.role == "lecturer" and offering.lecturer_id != current_user.id:
        abort(403)
    if current_user.role == "student":
        enrollment = CourseEnrollment.query.filter_by(
            student_id=current_user.id, offering_id=offering.id, status="APPROVED"
        ).first()
        if enrollment is None:
            abort(403)
    return offering


def _scheduled_on(offering: ClassOffering, meeting_date: date) -> bool:
    return any(slot.weekday == meeting_date.weekday() for slot in offering.schedules)


def _sessions_on(offering_id: int, meeting_date: date):
    return [session for session in AttendanceSession.query.filter_by(offering_id=offering_id).all()
            if session.opened_at and session.opened_at.date() == meeting_date and session.status != "CANCELLED"]


def _student_offerings():
    active = get_active_semester()
    query = (ClassOffering.query.join(CourseEnrollment, CourseEnrollment.offering_id == ClassOffering.id)
             .filter(CourseEnrollment.student_id == current_user.id, CourseEnrollment.status == "APPROVED"))
    if active:
        query = query.filter(ClassOffering.semester_id == active.id)
    return query.order_by(ClassOffering.course_id, ClassOffering.class_code).all()


@updates_bp.route("/lecturer/announcements", methods=["GET", "POST"])
@login_required
@role_required("lecturer")
def lecturer_announcements():
    offering_query = ClassOffering.query.filter_by(lecturer_id=current_user.id)
    active_semester = get_active_semester()
    if active_semester:
        offering_query = offering_query.filter_by(semester_id=active_semester.id)
    offerings = offering_query.order_by(ClassOffering.id.desc()).all()

    if request.method == "POST":
        offering_id = request.form.get("offering_id", type=int)
        kind = (request.form.get("kind") or "GENERAL").upper()
        title = (request.form.get("title") or "").strip()
        message = (request.form.get("message") or "").strip()
        raw_date = (request.form.get("meeting_date") or "").strip()
        offering = next((item for item in offerings if item.id == offering_id), None)
        meeting_date = None
        try:
            if raw_date:
                meeting_date = date.fromisoformat(raw_date)
            if offering is None:
                raise ValueError("Pilih kelas yang benar-benar Anda ampu.")
            if kind not in ANNOUNCEMENT_TYPES:
                raise ValueError("Jenis pengumuman tidak dikenal.")
            if not title or len(title) > 180 or len(message) < 5 or len(message) > 4000:
                raise ValueError("Judul wajib diisi (maksimal 180 karakter) dan keterangan harus 5–4.000 karakter.")
            if kind != "GENERAL" and meeting_date is None:
                raise ValueError("Tanggal pertemuan wajib untuk pengumuman pembatalan atau perubahan jadwal.")
            if kind in ("CANCELLED", "RESCHEDULED", "ONLINE") and meeting_date and not _scheduled_on(offering, meeting_date):
                raise ValueError("Tanggal tersebut tidak cocok dengan jadwal mingguan kelas yang dipilih.")
            sessions = _sessions_on(offering.id, meeting_date) if meeting_date else []
            if kind == "CANCELLED":
                existing_records = [
                    attendance
                    for session in sessions
                    for attendance in Attendance.query.filter_by(session_id=session.id).all()
                ]
                # Preserve the entire attendance audit trail. A session is cancellable
                # only before it is finalized and before any student record exists.
                has_finalized_session = any(session.status == "CLOSED" for session in sessions)
                if existing_records or has_finalized_session:
                    raise ValueError("Sesi presensi sudah dimulai atau memiliki catatan. Pembatalan ditolak agar riwayat presensi tidak terhapus; buat pengumuman umum dan hubungi admin bila perlu koreksi.")

            announcement = ClassAnnouncement(
                offering_id=offering.id,
                meeting_date=meeting_date,
                kind=kind,
                title=title,
                message=message,
                created_by_id=current_user.id,
                created_at=datetime.now(),
            )
            db.session.add(announcement)

            if kind == "CANCELLED":
                # Cancelled sessions are excluded from finalized attendance statistics.
                for session in sessions:
                    session.status = "CANCELLED"
                    session.closed_at = session.closed_at or datetime.now()

            enrolled = CourseEnrollment.query.filter_by(offering_id=offering.id, status="APPROVED").all()
            notice_title = f"{ANNOUNCEMENT_TYPES[kind]}: {offering.course.name}"
            date_note = f" ({meeting_date.strftime('%d/%m/%Y')})" if meeting_date else ""
            notice_message = f"{title}{date_note}. {message}"
            for enrollment in enrolled:
                _notify(enrollment.student_id, notice_title, notice_message)
            log_action("CLASS_ANNOUNCEMENT", f"Dosen mengumumkan {kind} untuk {offering.course.code} {offering.class_code}; tanggal={meeting_date}")
            db.session.commit()
            _push([row.student_id for row in enrolled], notice_title, f"{title}{date_note}. Buka Smart Attendance untuk membaca keterangannya.", "/student/notifications")
            flash("Pengumuman berhasil dikirim kepada mahasiswa yang terdaftar pada kelas ini.", "success")
            return redirect(url_for("updates.lecturer_announcements"))
        except (ValueError, IntegrityError) as exc:
            db.session.rollback()
            flash(str(exc) if isinstance(exc, ValueError) else "Pengumuman tidak dapat disimpan. Periksa data dan coba lagi.", "danger")

    offering_ids = [offering.id for offering in offerings]
    announcements = (ClassAnnouncement.query.filter(ClassAnnouncement.offering_id.in_(offering_ids))
                     .order_by(ClassAnnouncement.created_at.desc()).limit(100).all() if offering_ids else [])
    return render_template("updates/lecturer_announcements.html", page_title="Pengumuman Perkuliahan",
                           offerings=offerings, announcements=announcements,
                           announcement_types=ANNOUNCEMENT_TYPES)


@updates_bp.route("/student/announcements")
@login_required
@role_required("student")
def student_announcements():
    offerings = _student_offerings()
    offering_ids = [offering.id for offering in offerings]
    announcements = (ClassAnnouncement.query.filter(ClassAnnouncement.offering_id.in_(offering_ids))
                     .order_by(ClassAnnouncement.created_at.desc()).limit(100).all() if offering_ids else [])
    return render_template("updates/student_announcements.html", page_title="Pengumuman Perkuliahan",
                           announcements=announcements, announcement_types=ANNOUNCEMENT_TYPES)


@updates_bp.route("/student/leave-requests", methods=["GET", "POST"])
@login_required
@role_required("student")
def student_leave_requests():
    offerings = _student_offerings()
    if request.method == "POST":
        offering_id = request.form.get("offering_id", type=int)
        raw_date = (request.form.get("meeting_date") or "").strip()
        leave_type = (request.form.get("leave_type") or "").upper()
        custom_type = (request.form.get("custom_type") or "").strip()[:100]
        reason = (request.form.get("reason") or "").strip()
        try:
            offering = next((item for item in offerings if item.id == offering_id), None)
            if offering is None:
                raise ValueError("Pilih mata kuliah yang sudah disetujui pada KRS Anda.")
            if not raw_date:
                raise ValueError("Tanggal pertemuan wajib dipilih.")
            meeting_date = date.fromisoformat(raw_date)
            if abs((date.today() - meeting_date).days) > 30:
                raise ValueError("Pengajuan hanya dapat dibuat untuk pertemuan dalam rentang 30 hari sebelum atau sesudah tanggal sekarang.")
            if leave_type not in LEAVE_TYPES:
                raise ValueError("Pilih jenis izin yang valid.")
            if leave_type == "LAINNYA" and not custom_type:
                raise ValueError("Isi jenis alasan pada kolom Lainnya.")
            if len(reason) < 5 or len(reason) > 2000:
                raise ValueError("Keterangan wajib diisi antara 5 dan 2.000 karakter.")
            if not _scheduled_on(offering, meeting_date):
                raise ValueError("Tanggal yang dipilih bukan hari perkuliahan untuk mata kuliah ini.")
            cancelled = ClassAnnouncement.query.filter_by(
                offering_id=offering.id, meeting_date=meeting_date, kind="CANCELLED"
            ).first()
            if cancelled:
                raise ValueError("Pertemuan tersebut ditiadakan oleh dosen, jadi pengajuan izin tidak diperlukan.")

            sessions = _sessions_on(offering.id, meeting_date)
            for session in sessions:
                record = Attendance.query.filter_by(session_id=session.id, student_id=current_user.id).first()
                if record and record.status in ("PRESENT", "LATE"):
                    raise ValueError("Presensi Anda sudah tercatat untuk pertemuan ini. Pengajuan izin tidak diperlukan.")

            existing = LeaveRequest.query.filter_by(
                student_id=current_user.id, offering_id=offering.id, meeting_date=meeting_date
            ).first()
            if existing and existing.status != "REJECTED":
                raise ValueError("Pengajuan izin untuk mata kuliah dan tanggal tersebut sudah ada.")
            if existing:
                leave_request = existing
                leave_request.leave_type = leave_type
                leave_request.custom_type = custom_type or None
                leave_request.reason = reason
                leave_request.status = "PENDING"
                leave_request.created_at = datetime.now()
                leave_request.reviewed_at = None
                leave_request.reviewed_by_id = None
                leave_request.review_note = None
            else:
                leave_request = LeaveRequest(
                    student_id=current_user.id, offering_id=offering.id, meeting_date=meeting_date,
                    leave_type=leave_type, custom_type=custom_type or None, reason=reason,
                    status="PENDING", created_at=datetime.now(),
                )
                db.session.add(leave_request)

            title = "Pengajuan izin mahasiswa baru"
            note = f"{current_user.full_name} mengajukan {LEAVE_TYPES[leave_type].lower()} untuk {offering.course.name}, {meeting_date.strftime('%d/%m/%Y')}. Buka menu Pengajuan Izin Mahasiswa untuk meninjau."
            _notify(offering.lecturer_id, title, note)
            log_action("LEAVE_REQUEST_SUBMITTED", f"Mahasiswa {current_user.npm} mengajukan {leave_type} untuk {offering.course.code} tanggal {meeting_date}")
            db.session.commit()
            _push([offering.lecturer_id], title, note, "/lecturer/leave-requests")
            flash("Pengajuan izin berhasil dikirim. Status masih Menunggu Persetujuan sampai dosen memutuskan.", "success")
            return redirect(url_for("updates.student_leave_requests"))
        except (ValueError, IntegrityError) as exc:
            db.session.rollback()
            flash(str(exc) if isinstance(exc, ValueError) else "Pengajuan tidak dapat disimpan. Coba lagi.", "danger")

    requests_list = LeaveRequest.query.filter_by(student_id=current_user.id).order_by(LeaveRequest.created_at.desc()).limit(100).all()
    return render_template("updates/student_leave_requests.html", page_title="Ajukan Izin",
                           offerings=offerings, leave_requests=requests_list, leave_types=LEAVE_TYPES)


@updates_bp.route("/lecturer/leave-requests")
@login_required
@role_required("lecturer")
def lecturer_leave_requests():
    status_filter = (request.args.get("status") or "PENDING").upper()
    if status_filter not in ("PENDING", "APPROVED", "REJECTED", "ALL"):
        status_filter = "PENDING"
    query = (LeaveRequest.query.join(ClassOffering, ClassOffering.id == LeaveRequest.offering_id)
             .filter(ClassOffering.lecturer_id == current_user.id))
    if status_filter != "ALL":
        query = query.filter(LeaveRequest.status == status_filter)
    rows = query.order_by(LeaveRequest.created_at.desc()).limit(300).all()
    pending_count = LeaveRequest.query.join(ClassOffering, ClassOffering.id == LeaveRequest.offering_id).filter(
        ClassOffering.lecturer_id == current_user.id, LeaveRequest.status == "PENDING").count()
    return render_template("updates/lecturer_leave_requests.html", page_title="Pengajuan Izin Mahasiswa",
                           leave_requests=rows, status_filter=status_filter, pending_count=pending_count,
                           leave_types=LEAVE_TYPES)


@updates_bp.post("/lecturer/leave-requests/<int:request_id>/review")
@login_required
@role_required("lecturer")
def review_leave_request(request_id: int):
    leave_request = db.get_or_404(LeaveRequest, request_id)
    if leave_request.offering.lecturer_id != current_user.id:
        abort(403)
    if leave_request.status != "PENDING":
        flash("Pengajuan izin ini sudah diproses.", "warning")
        return redirect(url_for("updates.lecturer_leave_requests"))

    decision = (request.form.get("decision") or "").upper()
    review_note = (request.form.get("review_note") or "").strip()[:255] or None
    if decision not in ("APPROVED", "REJECTED"):
        flash("Keputusan tidak valid.", "danger")
        return redirect(url_for("updates.lecturer_leave_requests"))

    sessions = _sessions_on(leave_request.offering_id, leave_request.meeting_date)
    for session in sessions:
        existing = Attendance.query.filter_by(session_id=session.id, student_id=leave_request.student_id).first()
        if decision == "APPROVED" and existing and existing.status in ("PRESENT", "LATE"):
            flash("Izin tidak dapat disetujui karena presensi mahasiswa sudah tercatat.", "warning")
            return redirect(url_for("updates.lecturer_leave_requests"))

    now = datetime.now()
    leave_request.status = decision
    leave_request.reviewed_by_id = current_user.id
    leave_request.reviewed_at = now
    leave_request.review_note = review_note

    attendance_status = "EXCUSED" if decision == "APPROVED" else "ABSENT"
    verification = "LEAVE_APPROVED" if decision == "APPROVED" else "LEAVE_REJECTED"
    for session in sessions:
        existing = Attendance.query.filter_by(session_id=session.id, student_id=leave_request.student_id).first()
        if existing and existing.status in ("PRESENT", "LATE"):
            continue
        if existing:
            existing.status = attendance_status
            existing.checked_in_at = None
            existing.verification_method = verification
            existing.correction_reason = (review_note or f"Pengajuan {LEAVE_TYPES.get(leave_request.leave_type, leave_request.leave_type)} {decision.lower()}")[:255]
            existing.corrected_by_id = current_user.id
        else:
            db.session.add(Attendance(
                session_id=session.id, student_id=leave_request.student_id,
                status=attendance_status, checked_in_at=None,
                verification_method=verification, correction_reason=review_note,
                corrected_by_id=current_user.id,
            ))

    student = db.session.get(User, leave_request.student_id)
    offering = leave_request.offering
    status_label = "Izin" if decision == "APPROVED" else "Tidak Hadir"
    title = f"Pengajuan izin {('disetujui' if decision == 'APPROVED' else 'ditolak')}"
    message = f"Pengajuan {LEAVE_TYPES.get(leave_request.leave_type, leave_request.leave_type).lower()} untuk {offering.course.name} tanggal {leave_request.meeting_date.strftime('%d/%m/%Y')} diputuskan: {status_label}."
    if review_note:
        message += f" Catatan dosen: {review_note}"
    _notify(leave_request.student_id, title, message)
    log_action("LEAVE_REQUEST_REVIEWED", f"Dosen memutuskan {decision} untuk izin mahasiswa {leave_request.student_id}, kelas {offering.course.code}, tanggal {leave_request.meeting_date}")
    db.session.commit()
    _push([leave_request.student_id], title, f"{message[:250]} Buka Smart Attendance untuk detail.", "/student/notifications")
    flash(f"Pengajuan diproses. Status akhir kehadiran: {status_label}.", "success")
    return redirect(url_for("updates.lecturer_leave_requests", status="PENDING"))


@updates_bp.route("/lecturer/notifications")
@login_required
@role_required("lecturer")
def lecturer_notifications():
    items = Notification.query.filter_by(user_id=current_user.id).order_by(Notification.created_at.desc()).limit(100).all()
    for item in items:
        item.is_read = True
    db.session.commit()
    return render_template("updates/notification_center.html", page_title="Notifikasi", notifications=items)


@updates_bp.get("/api/push/public-key")
@login_required
def push_public_key():
    public_key = (os.getenv("VAPID_PUBLIC_KEY") or "").strip()
    return jsonify(enabled=bool(public_key), publicKey=public_key)


@updates_bp.post("/api/push/subscribe")
@login_required
def push_subscribe():
    payload = request.get_json(silent=True) or {}
    endpoint = (payload.get("endpoint") or "").strip()
    keys = payload.get("keys") or {}
    p256dh = (keys.get("p256dh") or "").strip()
    auth = (keys.get("auth") or "").strip()
    if not endpoint.startswith("https://") or not p256dh or not auth:
        return jsonify(ok=False, message="Data subscription push tidak valid."), 400
    endpoint_hash = hashlib.sha256(endpoint.encode("utf-8")).hexdigest()
    subscription = PushSubscription.query.filter_by(endpoint_hash=endpoint_hash).first()
    if subscription is None:
        subscription = PushSubscription(endpoint=endpoint, endpoint_hash=endpoint_hash,
                                        p256dh=p256dh, auth=auth, user_id=current_user.id,
                                        created_at=datetime.now())
        db.session.add(subscription)
    else:
        subscription.user_id = current_user.id
        subscription.endpoint = endpoint
        subscription.p256dh = p256dh
        subscription.auth = auth
    db.session.commit()
    return jsonify(ok=True, message="Perangkat berhasil didaftarkan untuk notifikasi.")


@updates_bp.post("/api/push/unsubscribe")
@login_required
def push_unsubscribe():
    payload = request.get_json(silent=True) or {}
    endpoint = (payload.get("endpoint") or "").strip()
    if not endpoint:
        return jsonify(ok=False, message="Endpoint subscription tidak ditemukan."), 400
    endpoint_hash = hashlib.sha256(endpoint.encode("utf-8")).hexdigest()
    subscription = PushSubscription.query.filter_by(endpoint_hash=endpoint_hash, user_id=current_user.id).first()
    if subscription:
        db.session.delete(subscription)
        db.session.commit()
    return jsonify(ok=True, message="Notifikasi push dinonaktifkan untuk perangkat ini.")
