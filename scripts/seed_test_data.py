#!/usr/bin/env python3
"""Create repeatable sample data for Smart Attendance UTI development/testing.

Run from the project root after initializing and migrating the database:
    python scripts/migrate_class_schedule_modes.py
    python scripts/seed_test_data.py

The script is idempotent for its DEMO-* course/class records. New demo accounts
use password DemoUTI2026!; passwords of users that already exist are preserved.
No fake biometric profile or fake attendance is created.
"""
from __future__ import annotations

from pathlib import Path
import sys

# Ensure the project root (parent of scripts/) is importable when this file
# is executed as: python scripts\<script>.py on Windows.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


from datetime import date, datetime, time

from app import create_app
from app.extensions import db
from app.models import (
    ClassOffering,
    ClassSchedule,
    Course,
    CourseEnrollment,
    Semester,
    StudyProgram,
    User,
)

DEMO_PASSWORD = "DemoUTI2026!"
PROGRAM_NAME = "Informatika"
PROGRAM_CODE = "IF"
FACULTY_NAME = "Fakultas Teknik dan Ilmu Komputer"
SEMESTER_NAME = "Ganjil 2026/2027"

STUDENTS = [
    {"npm": "23312237", "name": "Firgi Ahmad Suryaman", "cohort": "2023",
     "email": "firgi.23312237@demo.teknokrat.ac.id"},
    {"npm": "23312238", "name": "Andi Pratama", "cohort": "2023",
     "email": "andi.23312238@demo.teknokrat.ac.id"},
    {"npm": "23312239", "name": "Nadia Putri", "cohort": "2023",
     "email": "nadia.23312239@demo.teknokrat.ac.id"},
    {"npm": "23312240", "name": "Rizky Ramadhan", "cohort": "2023",
     "email": "rizky.23312240@demo.teknokrat.ac.id"},
]

COURSES = [
    {"code": "DEMO-IF-001", "name": "Pemrograman Web — Data Uji", "credits": 3, "semester": 3},
    {"code": "DEMO-IF-002", "name": "Basis Data — Data Uji", "credits": 3, "semester": 3},
    {"code": "DEMO-IF-003", "name": "Algoritma dan Struktur Data — Data Uji", "credits": 3, "semester": 2},
    {"code": "DEMO-IF-004", "name": "Jaringan Komputer — Data Uji", "credits": 3, "semester": 4},
]

# Each slot is: weekday (Monday=0), start, end, mode, room, online URL.
# DEMO-IF-001 intentionally mixes offline and online in one weekly schedule.
OFFERINGS = [
    {"course_code": "DEMO-IF-001", "class_code": "DEMO-IF-A", "slots": [
        (0, time(8, 0), time(9, 40), "OFFLINE", "LAB-DEMO-01", None),
        (3, time(13, 0), time(14, 40), "ONLINE", "Online", "https://example.com/demo-online-web"),
    ]},
    {"course_code": "DEMO-IF-002", "class_code": "DEMO-IF-A", "slots": [
        (1, time(10, 0), time(11, 40), "OFFLINE", "LAB-DEMO-02", None),
        (4, time(10, 0), time(11, 40), "OFFLINE", "LAB-DEMO-02", None),
    ]},
    {"course_code": "DEMO-IF-003", "class_code": "DEMO-IF-A", "slots": [
        (2, time(13, 0), time(14, 40), "ONLINE", "Online", "https://example.com/demo-online-algoritma"),
    ]},
    {"course_code": "DEMO-IF-004", "class_code": "DEMO-IF-A", "slots": [
        (4, time(13, 0), time(14, 40), "OFFLINE", "LAB-DEMO-03", None),
    ]},
]

ENROLLMENTS = {
    "23312237": ["DEMO-IF-001", "DEMO-IF-002", "DEMO-IF-003"],
    "23312238": ["DEMO-IF-001", "DEMO-IF-003"],
    "23312239": ["DEMO-IF-002", "DEMO-IF-004"],
    "23312240": ["DEMO-IF-001", "DEMO-IF-002", "DEMO-IF-004"],
}


def unique_email(candidate: str) -> str:
    """Return an unused demo email without overwriting another person's account."""
    if not User.query.filter_by(email=candidate).first():
        return candidate
    local, domain = candidate.split("@", 1)
    suffix = 2
    while User.query.filter_by(email=f"{local}.{suffix}@{domain}").first():
        suffix += 1
    return f"{local}.{suffix}@{domain}"


def get_program() -> StudyProgram:
    program = StudyProgram.query.filter_by(name=PROGRAM_NAME).first()
    if program is None:
        program = StudyProgram.query.filter_by(code=PROGRAM_CODE).first()
    if program is None:
        program = StudyProgram(name=PROGRAM_NAME, code=PROGRAM_CODE, faculty=FACULTY_NAME, is_active=True)
        db.session.add(program)
        db.session.flush()
    else:
        # Normalize the name only for the program code reserved for Informatika.
        if program.code == PROGRAM_CODE:
            program.name = PROGRAM_NAME
        if not program.faculty or program.faculty.strip().casefold() == "universitas teknokrat indonesia":
            program.faculty = FACULTY_NAME
        program.is_active = True
    return program


def get_active_semester() -> Semester:
    semester = Semester.query.filter_by(is_active=True).order_by(Semester.id.desc()).first()
    if semester:
        return semester
    semester = Semester.query.filter_by(name=SEMESTER_NAME).first()
    if semester is None:
        semester = Semester(
            name=SEMESTER_NAME,
            academic_year="2026/2027",
            term="Ganjil",
            start_date=date(2026, 8, 1),
            end_date=date(2027, 1, 31),
            is_active=True,
            enrollment_open=True,
        )
        db.session.add(semester)
        db.session.flush()
    else:
        semester.is_active = True
        semester.enrollment_open = True
    return semester


def ensure_student(row: dict, program: StudyProgram) -> tuple[User, bool]:
    user = User.query.filter_by(npm=row["npm"]).first()
    if user is not None:
        if user.role != "student":
            raise RuntimeError(f"NPM {row['npm']} sudah dipakai akun dengan role '{user.role}'.")
        user.full_name = row["name"]
        user.program_id = program.id
        user.cohort = row["cohort"]
        user.active = True
        return user, False

    email = unique_email(row["email"])
    user = User.query.filter_by(email=email).first()
    if user is not None and user.role != "student":
        email = unique_email(row["email"])
        user = None
    if user is None:
        user = User(
            full_name=row["name"], email=email, role="student", npm=row["npm"],
            program_id=program.id, cohort=row["cohort"], active=True,
        )
        user.set_password(DEMO_PASSWORD)
        db.session.add(user)
        db.session.flush()
        return user, True
    # Same-email student account with an unusual pre-existing identity: do not reset its password.
    user.full_name = row["name"]
    user.npm = row["npm"]
    user.program_id = program.id
    user.cohort = row["cohort"]
    user.active = True
    return user, False


def ensure_lecturer(program: StudyProgram) -> tuple[User, bool]:
    email = "dosen.demo@demo.teknokrat.ac.id"
    employee_id = "DEMO-DOSEN-01"
    user = User.query.filter_by(employee_id=employee_id).first()
    if user is None:
        maybe_email = User.query.filter_by(email=email).first()
        if maybe_email is not None and maybe_email.role == "lecturer":
            user = maybe_email
    if user is not None:
        if user.role != "lecturer":
            raise RuntimeError(f"ID pegawai {employee_id} sudah dipakai role '{user.role}'.")
        user.full_name = "Dosen Demo Presensi"
        user.program_id = program.id
        user.active = True
        return user, False

    email = unique_email(email)
    user = User(
        full_name="Dosen Demo Presensi", email=email, role="lecturer",
        employee_id=employee_id, program_id=program.id, active=True,
    )
    user.set_password(DEMO_PASSWORD)
    db.session.add(user)
    db.session.flush()
    return user, True


def ensure_course(row: dict, program: StudyProgram) -> Course:
    course = Course.query.filter_by(code=row["code"]).first()
    if course is None:
        course = Course(
            code=row["code"], name=row["name"], credits=row["credits"],
            recommended_semester=row["semester"], course_type="W", program_id=program.id,
            description="Mata kuliah contoh untuk pengujian Smart Attendance; bukan data kurikulum resmi.",
            is_active=True,
        )
        db.session.add(course)
        db.session.flush()
    else:
        course.name = row["name"]
        course.credits = row["credits"]
        course.recommended_semester = row["semester"]
        course.course_type = "W"
        course.program_id = program.id
        course.is_active = True
    return course


def ensure_offering(row: dict, course: Course, semester: Semester, lecturer: User) -> ClassOffering:
    offering = ClassOffering.query.filter_by(
        course_id=course.id, semester_id=semester.id, class_code=row["class_code"]
    ).first()
    modes = {slot[3] for slot in row["slots"]}
    offering_mode = "ONLINE" if modes == {"ONLINE"} else "OFFLINE"
    first_online_url = next((slot[5] for slot in row["slots"] if slot[3] == "ONLINE" and slot[5]), None)

    if offering is None:
        offering = ClassOffering(
            course_id=course.id, semester_id=semester.id, lecturer_id=lecturer.id,
            class_code=row["class_code"], capacity=40, status="OPEN",
            delivery_mode=offering_mode, online_url=first_online_url,
        )
        db.session.add(offering)
        db.session.flush()
    else:
        offering.lecturer_id = lecturer.id
        offering.capacity = 40
        offering.status = "OPEN"
        offering.delivery_mode = offering_mode
        offering.online_url = first_online_url
        # These are clearly labeled demo offerings; reset only their demo timetable so
        # rerunning this script restores the mixed-mode example without touching records.
        offering.schedules.clear()
        db.session.flush()

    if not offering.schedules:
        for weekday, start_time, end_time, mode, room, online_url in row["slots"]:
            offering.schedules.append(ClassSchedule(
                weekday=weekday,
                start_time=start_time,
                end_time=end_time,
                delivery_mode=mode,
                room=room,
                online_url=online_url,
            ))
    return offering


def ensure_enrollment(student: User, offering: ClassOffering) -> None:
    enrollment = CourseEnrollment.query.filter_by(student_id=student.id, offering_id=offering.id).first()
    if enrollment is None:
        enrollment = CourseEnrollment(
            student_id=student.id, offering_id=offering.id, status="APPROVED",
            requested_at=datetime.now(), reviewed_at=datetime.now(),
        )
        db.session.add(enrollment)
    else:
        enrollment.status = "APPROVED"
        if enrollment.reviewed_at is None:
            enrollment.reviewed_at = datetime.now()


def main() -> int:
    app = create_app()
    with app.app_context():
        # This creates only missing tables. Run the migration first for existing databases.
        db.create_all()
        program = get_program()
        semester = get_active_semester()
        db.session.flush()

        lecturer, lecturer_created = ensure_lecturer(program)
        students: dict[str, User] = {}
        student_created: dict[str, bool] = {}
        for row in STUDENTS:
            student, created = ensure_student(row, program)
            students[row["npm"]] = student
            student_created[row["npm"]] = created

        courses = {row["code"]: ensure_course(row, program) for row in COURSES}
        offerings: dict[str, ClassOffering] = {}
        for row in OFFERINGS:
            offering = ensure_offering(row, courses[row["course_code"]], semester, lecturer)
            offerings[row["course_code"]] = offering

        for npm, course_codes in ENROLLMENTS.items():
            for course_code in course_codes:
                ensure_enrollment(students[npm], offerings[course_code])

        db.session.commit()

        print("Data uji Smart Attendance berhasil disiapkan.")
        print(f"Program studi: {program.name} ({program.code}) · {program.faculty or FACULTY_NAME}")
        print(f"Semester: {semester.name}")
        print(f"Dosen demo: {lecturer.email} · {'akun baru' if lecturer_created else 'akun sudah ada; password dipertahankan'}")
        print("Mahasiswa uji:")
        for row in STUDENTS:
            student = students[row["npm"]]
            state = "akun baru" if student_created[row["npm"]] else "akun sudah ada; password dipertahankan"
            print(f"  - {student.npm} | {student.full_name} | {student.email} | {state}")
        print(f"Mata kuliah demo: {len(courses)}; kelas/jadwal demo: {len(offerings)}.")
        print("Akun BARU memakai password: " + DEMO_PASSWORD)
        print("Slot campuran: DEMO-IF-001 memiliki pertemuan Senin tatap muka dan Kamis online.")
        print("Catatan: tautan online menggunakan example.com sebagai placeholder; ganti sebelum demo langsung.")
        print("Catatan: tidak ada data wajah atau presensi palsu. Daftarkan wajah melalui dashboard untuk menguji presensi kamera.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
