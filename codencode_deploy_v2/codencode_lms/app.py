"""
codencode.my LMS — Flask Backend
=================================
  - Single app.py  (no blueprints needed at this scale)
  - SQLAlchemy ORM + PostgreSQL (falls back to SQLite for local dev)
  - Flask-Login for session auth
  - All file uploads go to /uploads on disk
  - JSON API consumed by the frontend
  - Roles: student | teacher | admin
"""

import os
import uuid
import secrets
import re
import hmac
import hashlib
import base64
import time
import threading
import urllib.request
import urllib.error
import urllib.parse
import json as _json_mod
from html import escape as html_escape
from datetime import datetime, timedelta
from functools import wraps
from contextlib import contextmanager

from dotenv import load_dotenv
load_dotenv()

import click
from flask import (Flask, request, jsonify, send_from_directory, send_file,
                   session, g, redirect, url_for, Response)
from flask_login import (LoginManager, login_user, logout_user,
                         login_required, current_user)
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload
from itsdangerous import BadSignature, SignatureExpired, URLSafeSerializer, URLSafeTimedSerializer
from werkzeug.utils import secure_filename

import io
import csv
from models import (db, to_myt, User, Course, Enrollment, Recording,
                    WatchLog, Material, Assignment, Submission, Attendance,
                    TimetableSession, Session, SessionParticipant,
                    Notification, Announcement,
                    LoginLog, Certificate,
                    Quiz, QuizQuestion, QuizChoice, QuizAttempt, QuizAnswer,
                    DiscussionPost, DiscussionReply, PostUpvote,
                    LastLesson, Cohort, Registration, CorporateEnquiry, CourseFeedback,
                    Workshop, WorkshopRun, WorkshopAttendee, WorkshopFeedback,
                    LessonSlide, MaterialProgress, CalendarEvent)
import models as _models
import gcal
import membership
import membership_rewards
import standards

# ─────────────────────────────────────────────
# App setup
# ─────────────────────────────────────────────
app = Flask(__name__, static_folder='static', template_folder='templates')

_db_url = os.environ.get('DATABASE_URL', 'sqlite:///codencode_lms.db')
if _db_url.startswith('postgres://'):
    _db_url = _db_url.replace('postgres://', 'postgresql://', 1)

# Signs login sessions and password-reset links, so it must never be in source.
_secret_key = os.environ.get('SECRET_KEY', '').strip()
if not _secret_key:
    if os.environ.get('RAILWAY_ENVIRONMENT') or not _db_url.startswith('sqlite'):
        raise RuntimeError('SECRET_KEY is not set. Set it to a long random value before starting the app.')
    _secret_key = secrets.token_hex(32)   # local dev only: logins reset on restart

app.config.update(
    SECRET_KEY=_secret_key,
    SQLALCHEMY_DATABASE_URI=_db_url,
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    UPLOAD_FOLDER=os.path.join(os.path.dirname(__file__), 'uploads'),
    MAX_CONTENT_LENGTH=2 * 1024 * 1024 * 1024,
    ALLOWED_VIDEO={'mp4', 'mov', 'mkv', 'webm'},
    ALLOWED_MATERIAL={'pdf', 'py', 'ipynb', 'zip', 'csv', 'txt', 'docx', 'pptx', 'html'},
    ALLOWED_SUBMISSION={'py', 'ipynb', 'zip', 'pdf', 'txt'},
    ALLOWED_RECEIPT={'pdf', 'jpg', 'jpeg', 'png', 'heic'},
)

db.init_app(app)

login_manager = LoginManager(app)
login_manager.login_view = 'serve_frontend'

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'receipts'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'avatars'), exist_ok=True)

_zoom_token_cache = {'token': None, 'expires_at': 0, 'api_url': 'https://api.zoom.us'}

SLIDE_MATERIALS = [
    (1, 'Session 01: Python Basics and Environment Setup', 'Session_01_Student_Python_Basics_and_Environment_Setup.html'),
    (2, 'Session 02: Control Flow Decisions and Loops', 'Session_02_Student_Control_Flow_Decisions_and_Loops.html'),
    (3, 'Session 03: Functions Modules and Reusable Code', 'Session_03_Student_Functions_Modules_and_Reusable_Code.html'),
    (4, 'Session 04: NumPy and Pandas Data Wrangling', 'Session_04_Student_NumPy_and_Pandas_Data_Wrangling.html'),
    (5, 'Session 05: Data Visualization Matplotlib and Seaborn', 'Session_05_Student_Data_Visualization_Matplotlib_and_Seaborn.html'),
    (6, 'Session 06: APIs and Real Data', 'Session_06_Student_APIs and Real Data.html'),
    (7, 'Session 07: Statistics and Probability', 'Session_07_Student_Statistics and Probability.html'),
    (8, 'Session 08: Feature Engineering', 'Session_08_Student_Feature Engineering.html'),
    (9, 'Session 09: Intro to Machine Learning', 'Session_09_Student_Intro to Machine Learning.html'),
    (10, 'Session 10: Regression Models Predict Any Number', 'Session_10_Student_Regression Models Predict Any Number.html'),
    (11, 'Session 11: Classification Random Forest and Evaluation', 'Session_11_Student_Classification Random Forest and Evaluation.html'),
    (12, 'Session 12: Neural Networks and Deep Learning', 'Session_12_Student_Neural Networks and Deep Learning.html'),
    (13, 'Session 13: LSTM and Time Series Sequential Learning', 'Session_13_Student_LSTM and Time Series Sequential Learning.html'),
    (14, 'Session 14: Vibe Coding - Building with AI', 'Session_14_Student_Vibe Coding — Building with AI.html'),
    (15, 'Session 15: Project Planning and Capstone Execution', 'Session_15_Student_Project Planning and Capstone Execution.html'),
]



@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# ─────────────────────────────────────────────
# Email utility
# ─────────────────────────────────────────────
_EMAIL_FROM     = os.environ.get('EMAIL_FROM', 'codencodemy@gmail.com')
_BREVO_API_KEY  = os.environ.get('BREVO_API_KEY', '')
_BUSINESS_NAME  = os.environ.get('BUSINESS_NAME',    'CODE N CODE SOLUTION')
_BUSINESS_SSM   = os.environ.get('BUSINESS_SSM',     '202603072017 (AS0511861-M)')
_BUSINESS_ADDR  = os.environ.get(
    'BUSINESS_ADDRESS',
    "1st Floor - Room 16, 117, Jalan Mutiara Emas 10/19, Taman Mount Austin, "
    "81100 Johor Bahru, Johor Darul Ta'zim, Malaysia"
)
_BUSINESS_PHONE = os.environ.get('BUSINESS_PHONE', '0196811628')
_BUSINESS_EMAIL = os.environ.get('BUSINESS_EMAIL', 'codencodemy@gmail.com')

# Shared secret with CNC Finance's one-way "invoice paid -> enroll student"
# sync (see that repo's backend/lms_sync.py). Must match FINANCE_SYNC_SECRET
# used there as the X-Finance-Secret header.
# .strip(): a value pasted into Railway can carry an invisible trailing line
# break (Windows clipboard), which would make it never match Finance's copy.
_FINANCE_SYNC_SECRET = os.environ.get('FINANCE_SYNC_SECRET', '').strip()
# The reverse direction: registrations raise invoices in CNC Finance
# (that repo's backend/lms_invoices.py). Same shared secret, sent back as
# x-lms-secret. Leave FINANCE_URL unset to switch the feature off.
_FINANCE_URL = os.environ.get('FINANCE_URL', '').strip().rstrip('/')
_BUSINESS_WEBSITE = os.environ.get('BUSINESS_WEBSITE', 'codencode.my')
_INVOICE_DUE_DAYS = int(os.environ.get('INVOICE_DUE_DAYS', '14'))
_BANK_NAME = os.environ.get('BANK_NAME', 'MAYBANK')
_BANK_ACCOUNT_NAME = os.environ.get('BANK_ACCOUNT_NAME', 'CODE N CODE SOLUTION')
_BANK_ACCOUNT_NO = os.environ.get('BANK_ACCOUNT_NO', '5512 7610 6077')
_DUITNOW_QR_PATH = os.environ.get('DUITNOW_QR_PATH', '/static/img/duitnow-qr.jpg')
# Login password for new student accounts (they sign in with their email).
_DEFAULT_STUDENT_PASSWORD = os.environ.get('DEFAULT_STUDENT_PASSWORD', 'CNC1234').strip() or 'CNC1234'

# ─────────────────────────────────────────────
# WhatsApp notifications disabled for now
# ─────────────────────────────────────────────
_WHATSAPP_DISABLED = True


def send_whatsapp(to_phone: str, body: str) -> bool:
    """WhatsApp sending is disabled for now."""
    app.logger.info('WhatsApp disabled; skipping message to %s', to_phone)
    return False


def _brevo_error_detail(exc) -> str:
    """Extract the actual reason Brevo rejected a request (its body has the real cause)."""
    if isinstance(exc, urllib.error.HTTPError):
        try:
            return f'HTTP {exc.code}: {exc.read().decode("utf-8", "replace")}'
        except Exception:
            return f'HTTP {exc.code}'
    return str(exc)


def send_email(to: str, subject: str, html_body: str):
    """Send email via Brevo HTTP API. Returns True on success, False on failure."""
    if not _BREVO_API_KEY:
        app.logger.warning('BREVO_API_KEY not set — skipping email to %s', to)
        return False
    try:
        payload = _json_mod.dumps({
            'sender':     {'name': _BUSINESS_NAME, 'email': _EMAIL_FROM},
            'to':         [{'email': to}],
            'subject':    subject,
            'htmlContent': html_body,
        }).encode('utf-8')
        req = urllib.request.Request(
            'https://api.brevo.com/v3/smtp/email',
            data    = payload,
            headers = {
                'api-key':      _BREVO_API_KEY,
                'Content-Type': 'application/json',
                'Accept':       'application/json',
            },
            method = 'POST'
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
        return True
    except Exception as exc:
        app.logger.error('Email send failed to %s: %s', to, _brevo_error_detail(exc))
        return False


def send_email_bulk(recipients: list[str], subject: str, html_body: str):
    """Send the same email to a list of addresses."""
    results = {r: send_email(r, subject, html_body) for r in recipients}
    return results


def _email_wrapper(title: str, body_html: str) -> str:
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
  body{{font-family:'Lato',Arial,sans-serif;background:#0D2625;margin:0;padding:24px}}
  .card{{background:#1e3530;border:1px solid rgba(198,206,197,.18);border-radius:12px;
         max-width:560px;margin:0 auto;padding:36px 40px}}
  .logo{{font-size:20px;font-weight:700;color:#C6CEC5;letter-spacing:-.02em;margin-bottom:24px}}
  .logo span{{color:#7ec8a0}}
  h2{{color:#E8F0E9;margin:0 0 16px;font-size:22px}}
  p{{color:#A4B4A4;line-height:1.6;margin:0 0 14px}}
  .btn{{display:inline-block;background:#30463D;color:#C6CEC5;border:1px solid rgba(198,206,197,.3);
        border-radius:8px;padding:12px 24px;text-decoration:none;font-weight:700;margin-top:8px}}
  .footer{{color:#627160;font-size:11px;margin-top:24px;border-top:1px solid rgba(198,206,197,.1);
           padding-top:16px}}
  .badge{{display:inline-block;background:rgba(126,200,160,.15);color:#7ec8a0;
          border:1px solid rgba(126,200,160,.3);border-radius:4px;
          padding:2px 10px;font-size:12px;font-weight:700}}
</style></head>
<body><div class="card">
  <div class="logo">codencode<span>.my</span></div>
  <h2>{title}</h2>
  {body_html}
  <div class="footer">learn.codencode.my &nbsp;·&nbsp; This is an automated message, please do not reply.<br>For any matters, WhatsApp us at +60 19-861 1628.</div>
</div></body></html>"""


def email_welcome(student_name: str, email: str, course_title: str, temp_password: str = None):
    creds_html = ''
    if temp_password:
        creds_html = f"""
        <p>Here are your login details:</p>
        <p style="background:#22301F;border:1px solid rgba(198,206,197,.15);border-radius:8px;
                  padding:12px 16px;font-family:monospace">
          Email: <strong>{email}</strong><br>
          Temporary password: <strong>{temp_password}</strong>
        </p>
        <p style="color:#627160;font-size:12px">You can change this anytime from your profile,
        or use "Forgot password?" on the login page if you lose it.</p>
        """
    body = f"""
    <p>Hi <strong>{student_name}</strong>,</p>
    <p>Welcome to <strong>{course_title}</strong> on codencode.my! Your account is ready.</p>
    {creds_html}
    <p>Log in now to access your course materials, timetable, and assignments.</p>
    <a class="btn" href="https://learn.codencode.my">Start Learning →</a>
    """
    return send_email(email, f'Welcome to {course_title} — codencode.my', _email_wrapper('Welcome aboard! 🎉', body))


def email_password_reset(student_name: str, email: str, reset_url: str):
    body = f"""
    <p>Hi <strong>{student_name}</strong>,</p>
    <p>We received a request to reset your codencode.my password. Click below to choose a new one.</p>
    <a class="btn" href="{reset_url}">Reset Password →</a>
    <p style="color:#627160;font-size:12px">This link expires in 1 hour. If you didn't request this,
    you can safely ignore this email — your password won't be changed.</p>
    """
    return send_email(email, 'Reset your password — codencode.my', _email_wrapper('Password Reset Requested 🔑', body))


def email_assignment_graded(student_name: str, email: str, assignment_title: str, score, feedback: str):
    body = f"""
    <p>Hi <strong>{student_name}</strong>,</p>
    <p>Your assignment <strong>{assignment_title}</strong> has been graded.</p>
    <p><span class="badge">Score: {score} / 100</span></p>
    {'<p><em>' + feedback + '</em></p>' if feedback else ''}
    <a class="btn" href="https://learn.codencode.my">View Feedback →</a>
    """
    return send_email(email, f'Assignment graded: {assignment_title}', _email_wrapper('Assignment Result', body))


def email_certificate_issued(student_name: str, email: str, course_title: str, cert_number: str, cert_id: int):
    body = f"""
    <p>Hi <strong>{student_name}</strong>,</p>
    <p>Congratulations! You have successfully completed <strong>{course_title}</strong>.</p>
    <p><span class="badge">{cert_number}</span></p>
    <p>Your certificate is ready to download and share on LinkedIn.</p>
    <a class="btn" href="https://learn.codencode.my/api/certificates/{cert_id}/download">Download Certificate →</a>
    """
    return send_email(email, f'Your Certificate for {course_title} is Ready!', _email_wrapper('Certificate Issued 🎓', body))


def email_new_material(student_name: str, email: str, course_title: str, material_title: str, session: int):
    body = f"""
    <p>Hi <strong>{student_name}</strong>,</p>
    <p>New content is available in <strong>{course_title}</strong>:</p>
    <p><strong>Session {session} - {material_title}</strong></p>
    <a class="btn" href="https://learn.codencode.my">View Material →</a>
    """
    return send_email(email, f'New material: {material_title} — codencode.my', _email_wrapper('New Content Available', body))


def email_session_reminder(student_name: str, email: str, session_title: str, session_dt: str, zoom_link: str):
    zoom_btn = f'<a class="btn" href="{zoom_link}">Join Session →</a>' if zoom_link else ''
    body = f"""
    <p>Hi <strong>{student_name}</strong>,</p>
    <p>Reminder: your session is starting soon.</p>
    <p><strong>{session_title}</strong><br><span class="badge">{session_dt}</span></p>
    {zoom_btn}
    """
    return send_email(email, f'Session reminder: {session_title}', _email_wrapper('Upcoming Session ⏰', body))


def email_announcement(student_name: str, email: str, announcement_title: str, announcement_body: str):
    body = f"""
    <p>Hi <strong>{student_name}</strong>,</p>
    <p>{announcement_body}</p>
    <a class="btn" href="https://learn.codencode.my">View on Portal →</a>
    """
    return send_email(email, announcement_title, _email_wrapper(announcement_title, body))


def email_enrollment_confirmation(enrollment) -> bool:
    """Send class schedule and preparation guide to newly confirmed student."""
    s = enrollment.student
    if not s or not s.email:
        return False

    course = enrollment.course

    # Build schedule lines from class_timing or cohort schedule
    sched_lines = []
    if enrollment.class_timing:
        sched_lines.append(enrollment.class_timing)
    if enrollment.cohort and enrollment.cohort.schedule:
        import json as _json
        try:
            slots = _json.loads(enrollment.cohort.schedule)
            for sl in slots:
                day, st, en = sl.get('day',''), sl.get('start',''), sl.get('end','')
                if day and st:
                    sched_lines.append(f'{day}: {st}–{en}')
        except Exception:
            pass
    sched_html = ''.join(f'<li>{ln}</li>' for ln in sched_lines) if sched_lines \
                 else '<li>To be confirmed — check your student portal</li>'

    # First class date
    start_html = ''
    if enrollment.cohort and enrollment.cohort.start_date:
        start_html = f"<p><strong>First Class:</strong> {enrollment.cohort.start_date.strftime('%A, %d %B %Y')}</p>"
    elif course.start_date:
        start_html = f"<p><strong>First Class:</strong> {course.start_date.strftime('%A, %d %B %Y')}</p>"

    # What to prepare — tailored by programme keyword
    prog = (course.programme or course.title or '').lower()
    if any(k in prog for k in ('machine learning', ' ml', 'data science', 'deep learning', 'ai ')):
        prep = [
            'Laptop — Windows, Mac, or Linux',
            'Python 3.10+ installed',
            'Jupyter Notebook or VSCode with Python extension',
            'pip packages: numpy, pandas, matplotlib, scikit-learn (we will guide installation)',
            'Stable internet connection (min 5 Mbps)',
            'Notebook and pen',
        ]
    else:
        prep = [
            'Laptop — Windows, Mac, or Linux',
            'Python 3.10+ — <a href="https://www.python.org/downloads/" style="color:#7ec8a0">python.org/downloads</a>',
            'Visual Studio Code — <a href="https://code.visualstudio.com/" style="color:#7ec8a0">code.visualstudio.com</a>',
            'Stable internet connection (min 5 Mbps)',
            'Notebook and pen',
        ]
    prep_html = ''.join(f'<li style="margin-bottom:6px">{it}</li>' for it in prep)

    body = f"""
    <p>Hi <strong>{s.name}</strong>,</p>
    <p>You are officially enrolled in <strong>{course.title}</strong>. Here is everything you need before your first class.</p>
    {start_html}
    <p><strong>Class Schedule:</strong></p>
    <ul style="color:#A4B4A4;padding-left:18px;margin:6px 0 16px">{sched_html}</ul>
    <p><strong>What to Prepare:</strong></p>
    <ul style="color:#A4B4A4;padding-left:18px;margin:6px 0 16px">{prep_html}</ul>
    <p>Log in to your student portal to view your timetable, materials, and assignments.</p>
    <a class="btn" href="https://learn.codencode.my">Open Student Portal →</a>
    <p style="color:#627160;font-size:12px;margin-top:18px">
      Questions? Email us at <a href="mailto:codencode@gmail.com" style="color:#7ec8a0">codencode@gmail.com</a>
    </p>
    """
    return send_email(
        s.email,
        f'You\'re In! Class Details for {course.title} — codencode.my',
        _email_wrapper('Enrolment Confirmed ✅', body)
    )


# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────
def allowed(filename, allowed_set):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in allowed_set


def save_upload(file, subfolder, allowed_set):
    if not file or file.filename == '':
        raise ValueError('No file provided')
    if not allowed(file.filename, allowed_set):
        raise ValueError(f'File type not allowed. Allowed: {allowed_set}')
    ext = file.filename.rsplit('.', 1)[1].lower()
    stored_name = f"{uuid.uuid4().hex}.{ext}"
    dest = os.path.join(app.config['UPLOAD_FOLDER'], subfolder)
    os.makedirs(dest, exist_ok=True)
    file.save(os.path.join(dest, stored_name))
    return stored_name, file.filename


def human_size(path):
    try:
        b = os.path.getsize(path)
        for unit in ['B', 'KB', 'MB', 'GB']:
            if b < 1024:
                return f"{b:.1f} {unit}"
            b /= 1024
        return f"{b:.1f} TB"
    except Exception:
        return '—'


def teacher_required(f):
    @wraps(f)
    @login_required
    def wrapper(*args, **kwargs):
        if current_user.role not in ('teacher', 'admin'):
            return jsonify({'error': 'Teachers only'}), 403
        return f(*args, **kwargs)
    return wrapper


def student_required(f):
    @wraps(f)
    @login_required
    def wrapper(*args, **kwargs):
        if current_user.role != 'student':
            return jsonify({'error': 'Students only'}), 403
        return f(*args, **kwargs)
    return wrapper


def admin_required(f):
    @wraps(f)
    @login_required
    def wrapper(*args, **kwargs):
        if current_user.role != 'admin':
            return jsonify({'error': 'Admins only'}), 403
        return f(*args, **kwargs)
    return wrapper


def enrolled_or_staff(course_id):
    """Return True if current user is teacher, admin, or enrolled student."""
    if current_user.role in ('teacher', 'admin'):
        return True
    return Enrollment.query.filter_by(
        student_id=current_user.id, course_id=course_id).first() is not None


# Keep old name as alias for backwards compat
enrolled_or_teacher = enrolled_or_staff


def recording_visible_to_student_filter(course_id, student_id):
    enrollment = Enrollment.query.filter_by(
        student_id=student_id, course_id=course_id).first()
    if not enrollment:
        return db.false()
    if enrollment.cohort_id:
        return db.or_(
            Recording.cohort_id.is_(None),
            Recording.cohort_id == enrollment.cohort_id
        )
    return Recording.cohort_id.is_(None)


def visible_recordings_query(course_id, student_id=None):
    query = Recording.query.filter_by(course_id=course_id)
    if student_id:
        query = query.filter(recording_visible_to_student_filter(course_id, student_id))
    return query


def _teacher_has_direct_students(course_id):
    """True when students in this course were assigned to the current teacher
    (the 'Teacher Assigned' choice on an enrolment)."""
    return Enrollment.query.filter_by(
        course_id=course_id, teacher_id=current_user.id).first() is not None


def teacher_student_scope(course_id):
    """Which students the current teacher may see/mark in this course.
    None = all of them. A teacher whose ONLY link to the course is students
    assigned directly to her gets just those students' ids."""
    if current_user.role != 'teacher':
        return None
    course = Course.query.get(course_id)
    if not course:
        return None
    if (course.teacher_id == current_user.id
            or Cohort.query.filter_by(course_id=course_id, teacher_id=current_user.id).first()
            or (course.teacher_id is None and User.query.filter_by(role='teacher').count() == 1)):
        return None
    mine = {e.student_id for e in Enrollment.query.filter_by(
        course_id=course_id, teacher_id=current_user.id).all()}
    return mine or None


def teacher_can_manage_course(course_id):
    """Return True when the current teacher/admin may manage this course."""
    if current_user.role == 'admin':
        return True
    if current_user.role != 'teacher':
        return False
    course = Course.query.get(course_id)
    if not course:
        return False
    if course.teacher_id == current_user.id:
        return True
    if Cohort.query.filter_by(course_id=course_id, teacher_id=current_user.id).first():
        return True
    if _teacher_has_direct_students(course_id):
        return True
    # Backwards-compatible fallback for old installs with one teacher and unassigned courses.
    return course.teacher_id is None and User.query.filter_by(role='teacher').count() == 1


def teacher_manageable_course_ids():
    """Return course ids the current user can manage."""
    if current_user.role == 'admin':
        return [c.id for c in Course.query.all()]
    if current_user.role != 'teacher':
        return []

    ids = {c.id for c in Course.query.filter_by(teacher_id=current_user.id).all()}
    ids.update(
        h.course_id for h in Cohort.query.filter_by(teacher_id=current_user.id).all()
        if h.course_id
    )
    ids.update(e.course_id for e in Enrollment.query.filter_by(teacher_id=current_user.id).all())
    if User.query.filter_by(role='teacher').count() == 1:
        ids.update(c.id for c in Course.query.filter_by(teacher_id=None).all())
    return sorted(ids)


def next_document_number():
    """Next number in the single shared serial used for invoices, receipts, and
    certificates. First number is 111. All three document types for the same
    enrollment share one number (e.g. INV-111 / RCP-111 / CC-111)."""
    last_number = 110
    for (doc_no,) in Enrollment.query.filter(Enrollment.document_number.isnot(None)) \
                                      .with_entities(Enrollment.document_number).all():
        last_number = max(last_number, doc_no)
    for (cert_no,) in Certificate.query.filter(Certificate.cert_number.isnot(None)) \
                                        .with_entities(Certificate.cert_number).all():
        match = re.search(r'(\d+)$', cert_no or '')
        if match:
            last_number = max(last_number, int(match.group(1)))
    for (doc_no,) in WorkshopAttendee.query.filter(WorkshopAttendee.document_number.isnot(None)) \
                                           .with_entities(WorkshopAttendee.document_number).all():
        last_number = max(last_number, doc_no)
    return last_number + 1


def get_or_assign_document_number(enrollment) -> int:
    """Return this enrollment's shared document number, assigning one on first use."""
    if not enrollment.document_number:
        enrollment.document_number = next_document_number()
        db.session.commit()
    return enrollment.document_number


def send_certificate_email(cert):
    """Email a download link for an issued student certificate."""
    if not cert or not cert.student or not cert.student.email or not cert.course:
        return False
    return email_certificate_issued(
        cert.student.name, cert.student.email,
        cert.course.title, cert.cert_number, cert.id
    )


def issue_certificate_for(student_id, course_id, send_email_now=True, certificate_date=None):
    """Create and email a certificate for an enrolled student/course."""
    student = User.query.get(student_id)
    course = Course.query.get(course_id)
    if not student or student.role != 'student' or not course:
        return None, ('student/course not found', 404)
    enrollment = Enrollment.query.filter_by(student_id=student_id, course_id=course_id).first()
    if not enrollment:
        return None, ('Student is not enrolled in this course', 400)
    existing = Certificate.query.filter_by(student_id=student_id, course_id=course_id).first()
    if existing:
        return existing, None

    cert = None
    for _ in range(5):
        doc_num = get_or_assign_document_number(enrollment)
        cert = Certificate(
            student_id=student_id,
            course_id=course_id,
            issued_by=current_user.id,
            certificate_date=certificate_date,
            cert_number=f'CC-{doc_num:03d}'
        )
        db.session.add(cert)
        try:
            db.session.commit()
            break
        except IntegrityError:
            db.session.rollback()
            existing = Certificate.query.filter_by(student_id=student_id, course_id=course_id).first()
            if existing:
                return existing, None
            cert = None
    if cert is None:
        return None, ('Could not generate a unique certificate number. Please try again.', 409)

    if send_email_now:
        send_certificate_email(cert)
    return cert, None


def issue_blank_name_certificate_for(course_id, certificate_date=None):
    """Create a course certificate without a named student, for workshops."""
    course = Course.query.get(course_id)
    if not course:
        return None, ('course not found', 404)

    cert = None
    for _ in range(5):
        cert = Certificate(
            student_id=None,
            course_id=course_id,
            issued_by=current_user.id,
            certificate_date=certificate_date,
            cert_number=f'CC-{next_document_number():03d}'
        )
        db.session.add(cert)
        try:
            db.session.commit()
            break
        except IntegrityError:
            db.session.rollback()
            cert = None
    if cert is None:
        return None, ('Could not generate a unique certificate number. Please try again.', 409)
    return cert, None


def teacher_can_manage_workshop(workshop_id):
    if current_user.role == 'admin':
        return True
    if current_user.role != 'teacher':
        return False
    workshop = Workshop.query.get(workshop_id)
    if not workshop:
        return False
    if WorkshopRun.query.filter_by(workshop_id=workshop_id, teacher_id=current_user.id).first():
        return True
    return not workshop.runs and User.query.filter_by(role='teacher').count() == 1


def certificate_course_for_workshop(workshop):
    course = Course.query.filter_by(title=workshop.title).first()
    if course:
        return course
    course = Course(
        title=workshop.title,
        description=workshop.description or '',
        total_sessions=1,
        programme='Workshop',
        language='en',
        teacher_id=current_user.id if current_user.role == 'teacher' else None,
    )
    db.session.add(course)
    db.session.flush()
    return course


def issue_workshop_certificate_for(student_id, workshop_id, send_email_now=True, certificate_date=None):
    student = User.query.get(student_id)
    workshop = Workshop.query.get(workshop_id)
    if not student or student.role != 'student' or not workshop:
        return None, ('student/workshop not found', 404)

    course = certificate_course_for_workshop(workshop)
    enrollment = Enrollment.query.filter_by(student_id=student.id, course_id=course.id).first()
    if not enrollment:
        enrollment = Enrollment(
            student_id=student.id,
            course_id=course.id,
            payment_status='paid',
            class_format='workshop',
        )
        attendee = WorkshopAttendee.query.join(WorkshopRun).filter(
            WorkshopRun.workshop_id == workshop.id,
            WorkshopAttendee.client_id == student.id
        ).order_by(WorkshopAttendee.registered_at.desc()).first()
        if attendee and attendee.document_number:
            enrollment.document_number = attendee.document_number
        db.session.add(enrollment)
        db.session.flush()

    existing = Certificate.query.filter_by(student_id=student.id, course_id=course.id).first()
    if existing:
        return existing, None

    cert = None
    for _ in range(5):
        doc_num = get_or_assign_document_number(enrollment)
        cert = Certificate(
            student_id=student.id,
            course_id=course.id,
            issued_by=current_user.id,
            certificate_date=certificate_date,
            cert_number=f'CC-{doc_num:03d}'
        )
        db.session.add(cert)
        try:
            db.session.commit()
            break
        except IntegrityError:
            db.session.rollback()
            existing = Certificate.query.filter_by(student_id=student.id, course_id=course.id).first()
            if existing:
                return existing, None
            cert = None
    if cert is None:
        return None, ('Could not generate a unique certificate number. Please try again.', 409)

    if send_email_now:
        send_certificate_email(cert)
    return cert, None


def _certificate_quantity(data):
    try:
        qty = int(data.get('quantity') or 1)
    except (TypeError, ValueError):
        return None, ('quantity must be a number', 400)
    if qty < 1:
        return None, ('quantity must be at least 1', 400)
    if qty > 200:
        return None, ('quantity cannot exceed 200 per batch', 400)
    return qty, None


# ─────────────────────────────────────────────
# Serve frontends
# ─────────────────────────────────────────────
@app.route('/')
@app.route('/lms')
@app.route('/login')
@app.route('/reset-password')
def serve_frontend():
    # form.codencode.my points at this same app; its home page is the form portal.
    if request.path == '/' and request.host.split(':')[0].lower().startswith('form.'):
        return serve_portal()
    return send_from_directory('templates', 'lms.html')


@app.route('/admin')
@login_required
def serve_admin():
    if current_user.role not in ('admin', 'teacher'):
        return send_from_directory('templates', 'lms.html')
    return send_from_directory('templates', 'admin.html')


@app.route('/present/<int:mid>')
@login_required
def serve_present(mid):
    """Trainer presenter view for a lesson's slides (reads /api/lms/material/<mid>,
    which does the access check)."""
    return send_from_directory('templates', 'present.html')


# ─────────────────────────────────────────────
# Public Registration
# ─────────────────────────────────────────────
@app.route('/register', methods=['GET'])
def serve_register():
    # The old long form is retired; links to it open the portal's form.
    args = {'form': 'register'}
    if request.args.get('ref'):
        args['ref'] = request.args['ref']
    return redirect(url_for('serve_portal', **args))


@app.route('/register', methods=['POST'])
def public_register():
    data = request.get_json(silent=True) or {}
    # Honeypot: real visitors never see or fill this field.
    if str(data.get('website', '')).strip():
        return jsonify({'ok': True}), 200
    # The short portal form (form.codencode.my) asks only name, email, phone,
    # course and location; the full /register page also requires learning goals.
    source = 'portal' if data.get('source') == 'portal' else 'register'
    required = ('full_name', 'whatsapp', 'email', 'course') + (('learning_goals',) if source == 'register' else ())
    missing = [f for f in required if not str(data.get(f, '')).strip()]
    if missing:
        return jsonify({'detail': f'Missing required fields: {", ".join(missing)}'}), 400
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', str(data['email']).strip()):
        return jsonify({'detail': 'Please enter a valid email address.'}), 400
    phone = standards.normalize_phone(data['whatsapp'])
    if not phone:
        return jsonify({'code': 'phone', 'detail': 'Please enter a valid phone number, with the country code '
                                                   'if it is not Malaysian.'}), 400

    reg = Registration(
        full_name          = standards.tidy_name(data['full_name']),
        whatsapp           = phone,
        email              = data['email'].strip().lower(),
        occupation         = data.get('occupation', '').strip(),
        language           = data.get('language', ''),
        experience_level   = data.get('experience_level', ''),
        referral_source    = data.get('referral_source', ''),
        learning_goals     = data.get('learning_goals', '').strip(),
        course             = data.get('course', ''),
        class_format       = data.get('class_format', ''),
        total_fee          = data.get('total_fee', ''),
        payment_preference = data.get('payment_preference', ''),
        instalment_week1   = data.get('instalment_week1', ''),
        instalment_week3   = data.get('instalment_week3', ''),
        timing             = data.get('timing', ''),
        location           = str(data.get('location', '') or '').strip()[:100],
        source             = source,
    )
    db.session.add(reg)
    db.session.commit()
    membership_rewards.record_referral(reg, data.get('ref'))

    e = {k: html_escape(str(v or '')) for k, v in reg.to_dict().items()}
    detail_lines = ''.join(
        f'<strong>{label}:</strong> {e[key]}<br>'
        for label, key in (('Format', 'class_format'), ('Timing', 'timing'), ('Location', 'location'))
        if e[key]
    )
    try:
        send_email(
            reg.email,
            'Registration Received — codencode.my',
            _email_wrapper('We got your registration! 🎉', f'''
                <p>Hi {e["full_name"]},</p>
                <p>Thanks for registering with <strong>codencode.my</strong>! We've received your details and will WhatsApp you at <strong>{e["whatsapp"]}</strong> within 24 hours to confirm your slot.</p>
                <p><strong>Course:</strong> {e["course"] or 'Python / ML'}<br>
                {detail_lines}</p>
                <p>Questions? Just reply to this email or WhatsApp us at +60196811628.</p>
            ''')
        )
    except Exception as exc:
        app.logger.warning('Registration confirmation email failed: %s', exc)

    # Raise the RM0 Pending invoice in CNC Finance in the background, so a slow
    # or offline Finance never holds up the student's form.
    if _FINANCE_URL:
        threading.Thread(target=_raise_finance_invoice_bg, args=(reg.id,), daemon=True).start()

    return jsonify({'ok': True, 'id': reg.id}), 200


# ── CNC Finance invoices for registrations ──────────────────
def _finance_call(path, payload=None):
    """POST to CNC Finance's LMS integration. Returns (ok, data_or_message);
    never raises, so a Finance problem can't break the LMS."""
    if not _FINANCE_URL or not _FINANCE_SYNC_SECRET:
        return False, 'Finance link not configured'
    req = urllib.request.Request(
        f'{_FINANCE_URL}/api/integrations/lms{path}',
        data=_json_mod.dumps(payload or {}).encode(),
        headers={'Content-Type': 'application/json', 'x-lms-secret': _FINANCE_SYNC_SECRET},
        method='POST')
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return True, _json_mod.loads(resp.read().decode() or '{}')
    except urllib.error.HTTPError as exc:
        try:
            detail = _json_mod.loads(exc.read().decode()).get('detail')
        except Exception:
            detail = None
        return False, f'Finance error {exc.code}: {detail or exc.reason}'
    except Exception as exc:
        return False, f'Finance unreachable: {exc}'


def _finance_ref(reg):
    return f'lms-reg-{reg.id}'


def standard_course_fee(title, class_format=''):
    """Standard price in RM, or None. Prices live in standards.py."""
    return standards.standard_fee(title, class_format)[0]


@app.route('/api/admin/standard-fee')
@admin_required
def api_admin_standard_fee():
    fee, label = standards.standard_fee(request.args.get('title'), request.args.get('class_format', ''))
    return jsonify({'fee': fee, 'label': label})


def _raise_finance_invoice(reg):
    """Create (or fetch, it's idempotent) the Finance invoice for a
    registration, at the course's standard price when there is one, and
    remember its number. Returns True on success."""
    ok, out = _finance_call('/registration', {
        'external_ref': _finance_ref(reg), 'name': reg.full_name, 'email': reg.email,
        'phone': reg.whatsapp or '', 'course': reg.course or 'Course',
        'location': reg.location or '', 'timing': reg.timing or '',
        'amount': standard_course_fee(reg.course, reg.class_format) or 0,
    })
    if ok:
        reg.finance_invoice_number = out.get('invoice_number')
        reg.finance_note = ''
    else:
        reg.finance_note = str(out)[:300]
        app.logger.warning('Finance invoice for registration %s failed: %s', reg.id, out)
    db.session.commit()
    return ok


def _raise_finance_quote(enq):
    """Corporate enquiry -> Draft quotation in CNC Finance (idempotent)."""
    ok, out = _finance_call('/corporate', {
        'external_ref': f'lms-corp-{enq.id}', 'company': enq.company, 'contact_name': enq.contact_name or '',
        'email': enq.email or '', 'phone': enq.phone or '', 'pax': enq.pax,
        'hrd_claim': enq.hrd_claim or '', 'location': enq.location or '',
        'topics': [t.strip() for t in (enq.topics or '').split(',') if t.strip()],
        'requirements': enq.requirements or '',
        'ssm': enq.ssm or '', 'mycoid': enq.mycoid or '', 'contact_role': enq.contact_role or '',
        'mode': enq.mode or '', 'dates': [d for d in (enq.preferred_dates or '').split(',') if d],
        'start_time': enq.start_time or '', 'end_time': enq.end_time or '',
        'participants': enq.participant_list(),
    })
    if ok:
        enq.finance_quote_number = out.get('quote_number')
        enq.finance_note = ''
    else:
        enq.finance_note = str(out)[:300]
        app.logger.warning('Finance quotation for corporate enquiry %s failed: %s', enq.id, out)
    db.session.commit()
    return ok


def _raise_finance_quote_bg(enq_id):
    with app.app_context():
        enq = CorporateEnquiry.query.get(enq_id)
        if enq:
            _raise_finance_quote(enq)


def _raise_finance_invoice_bg(reg_id):
    with app.app_context():
        reg = Registration.query.get(reg_id)
        if reg:
            _raise_finance_invoice(reg)


@app.route('/api/admin/registrations', methods=['GET'])
@login_required
def api_admin_registrations():
    if current_user.role != 'admin':
        return jsonify({'error': 'Forbidden'}), 403
    regs = Registration.query.order_by(Registration.submitted_at.desc()).all()
    # Flag sign-ups whose email already has a student login, so the approve
    # panel can say "existing account" instead of promising a new password.
    emails = {r.email for r in regs}
    existing = {u.email: u.id for u in User.query.filter(User.email.in_(emails)).all()} if emails else {}
    out = []
    for r in regs:
        d = r.to_dict()
        d['existing_user_id'] = existing.get(r.email)
        d['standard_fee'] = standard_course_fee(r.course, r.class_format)
        out.append(d)
    return jsonify(out)


@app.route('/api/admin/registrations/<int:rid>', methods=['PUT'])
@admin_required
def api_admin_update_registration(rid):
    reg = Registration.query.get_or_404(rid)
    status = (request.get_json(silent=True) or {}).get('status')
    if status not in ('new', 'cancelled'):
        return jsonify({'error': 'status must be new or cancelled (use Approve to enrol)'}), 400
    if reg.status == 'enrolled':
        return jsonify({'error': 'This registration is already enrolled; manage it from the student profile.'}), 409
    reg.status = status
    finance = None
    if status == 'cancelled' and reg.finance_invoice_number:
        # Finance only deletes it while it's still Pending with no deposit.
        ok, out = _finance_call(f'/registration/{_finance_ref(reg)}/cancel')
        if ok and out.get('deleted'):
            finance = f'Invoice {reg.finance_invoice_number} removed from Finance'
            reg.finance_invoice_number = None
            reg.finance_note = ''
        else:
            finance = (out.get('reason') if ok else out) or 'Invoice left in Finance'
            reg.finance_note = str(finance)[:300]
    elif status == 'new' and not reg.finance_invoice_number and _FINANCE_URL:
        _raise_finance_invoice(reg)   # moved back to pending: raise a fresh RM0 invoice
    db.session.commit()
    return jsonify({**reg.to_dict(), 'finance': finance})


@app.route('/api/admin/registrations/<int:rid>/approve', methods=['POST'])
@admin_required
def api_admin_approve_registration(rid):
    """Turn a sign-up into a student: create the login (or reuse the existing
    one for this email), enrol them in the chosen LMS course, optionally send
    the welcome email, and mark the registration Enrolled."""
    reg = Registration.query.get_or_404(rid)
    data = request.get_json(silent=True) or {}

    course = Course.query.get(data.get('course_id') or 0)
    if not course:
        return jsonify({'error': 'Choose an LMS course to enrol them in.'}), 400
    cohort_id = data.get('cohort_id') or None
    if cohort_id:
        cohort = Cohort.query.get(cohort_id)
        if not cohort or cohort.course_id != course.id:
            return jsonify({'error': 'That class does not belong to the chosen course.'}), 400
    teacher_id = data.get('teacher_id') or None
    if teacher_id:
        t = User.query.get(teacher_id)
        if not t or t.role not in ('teacher', 'admin'):
            return jsonify({'error': 'Unknown teacher.'}), 400
    payment_status = data.get('payment_status') if data.get('payment_status') in ('paid', 'pending') else 'pending'
    enrolled_at = datetime.utcnow()
    if data.get('enrolled_at'):
        try:
            enrolled_at = datetime.strptime(data['enrolled_at'], '%Y-%m-%d')
        except ValueError:
            return jsonify({'error': 'Start date must be YYYY-MM-DD'}), 400

    user = User.query.filter_by(email=reg.email).first()
    if user and user.role != 'student':
        return jsonify({'error': f'{reg.email} belongs to a {user.role} account, not a student.'}), 409
    if user and Enrollment.query.filter_by(student_id=user.id, course_id=course.id).first():
        return jsonify({'error': f'{user.name} is already enrolled in {course.title}.'}), 409

    plain_pw = None
    if not user:
        plain_pw = _DEFAULT_STUDENT_PASSWORD
        user = User(name=standards.tidy_name(reg.full_name), email=reg.email, role='student',
                    phone=standards.clean_phone(reg.whatsapp), language_pref='en')
        user.set_password(plain_pw)
        user.temp_password = plain_pw
        db.session.add(user)
        db.session.flush()
    elif reg.whatsapp and not user.phone:
        user.phone = standards.clean_phone(reg.whatsapp)

    enr = Enrollment(
        student_id=user.id, course_id=course.id, enrolled_at=enrolled_at,
        payment_status=payment_status,
        payment_remarks=str(data.get('remarks', '') or '').strip()[:500],
        class_timing=str(data.get('class_timing', '') or '').strip()[:300],
        class_format=str(data.get('class_format', '') or '')[:20],
        cohort_id=cohort_id, teacher_id=teacher_id,
    )
    db.session.add(enr)
    reg.status = 'enrolled'
    reg.user_id = user.id
    db.session.commit()
    card = membership.issue_on_approval(user)

    welcome_sent = False
    if plain_pw and data.get('send_welcome', True):
        try:
            email_welcome(user.name, user.email, course.title, plain_pw)
            welcome_sent = True
        except Exception as exc:
            app.logger.warning('Welcome email failed for registration %s: %s', reg.id, exc)
    _send_cohort_schedule(enr)

    # Put the fee on the registration's Finance invoice, renaming its line to
    # the exact LMS course title: when the invoice is later marked Paid,
    # Finance's paid -> enrol sync matches courses by that title.
    invoice = None
    amount = data.get('amount')
    if _FINANCE_URL and amount not in (None, ''):
        try:
            amount = round(float(amount), 2)
        except (TypeError, ValueError):
            amount = None
        if amount is not None and amount >= 0:
            if not reg.finance_invoice_number:
                _raise_finance_invoice(reg)
            ok, out = _finance_call(f'/registration/{_finance_ref(reg)}/amount',
                                    {'amount': amount, 'course_title': course.title})
            if ok:
                reg.finance_invoice_number = out.get('invoice_number') or reg.finance_invoice_number
                reg.finance_note = ''
                invoice = {'ok': True, 'number': reg.finance_invoice_number, 'amount': out.get('amount')}
            else:
                reg.finance_note = str(out)[:300]
                invoice = {'ok': False, 'message': str(out), 'number': reg.finance_invoice_number}
            db.session.commit()

    return jsonify({
        'registration': reg.to_dict(),
        'invoice': invoice,
        'card': card,
        'student_id': user.id,
        'account_created': plain_pw is not None,
        'temp_password': plain_pw,
        'welcome_sent': welcome_sent,
        'course_title': course.title,
        'calendar': bool(cohort_id and gcal.enabled()),
        'login_url': (request.host_url.rstrip('/').replace('://form.', '://learn.')) + '/login',
    })


# ─────────────────────────────────────────────
# Form portal (form.codencode.my) — corporate training enquiries
# ─────────────────────────────────────────────
_CORP_STATUSES = ('new', 'contacted', 'won', 'lost')


@app.route('/favicon.ico')
def serve_favicon():
    # Square codencode mark (16-256px). Browsers ask for /favicon.ico even
    # on pages without an icon tag, e.g. certificate and feedback pages.
    return send_from_directory(os.path.join(app.static_folder, 'img'), 'favicon.ico',
                               mimetype='image/vnd.microsoft.icon', max_age=86400)


@app.route('/portal')
def serve_portal():
    with open(os.path.join(app.root_path, 'templates', 'portal.html'), encoding='utf-8') as f:
        page = f.read()
    courses = _json_mod.dumps(standards.COURSES, ensure_ascii=False).replace('<', '\\u003c')
    return Response(page.replace('__COURSES__', courses), mimetype='text/html')


@app.route('/api/public/corporate-enquiry', methods=['POST'])
def public_corporate_enquiry():
    data = request.get_json(silent=True) or {}
    # Honeypot: real visitors never see or fill this field.
    if str(data.get('website', '')).strip():
        return jsonify({'ok': True}), 200

    def field(name, limit):
        return str(data.get(name, '') or '').strip()[:limit]

    contact_name = field('contact_name', 100)
    company      = field('company', 200)
    email        = field('email', 150).lower()
    phone        = standards.clean_phone(field('phone', 30))
    missing = [n for n, v in (('contact_name', contact_name), ('company', company),
                              ('email', email), ('phone', phone)) if not v]
    if missing:
        return jsonify({'detail': f'Missing required fields: {", ".join(missing)}'}), 400
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email):
        return jsonify({'detail': 'Please enter a valid email address.'}), 400

    try:
        pax = int(data.get('pax') or 0) or None
    except (TypeError, ValueError):
        pax = None
    if pax is not None and not (1 <= pax <= 10000):
        return jsonify({'detail': 'Number of participants must be between 1 and 10000.'}), 400

    topics = data.get('topics') or []
    if isinstance(topics, str):
        topics = [topics]
    topics = ', '.join(str(t).strip() for t in topics if str(t).strip())[:300]

    dates = data.get('dates') or []
    if isinstance(dates, str):
        dates = [dates]
    dates = [str(d)[:10] for d in dates if re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(d or ''))][:3]
    people = []
    for p in (data.get('participants') or [])[:50]:
        if isinstance(p, dict) and str(p.get('name') or '').strip():
            people.append({'name': str(p['name']).strip()[:120],
                           'department': str(p.get('department') or '').strip()[:80],
                           'level': str(p.get('level') or '').strip()[:20]})
    if pax is None and people:
        pax = len(people)
    time_re = r'\d{2}:\d{2}'

    enq = CorporateEnquiry(
        contact_name=contact_name, company=company, email=email, phone=phone,
        pax=pax, hrd_claim=field('hrd_claim', 20), topics=topics,
        location=field('location', 100), requirements=field('requirements', 4000),
        ssm=field('ssm', 40), mycoid=field('mycoid', 40), contact_role=field('contact_role', 80),
        mode=field('mode', 40), preferred_dates=','.join(dates),
        start_time=field('start_time', 5) if re.fullmatch(time_re, field('start_time', 5)) else '',
        end_time=field('end_time', 5) if re.fullmatch(time_re, field('end_time', 5)) else '',
        participants=_json_mod.dumps(people) if people else None,
    )
    db.session.add(enq)
    db.session.commit()

    e = {k: html_escape(str(v or '—')) for k, v in enq.to_dict().items()}
    try:
        send_email(
            _BUSINESS_EMAIL,
            f'New corporate enquiry — {enq.company}',
            _email_wrapper('New corporate training enquiry', f'''
                <p><strong>{e["company"]}</strong> (SSM {e["ssm"]}) · {e["contact_name"]} ({e["contact_role"]})</p>
                <p>Email: {e["email"]}<br>Phone: {e["phone"]}<br>
                Participants: {e["pax"]}<br>HRD Corp claim: {e["hrd_claim"]} · MyCoID: {e["mycoid"]}<br>
                Topics: {e["topics"]}<br>Delivery: {e["mode"]} · Location: {e["location"]}<br>
                Dates: {html_escape(", ".join(enq.to_dict()["preferred_dates"]) or "—")}
                ({e["start_time"]}–{e["end_time"]})<br>
                People: {html_escape("; ".join(f"{p['name']} ({p['department']}, {p['level']})" for p in enq.participant_list()) or "—")}</p>
                <p>{e["requirements"]}</p>
            ''')
        )
        send_email(
            enq.email,
            'We received your training enquiry — codencode.my',
            _email_wrapper('Thanks for your enquiry', f'''
                <p>Hi {e["contact_name"]},</p>
                <p>Thanks for your interest in training for <strong>{e["company"]}</strong>.
                Our team will contact you within 1 working day with a proposal.</p>
                <p>Questions? Reply to this email or WhatsApp us at +60196811628.</p>
            ''')
        )
    except Exception as exc:
        app.logger.warning('Corporate enquiry email failed: %s', exc)

    # Raise a Draft quotation in CNC Finance in the background (never blocks the form).
    if _FINANCE_URL:
        threading.Thread(target=_raise_finance_quote_bg, args=(enq.id,), daemon=True).start()

    return jsonify({'ok': True, 'id': enq.id}), 200


@app.route('/api/public/course-feedback', methods=['POST'])
def public_course_feedback():
    data = request.get_json(silent=True) or {}
    if str(data.get('website', '')).strip():   # honeypot
        return jsonify({'ok': True}), 200
    full_name = str(data.get('full_name', '') or '').strip()[:100]
    course    = str(data.get('course', '') or '').strip()[:200]
    try:
        rating = int(data.get('rating'))
    except (TypeError, ValueError):
        rating = 0
    missing = [n for n, v in (('full_name', full_name), ('course', course)) if not v]
    if missing:
        return jsonify({'detail': f'Missing required fields: {", ".join(missing)}'}), 400
    if not 1 <= rating <= 5:
        return jsonify({'detail': 'Please choose a rating from 1 to 5.'}), 400
    fb = CourseFeedback(full_name=full_name, course=course, rating=rating,
                        comments=str(data.get('comments', '') or '').strip()[:4000])
    db.session.add(fb)
    db.session.commit()
    return jsonify({'ok': True, 'id': fb.id}), 200


@app.route('/api/admin/course-feedback', methods=['GET'])
@login_required
def api_admin_course_feedback():
    if current_user.role != 'admin':
        return jsonify({'error': 'Forbidden'}), 403
    rows = CourseFeedback.query.order_by(CourseFeedback.submitted_at.desc()).all()
    return jsonify([r.to_dict() for r in rows])


@app.route('/api/admin/corporate-enquiries', methods=['GET'])
@login_required
def api_admin_corporate_enquiries():
    if current_user.role != 'admin':
        return jsonify({'error': 'Forbidden'}), 403
    rows = CorporateEnquiry.query.order_by(CorporateEnquiry.submitted_at.desc()).all()
    return jsonify([r.to_dict() for r in rows])


@app.route('/api/admin/corporate-enquiries/<int:eid>', methods=['PUT'])
@login_required
def api_admin_update_corporate_enquiry(eid):
    if current_user.role != 'admin':
        return jsonify({'error': 'Forbidden'}), 403
    enq = CorporateEnquiry.query.get_or_404(eid)
    status = (request.get_json(silent=True) or {}).get('status')
    if status not in _CORP_STATUSES:
        return jsonify({'error': f'status must be one of {", ".join(_CORP_STATUSES)}'}), 400
    enq.status = status
    db.session.commit()
    return jsonify(enq.to_dict())


# ─────────────────────────────────────────────
# AUTH
# ─────────────────────────────────────────────

# Password reset tokens are stateless (signed with SECRET_KEY, no DB column):
# a fragment of the current password_hash is baked into the payload, so the
# token stops working the moment it's used once (the hash changes) and needs
# no migration or cleanup job.
def _reset_serializer():
    return URLSafeTimedSerializer(app.config['SECRET_KEY'], salt='password-reset')


def _make_reset_token(user):
    return _reset_serializer().dumps({'uid': user.id, 'pwh': user.password_hash[:24]})


def _verify_reset_token(token, max_age=3600):
    try:
        data = _reset_serializer().loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None
    user = User.query.get(data.get('uid'))
    if not user or user.password_hash[:24] != data.get('pwh'):
        return None
    return user


@app.route('/api/auth/forgot-password', methods=['POST'])
def api_forgot_password():
    data = request.get_json(silent=True) or {}
    email = (data.get('email') or '').strip().lower()
    user = User.query.filter_by(email=email).first() if email else None
    if user:
        token = _make_reset_token(user)
        reset_url = f'https://learn.codencode.my/reset-password?token={token}'
        try:
            email_password_reset(user.name, user.email, reset_url)
        except Exception as exc:
            app.logger.warning('Password reset email failed: %s', exc)
    # Always return ok, whether or not the email exists, to avoid leaking
    # which addresses have accounts.
    return jsonify({'ok': True})


@app.route('/api/auth/reset-password', methods=['POST'])
def api_reset_password():
    data = request.get_json(silent=True) or {}
    token = data.get('token') or ''
    new_password = data.get('password') or ''
    if len(new_password) < 6:
        return jsonify({'error': 'Password must be at least 6 characters'}), 400
    user = _verify_reset_token(token)
    if not user:
        return jsonify({'error': 'This reset link is invalid or has expired'}), 400
    user.set_password(new_password)
    user.temp_password = None
    db.session.commit()
    return jsonify({'ok': True})


@app.route('/api/auth/login', methods=['POST'])
def api_login():
    data  = request.get_json()
    email = data.get('email', '').strip().lower()
    pw    = data.get('password', '')

    user = User.query.filter_by(email=email).first()
    if not user or not user.check_password(pw):
        return jsonify({'error': 'Invalid email or password'}), 401

    login_user(user, remember=False)   # session expires when browser closes
    user.last_login = datetime.utcnow()
    # A6 — log login activity
    try:
        ip = request.headers.get('X-Forwarded-For', request.remote_addr or '').split(',')[0].strip()
        db.session.add(LoginLog(user_id=user.id, ip_address=ip))
    except Exception:
        pass
    db.session.commit()
    return jsonify({'user': user.to_dict()})


@app.route('/api/auth/logout', methods=['POST'])
@login_required
def api_logout():
    logout_user()
    return jsonify({'ok': True})


@app.route('/api/auth/me')
@login_required
def api_me():
    return jsonify({'user': current_user.to_dict()})


# ─────────────────────────────────────────────
# COURSES
# ─────────────────────────────────────────────
@app.route('/health')
def health():
    return jsonify({'ok': True})


@app.route('/api/courses')
@login_required
def api_courses():
    if current_user.role == 'admin':
        courses = Course.query.order_by(Course.title).all()
    elif current_user.role == 'teacher':
        # Teachers see courses assigned directly, plus courses where they own a cohort/intake.
        from sqlalchemy import or_
        courses = Course.query.outerjoin(Cohort).filter(or_(
            Course.teacher_id == current_user.id,
            Cohort.teacher_id == current_user.id,
        )).order_by(Course.title).distinct().all()
        # ...and courses where students were assigned directly to this teacher.
        direct = (Course.query.join(Enrollment, Enrollment.course_id == Course.id)
                  .filter(Enrollment.teacher_id == current_user.id).all())
        courses = sorted({c.id: c for c in list(courses) + direct}.values(), key=lambda c: c.title or '')
        if not courses and User.query.filter_by(role='teacher').count() == 1:
            courses = Course.query.filter(Course.teacher_id.is_(None)).order_by(Course.title).all()
    else:
        courses = [e.course for e in current_user.enrollments]
    return jsonify([c.to_dict() for c in courses])


# ─────────────────────────────────────────────
# RECORDINGS
# ─────────────────────────────────────────────
@app.route('/api/courses/<int:cid>/recordings')
@login_required
def api_recordings(cid):
    if not enrolled_or_staff(cid):
        return jsonify({'error': 'Not enrolled'}), 403

    course = Course.query.get_or_404(cid)
    query = visible_recordings_query(
        cid,
        current_user.id if current_user.role == 'student' else None
    )
    if current_user.role in ('teacher', 'admin'):
        cohort_id = request.args.get('cohort_id')
        if cohort_id:
            Cohort.query.filter_by(id=int(cohort_id), course_id=cid).first_or_404()
            query = query.filter(Recording.cohort_id == int(cohort_id))
    recs = query.order_by(Recording.week, Recording.session_num).all()

    # Gate by cohort week (or course week as fallback) for students
    if current_user.role == 'student':
        visible_week = _student_week(cid)
        recs = [r for r in recs if r.week <= visible_week]
        watched_ids = {w.recording_id for w in
                       WatchLog.query.filter_by(student_id=current_user.id).all()}
        data = [r.to_dict(watched=r.id in watched_ids) for r in recs]
    else:
        data = [r.to_dict() for r in recs]

    weeks = {}
    for r in data:
        w = r['week']
        weeks.setdefault(w, []).append(r)
    current_week = _student_week(cid) if current_user.role == 'student' else course.current_session
    return jsonify({'weeks': weeks, 'current_week': current_week})


@app.route('/api/courses/<int:cid>/recordings', methods=['POST'])
@teacher_required
def api_upload_recording(cid):
    Course.query.get_or_404(cid)
    recording_url = (request.form.get('recording_url') or '').strip()
    cohort_id = request.form.get('cohort_id') or None
    if cohort_id:
        Cohort.query.filter_by(id=int(cohort_id), course_id=cid).first_or_404()
    stored = None
    original = ''
    source_type = 'upload'

    if recording_url:
        if not recording_url.startswith(('https://drive.google.com/', 'https://docs.google.com/')):
            return jsonify({'error': 'Please use a Google Drive folder or file link'}), 400
        original = recording_url
        source_type = 'link'
    else:
        try:
            stored, original = save_upload(
                request.files.get('file'), 'videos',
                app.config['ALLOWED_VIDEO'])
        except ValueError as e:
            return jsonify({'error': str(e)}), 400

    rec = Recording(
        course_id   = cid,
        cohort_id   = int(cohort_id) if cohort_id else None,
        week        = int(request.form.get('week', 1)),
        session_num = int(request.form.get('session_num', 1)),
        title       = request.form.get('title') or ('Google Drive Recording' if recording_url else original),
        description = request.form.get('description', ''),
        filename    = stored,
        recording_url = recording_url or None,
        source_type = source_type,
        duration    = request.form.get('duration', '')
    )
    db.session.add(rec)
    db.session.commit()
    return jsonify({'recording': rec.to_dict()}), 201


@app.route('/api/recordings/<int:rid>', methods=['DELETE'])
@teacher_required
def api_delete_recording(rid):
    rec = Recording.query.get_or_404(rid)
    fpath = os.path.join(app.config['UPLOAD_FOLDER'], 'videos', rec.filename or '')
    if rec.filename and os.path.exists(fpath):
        os.remove(fpath)
    db.session.delete(rec)
    db.session.commit()
    return jsonify({'ok': True})


@app.route('/api/recordings/<int:rid>/watch', methods=['POST'])
@student_required
def api_mark_watched(rid):
    rec = Recording.query.get_or_404(rid)
    if not visible_recordings_query(rec.course_id, current_user.id).filter(
        Recording.id == rid).first():
        return jsonify({'error': 'Recording not available for your class'}), 403
    exists = WatchLog.query.filter_by(
        student_id=current_user.id, recording_id=rid).first()
    if not exists:
        db.session.add(WatchLog(student_id=current_user.id, recording_id=rid))
        db.session.commit()
    return jsonify({'ok': True})


@app.route('/uploads/videos/<path:filename>')
@login_required
def serve_video(filename):
    return send_from_directory(
        os.path.join(app.config['UPLOAD_FOLDER'], 'videos'), filename)


# ─────────────────────────────────────────────
# MATERIALS
# ─────────────────────────────────────────────

def _slide_materials_for_course(course):
    title = f'{course.title or ""} {course.programme or ""}'.lower()
    has_python = 'python' in title
    has_ml = 'machine learning' in title or 'ml' in title
    has_ai_workplace = 'ai' in title and 'workplace' in title

    # AI Workplace now has its own curriculum (seeded from the workshop deck),
    # so no legacy demo decks are auto-seeded for it.
    if has_ai_workplace:
        return []
    # Python Fundamentals and Machine Learning Fundamentals both now have
    # their own real curriculum (curriculum_seed.py / seed_course_curriculum_materials),
    # so no legacy generic decks are auto-seeded for either - avoids the same
    # topics (Feature Engineering, Regression, etc.) showing twice under two
    # different session numbers.
    return []


def _ensure_slide_materials(course):
    expected = _slide_materials_for_course(course)
    if not course or not expected:
        return

    expected_by_filename = {filename: (session_num, title)
                            for session_num, title, filename in expected}
    session_file_pattern = re.compile(r'^Session_(\d+)_Student_.*\.html$')
    existing_materials = Material.query.filter_by(course_id=course.id).all()
    changed = False

    for material in existing_materials:
        if session_file_pattern.match(material.filename or '') and material.filename not in expected_by_filename:
            db.session.delete(material)
            changed = True

    existing = {
        m.filename for m in existing_materials
        if m.filename in expected_by_filename and m not in db.session.deleted
    }
    from sqlalchemy import inspect as sa_inspect
    material_cols = {c['name'] for c in sa_inspect(db.engine).get_columns('materials')}
    materials_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'materials')

    for session_num, title, filename in expected:
        if filename in existing:
            continue
        fpath = os.path.join(materials_dir, filename)
        if not os.path.exists(fpath):
            continue
        values = {
            'course_id': course.id,
            'session': 0,
            'title': title,
            'description': 'Student HTML slides',
            'filename': filename,
            'file_type': 'html',
            'file_size': human_size(fpath),
        }
        if 'is_published' in material_cols:
            values['is_published'] = True
        if 'order_index' in material_cols:
            values['order_index'] = session_num
        db.session.add(Material(**values))
        changed = True
    if changed:
        db.session.commit()


@app.route('/api/courses/<int:cid>/materials')
@login_required
def api_materials(cid):
    if not enrolled_or_staff(cid):
        return jsonify({'error': 'Not enrolled'}), 403

    course = Course.query.get_or_404(cid)
    _ensure_slide_materials(course)
    now = datetime.utcnow()
    mats = Material.query.filter_by(course_id=cid).order_by(
        Material.session, Material.order_index, Material.uploaded_at).all()

    if current_user.role == 'student':
        # Gate by cohort session progress (or course session as fallback) and publish state
        visible_week = _student_week(cid)
        mats = [m for m in mats
                if (m.session == 0 or m.session <= visible_week)
                and (m.is_published if m.is_published is not None else True)
                and (m.publish_at is None or m.publish_at <= now)]
    # teachers/admins see all materials including unpublished
    return jsonify([m.to_dict() for m in mats])


@app.route('/api/courses/<int:cid>/materials', methods=['POST'])
@teacher_required
def api_upload_material(cid):
    try:
        stored, original = save_upload(
            request.files.get('file'), 'materials',
            app.config['ALLOWED_MATERIAL'])
    except ValueError as e:
        return jsonify({'error': str(e)}), 400

    ext  = original.rsplit('.', 1)[1].lower() if '.' in original else ''
    fpath = os.path.join(app.config['UPLOAD_FOLDER'], 'materials', stored)

    mat = Material(
        course_id   = cid,
        session     = int(request.form.get('session', 0)),
        title       = request.form.get('title', original),
        description = request.form.get('description', ''),
        filename    = stored,
        file_type   = ext,
        file_size   = human_size(fpath)
    )
    db.session.add(mat)
    db.session.commit()
    return jsonify({'material': mat.to_dict()}), 201


@app.route('/api/materials/<int:mid>', methods=['DELETE'])
@teacher_required
def api_delete_material(mid):
    mat = Material.query.get_or_404(mid)
    # Clean up rows that reference this material with no cascade defined,
    # or Postgres rejects the delete with a ForeignKeyViolation (500).
    MaterialProgress.query.filter_by(material_id=mid).delete()
    LastLesson.query.filter_by(material_id=mid).delete()
    Quiz.query.filter_by(gates_material_id=mid).update({'gates_material_id': None})
    # Only remove the file from disk if no other Material row still uses it
    # (the same bundled deck can be shared across courses).
    if Material.query.filter(Material.filename == mat.filename, Material.id != mid).count() == 0:
        fpath = os.path.join(app.config['UPLOAD_FOLDER'], 'materials', mat.filename)
        if os.path.exists(fpath):
            os.remove(fpath)
    db.session.delete(mat)
    db.session.commit()
    return jsonify({'ok': True})


@app.route('/uploads/materials/<path:filename>')
@login_required
def serve_material(filename):
    # Learn-UI slide renders (learn/<deck>-<lesson>-<slide>.png). Access is
    # gated by enrolment on the LessonSlide's parent Material.
    if filename.startswith('learn/'):
        slide = LessonSlide.query.filter_by(
            image_url=f'/uploads/materials/{filename}').first()
        if not slide:
            return jsonify({'error': 'Slide not found'}), 404
        if current_user.role == 'student' and not enrolled_or_staff(slide.material.course_id):
            return jsonify({'error': 'Not enrolled'}), 403
        return send_from_directory(
            os.path.join(app.config['UPLOAD_FOLDER'], 'materials'), filename)

    mats = Material.query.filter_by(filename=filename).all()
    if not mats and filename in {item[2] for item in SLIDE_MATERIALS}:
        for course in Course.query.all():
            _ensure_slide_materials(course)
        mats = Material.query.filter_by(filename=filename).all()
    # Homework briefs are saved into materials/ too (api_create_assignment),
    # but have an Assignment row rather than a Material row.
    if not mats:
        mats = Assignment.query.filter_by(brief_file=filename).all()
    if not mats:
        return jsonify({'error': 'Material not found'}), 404
    if current_user.role == 'student':
        if not any(enrolled_or_staff(m.course_id) for m in mats):
            return jsonify({'error': 'Not enrolled'}), 403
    # Types the browser can render inline for in-app preview.
    INLINE_EXT = {'html', 'htm', 'pdf', 'png', 'jpg', 'jpeg', 'gif', 'webp',
                  'svg', 'txt', 'md', 'csv', 'json', 'py', 'ipynb'}
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    as_att = request.args.get('download') == '1' or ext not in INLINE_EXT
    return send_from_directory(
        os.path.join(app.config['UPLOAD_FOLDER'], 'materials'),
        filename, as_attachment=as_att)


@app.route('/uploads/briefs/<path:filename>')
@login_required
def serve_brief(filename):
    return send_from_directory(
        os.path.join(app.config['UPLOAD_FOLDER'], 'briefs'),
        filename, as_attachment=True)


# ─────────────────────────────────────────────
# ASSIGNMENTS
# ─────────────────────────────────────────────
@app.route('/api/courses/<int:cid>/assignments')
@login_required
def api_assignments(cid):
    if not enrolled_or_staff(cid):
        return jsonify({'error': 'Not enrolled'}), 403

    course = Course.query.get_or_404(cid)
    assignments = Assignment.query.filter_by(course_id=cid).order_by(
        Assignment.session).all()

    # Gate by cohort session progress (or course session as fallback) for students
    if current_user.role == 'student':
        visible_week = _student_week(cid)
        assignments = [a for a in assignments if a.session <= visible_week]
        result = []
        for a in assignments:
            sub = Submission.query.filter_by(
                assignment_id=a.id, student_id=current_user.id).first()
            result.append(a.to_dict(submission=sub))
    else:
        result = [a.to_dict() for a in assignments]

    return jsonify(result)


@app.route('/api/courses/<int:cid>/assignments', methods=['POST'])
@teacher_required
def api_create_assignment(cid):
    brief_file = None
    if 'file' in request.files and request.files['file'].filename:
        try:
            stored, _ = save_upload(request.files['file'], 'materials',
                                    app.config['ALLOWED_MATERIAL'])
            brief_file = stored
        except ValueError as e:
            return jsonify({'error': str(e)}), 400

    due_str = request.form.get('due_date')
    due_date = None
    if due_str:
        for fmt in ('%Y-%m-%dT%H:%M', '%Y-%m-%d'):
            try:
                due_date = datetime.strptime(due_str, fmt)
                break
            except ValueError:
                continue

    a = Assignment(
        course_id   = cid,
        session     = int(request.form.get('session', 1)),
        title       = request.form.get('title', 'Untitled Assignment'),
        description = request.form.get('description', ''),
        due_date    = due_date,
        max_points  = int(request.form.get('max_points', 100)),
        brief_file  = brief_file
    )
    db.session.add(a)
    db.session.commit()
    return jsonify({'assignment': a.to_dict()}), 201


@app.route('/api/assignments/<int:aid>', methods=['DELETE'])
@teacher_required
def api_delete_assignment(aid):
    """Delete an assignment together with its submissions (scores, feedback)
    and the uploaded files. Previously this crashed with a 500 whenever any
    student had submitted, because the submissions could not be orphaned."""
    a = Assignment.query.get_or_404(aid)
    subs = Submission.query.filter_by(assignment_id=aid).all()
    filenames = {sub.filename for sub in subs if sub.filename}
    for sub in subs:
        db.session.delete(sub)
    db.session.delete(a)
    db.session.commit()

    # Files go only after the database change succeeded, and never a file that
    # another submission still points at (older uploads could share a name).
    folder = os.path.join(app.config['UPLOAD_FOLDER'], 'submissions')
    for fn in filenames:
        if Submission.query.filter_by(filename=fn).first():
            continue
        path = os.path.join(folder, os.path.basename(fn))
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            app.logger.warning('Could not remove submission file %s', path)
    return jsonify({'ok': True, 'submissions_deleted': len(subs)})


# ─────────────────────────────────────────────
# SUBMISSIONS
# ─────────────────────────────────────────────
@app.route('/api/assignments/<int:aid>/submit', methods=['POST'])
@student_required
def api_submit(aid):
    existing = Submission.query.filter_by(
        assignment_id=aid, student_id=current_user.id).first()

    try:
        file = request.files.get('file')
        if not file or file.filename == '':
            return jsonify({'error': 'No file provided'}), 400
        ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
        if ext not in app.config['ALLOWED_SUBMISSION']:
            return jsonify({'error': f'File type not allowed'}), 400
        assignment = Assignment.query.get_or_404(aid)
        safe_title  = re.sub(r'[^a-z0-9]+', '', assignment.title.lower()) or 'assignment'
        safe_name   = re.sub(r'[^a-z0-9]+', '', current_user.name.lower()) or 'student'
        # The student id makes the name unique: two students with the same
        # (or non-Latin, so blank once sanitised) name must never overwrite
        # each other's file.
        stored = f"{safe_title}_{safe_name}_{current_user.id}.{ext}"
        dest = os.path.join(app.config['UPLOAD_FOLDER'], 'submissions')
        os.makedirs(dest, exist_ok=True)
        file.save(os.path.join(dest, stored))
        original = file.filename
    except Exception as e:
        return jsonify({'error': str(e)}), 400

    if existing:
        old = os.path.join(app.config['UPLOAD_FOLDER'], 'submissions', existing.filename)
        # Only delete the previous upload if it is a different file - when a
        # student resubmits the same file type the name is identical, and
        # removing it here would delete the file that was just saved.
        if existing.filename != stored and os.path.exists(old):
            os.remove(old)
        existing.filename     = stored
        existing.notes        = request.form.get('notes', '')
        existing.submitted_at = datetime.utcnow()
        existing.score        = None
        existing.feedback     = None
        existing.graded_at    = None
        db.session.commit()
        return jsonify({'submission': existing.to_dict()})

    sub = Submission(
        assignment_id = aid,
        student_id    = current_user.id,
        filename      = stored,
        notes         = request.form.get('notes', '')
    )
    db.session.add(sub)
    db.session.commit()
    return jsonify({'submission': sub.to_dict()}), 201


@app.route('/api/assignments/<int:aid>/submissions')
@teacher_required
def api_submissions(aid):
    subs = Submission.query.filter_by(assignment_id=aid).order_by(
        Submission.submitted_at).all()
    return jsonify([s.to_dict() for s in subs])


@app.route('/api/submissions/<int:sid>/grade', methods=['POST'])
@teacher_required
def api_grade(sid):
    sub = Submission.query.get_or_404(sid)
    data = request.get_json()
    score = data.get('score')
    if score is None or not (0 <= int(score) <= sub.assignment.max_points):
        return jsonify({'error': 'Invalid score'}), 400
    sub.score     = int(score)
    sub.feedback  = data.get('feedback', '')
    sub.graded_at = datetime.utcnow()
    db.session.commit()
    # notify student by email
    student = sub.student
    if student and student.email:
        email_assignment_graded(
            student.name, student.email,
            sub.assignment.title if sub.assignment else 'Assignment',
            sub.score, sub.feedback
        )
    return jsonify({'submission': sub.to_dict()})


@app.route('/uploads/submissions/<path:filename>')
@login_required
def serve_submission(filename):
    if current_user.role == 'student':
        sub = Submission.query.filter_by(
            filename=filename, student_id=current_user.id).first()
        if not sub:
            return jsonify({'error': 'Forbidden'}), 403
    return send_from_directory(
        os.path.join(app.config['UPLOAD_FOLDER'], 'submissions'),
        filename, as_attachment=True)


# ─────────────────────────────────────────────
# DASHBOARD stats
# ─────────────────────────────────────────────
@app.route('/api/courses/<int:cid>/dashboard')
@login_required
def api_dashboard(cid):
    if not enrolled_or_staff(cid):
        return jsonify({'error': 'Not enrolled'}), 403

    total_recordings  = Recording.query.filter_by(course_id=cid).count()
    total_materials   = Material.query.filter_by(course_id=cid).count()
    total_assignments = Assignment.query.filter_by(course_id=cid).count()

    if current_user.role == 'student':
        total_recordings = visible_recordings_query(cid, current_user.id).count()
        watched = WatchLog.query.join(Recording).filter(
            Recording.course_id == cid,
            recording_visible_to_student_filter(cid, current_user.id),
            WatchLog.student_id == current_user.id).count()
        subs = Submission.query.join(Assignment).filter(
            Assignment.course_id == cid,
            Submission.student_id == current_user.id).all()
        graded  = [s for s in subs if s.score is not None]
        avg     = round(sum(s.score for s in graded) / len(graded), 1) if graded else None
        pending = total_assignments - len(subs)

        # Build recent activity feed
        activity = []
        recent_recordings = (visible_recordings_query(cid, current_user.id)
            .order_by(Recording.uploaded_at.desc()).limit(3).all())
        for r in recent_recordings:
            activity.append({'type': 'cyan', 'kind': 'video', 'title': r.title,
                             'date': r.uploaded_at.isoformat() if r.uploaded_at else None,
                             'time': to_myt(r.uploaded_at).strftime('%b %d, %Y') if r.uploaded_at else ''})
        recent_materials = (Material.query.filter_by(course_id=cid)
            .order_by(Material.uploaded_at.desc()).limit(2).all())
        for m in recent_materials:
            activity.append({'type': 'purple', 'kind': 'material', 'title': m.title,
                             'date': m.uploaded_at.isoformat() if m.uploaded_at else None,
                             'time': to_myt(m.uploaded_at).strftime('%b %d, %Y') if m.uploaded_at else ''})
        for s in sorted(graded, key=lambda x: x.graded_at or x.submitted_at, reverse=True)[:3]:
            _dt = s.graded_at or s.submitted_at
            activity.append({'type': 'green', 'kind': 'graded', 'title': s.assignment.title,
                             'score': s.score, 'max': s.assignment.max_points,
                             'date': _dt.isoformat() if _dt else None,
                             'time': to_myt(_dt).strftime('%b %d, %Y') if _dt else ''})
        activity.sort(key=lambda x: x['date'] or '', reverse=True)

        course = Course.query.get(cid)
        return jsonify({
            'videos_watched': watched,
            'total_recordings': total_recordings,
            'assignments_pending': max(pending, 0),
            'total_assignments': total_assignments,
            'assignments_submitted': len(subs),
            'avg_grade': avg,
            'submissions_graded': len(graded),
            'recent_activity': activity[:5],
            'programme': course.programme or course.title or '',
            'current_week': _student_week(cid),
            'weeks': course.total_sessions,
        })
    else:
        enrolled_count = Enrollment.query.filter_by(course_id=cid).count()
        ungraded = Submission.query.join(Assignment).filter(
            Assignment.course_id == cid,
            Submission.score == None).count()

        enrollments = Enrollment.query.filter_by(course_id=cid).all()
        student_progress = []
        for e in enrollments:
            s = e.student
            visible_total_recordings = visible_recordings_query(cid, s.id).count()
            watched = WatchLog.query.join(Recording).filter(
                Recording.course_id == cid,
                recording_visible_to_student_filter(cid, s.id),
                WatchLog.student_id == s.id).count()
            subs   = Submission.query.join(Assignment).filter(
                Assignment.course_id == cid,
                Submission.student_id == s.id).all()
            graded = [x for x in subs if x.score is not None]
            avg    = round(sum(x.score for x in graded) / len(graded), 1) if graded else None
            pct    = round((watched / visible_total_recordings * 100)) if visible_total_recordings else 0
            student_progress.append({
                'id': s.id, 'name': s.name, 'email': s.email,
                'initials': s.initials(),
                'videos_watched': watched, 'total_recordings': visible_total_recordings,
                'submissions': len(subs), 'total_assignments': total_assignments,
                'avg_grade': avg, 'progress_pct': pct
            })

        recent_subs = (Submission.query
            .join(Assignment).filter(Assignment.course_id == cid)
            .filter(Submission.score == None)
            .order_by(Submission.submitted_at.desc())
            .limit(5).all())

        course = Course.query.get(cid)
        return jsonify({
            'enrolled_students': enrolled_count,
            'ungraded_submissions': ungraded,
            'total_recordings': total_recordings,
            'total_materials': total_materials,
            'student_progress': student_progress,
            'recent_ungraded': [s.to_dict() for s in recent_subs],
            'programme': course.programme or course.title or '',
            'start_date': course.start_date.strftime('%b %d, %Y') if course.start_date else '',
        })


# ═════════════════════════════════════════════
# ADMIN API
# ═════════════════════════════════════════════

# ── Students ──────────────────────────────────
def _admin_student_payload(student):
    d = student.to_dict()
    d['enrollments'] = [e.to_dict() for e in student.enrollments]
    workshop_attendances = WorkshopAttendee.query.filter_by(client_id=student.id) \
        .join(WorkshopRun, WorkshopAttendee.run_id == WorkshopRun.id) \
        .order_by(WorkshopRun.start_datetime.desc()) \
        .all()
    d['workshop_attendances'] = []
    for att in workshop_attendances:
        run = att.run
        workshop = run.workshop if run else None
        d['workshop_attendances'].append({
            'id': att.id,
            'run_id': att.run_id,
            'workshop_title': workshop.title if workshop else '',
            'start_display': run.start_datetime.strftime('%a, %d %b %Y · %I:%M %p') if run and run.start_datetime else '',
            'venue': (run.venue or '') if run else '',
            'attended': bool(att.attended),
            'payment_status': att.payment_status or 'pending',
            'payment_amount': att.payment_amount,
            'payment_method': att.payment_method or '',
            'paid_at': to_myt(att.paid_at).strftime('%b %d, %Y') if att.paid_at else None,
            'document_number': att.document_number,
        })
    return d


_BAD_PHONE = 'Enter a valid phone number, for example 012-3456789. Add the country code if it is not Malaysian.'


@app.route('/api/admin/students', methods=['GET', 'POST'])
@admin_required
def admin_students():
    if request.method == 'GET':
        student_ids = {uid for (uid,) in User.query.filter_by(role='student').with_entities(User.id).all()}
        student_ids.update(
            uid for (uid,) in WorkshopAttendee.query.with_entities(WorkshopAttendee.client_id).distinct().all()
        )
        students = User.query.filter(User.id.in_(student_ids)).order_by(User.name).all() if student_ids else []
        return jsonify([_admin_student_payload(s) for s in students])
    # POST
    data = request.get_json()
    email = data.get('email', '').strip().lower()
    if not email or not data.get('name'):
        return jsonify({'error': 'name and email are required'}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({'error': 'Email already exists'}), 409
    phone = standards.normalize_phone(data.get('phone'))
    if not phone:
        return jsonify({'error': _BAD_PHONE}), 400
    u = User(
        name          = standards.tidy_name(data['name']),
        email         = email,
        role          = 'student',
        phone         = phone,
        ic_number     = data.get('ic_number', '').strip(),
        language_pref = data.get('language_pref', 'en'),
        bill_company_name = data.get('bill_company_name', '').strip(),
        bill_business_reg_number = data.get('bill_business_reg_number', '').strip(),
        bill_sst_number = data.get('bill_sst_number', '').strip(),
        bill_company_address = data.get('bill_company_address', '').strip(),
    )
    plain_pw = data.get('password') or _DEFAULT_STUDENT_PASSWORD
    u.set_password(plain_pw)
    u.temp_password = plain_pw
    db.session.add(u)
    db.session.commit()
    return jsonify({'student': _admin_student_payload(u)}), 201


def _tidy_report():
    """What the one-time tidy-up would change, and what only a person can fix."""
    students = User.query.filter_by(role='student').order_by(User.name).all()
    changes, attention = [], []
    by_name, by_phone = {}, {}
    for s in students:
        by_name.setdefault(standards.tidy_name(s.name).lower(), []).append(s)
        if standards.normalize_phone(s.phone):
            by_phone.setdefault(standards.normalize_phone(s.phone), []).append(s)
    for s in students:
        for field, new in (('name', standards.tidy_name(s.name)), ('phone', standards.clean_phone(s.phone))):
            old = getattr(s, field) or ''
            if new != old:
                changes.append({'student_id': s.id, 'name': s.name, 'field': field, 'from': old, 'to': new})
        phone = standards.normalize_phone(s.phone)
        same_name = [o for o in by_name[standards.tidy_name(s.name).lower()] if o.id != s.id]
        same_phone = [o for o in by_phone.get(phone, []) if o.id != s.id]
        for problem in filter(None, (
                'No phone number' if not (s.phone or '').strip() else '' if phone else f'Phone not recognised: {s.phone}',
                'Placeholder email' if s.email.endswith('.invalid') or 'noemail' in s.email else '',
                f'Same name as {same_name[0].email}' if same_name else '',
                f'Same phone as {same_phone[0].name}' if same_phone else '')):
            attention.append({'student_id': s.id, 'name': s.name, 'email': s.email, 'problem': problem})
    return {'changes': changes, 'attention': attention}


@app.route('/api/admin/students/tidy', methods=['GET', 'POST'])
@admin_required
def api_admin_students_tidy():
    """GET previews. POST applies only the previewed changes sent back, and only
    where the record still holds the value that was shown."""
    if request.method == 'GET':
        return jsonify(_tidy_report())
    wanted = {(c.get('student_id'), c.get('field'), c.get('from'), c.get('to'))
              for c in (request.get_json(silent=True) or {}).get('changes') or [] if isinstance(c, dict)}
    applied = 0
    for c in _tidy_report()['changes']:
        if (c['student_id'], c['field'], c['from'], c['to']) in wanted:
            setattr(db.session.get(User, c['student_id']), c['field'], c['to'])
            applied += 1
    db.session.commit()
    return jsonify({'applied': applied, 'skipped': len(wanted) - applied, **_tidy_report()})


def _delete_student_records(s):
    """Delete everything that belongs to a student. Postgres refuses to delete the
    account while any of it remains. Does not commit. Returns the uploaded files
    to remove afterwards, as (folder, filename)."""
    uid = s.id
    files = {('submissions', sub.filename) for sub in Submission.query.filter_by(student_id=uid) if sub.filename}
    if s.avatar_filename:
        files.add(('avatars', s.avatar_filename))

    membership_rewards.delete_for_user(uid)
    membership.delete_for_user(uid)
    # One at a time, so their answers, replies and upvotes go with them.
    for row in (QuizAttempt.query.filter_by(student_id=uid).all()
                + DiscussionPost.query.filter_by(author_id=uid).all()):
        db.session.delete(row)
    db.session.flush()
    # Workshop ratings stay, without the link to the person.
    attendee_ids = [a.id for a in WorkshopAttendee.query.filter_by(client_id=uid)]
    WorkshopFeedback.query.filter(WorkshopFeedback.attendee_id.in_(attendee_ids)).update(
        {'attendee_id': None}, synchronize_session=False)
    for column in (DiscussionReply.author_id, PostUpvote.user_id, WatchLog.student_id, Submission.student_id,
                   Attendance.student_id, SessionParticipant.student_id, Notification.user_id, LoginLog.user_id,
                   Certificate.student_id, LastLesson.student_id, MaterialProgress.student_id,
                   WorkshopAttendee.client_id, Enrollment.student_id):
        column.class_.query.filter(column == uid).delete(synchronize_session=False)
    db.session.expire_all()
    return files


def _remove_student_files(files):
    """Only after the database change succeeded, and never a file that another
    submission still points at (older uploads could share a name)."""
    for folder, name in files:
        if folder == 'submissions' and Submission.query.filter_by(filename=name).first():
            continue
        path = os.path.join(app.config['UPLOAD_FOLDER'], folder, os.path.basename(name))
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            app.logger.warning('Could not remove %s file of a deleted student', folder)


@app.route('/api/admin/students/<int:uid>', methods=['GET', 'PUT', 'DELETE'])
@admin_required
def admin_student_detail(uid):
    s = User.query.get_or_404(uid)

    if request.method == 'GET':
        return jsonify(_admin_student_payload(s))

    if request.method == 'DELETE':
        if s.role != 'student':
            return jsonify({'error': 'Only student accounts can be deleted here'}), 403
        files = _delete_student_records(s)
        db.session.delete(s)
        db.session.commit()
        _remove_student_files(files)
        return jsonify({'ok': True})

    # PUT
    data = request.get_json()
    if 'name'          in data: s.name          = data['name'].strip()
    # An old number in another style doesn't block other edits; a new one is checked.
    if 'phone' in data and data['phone'].strip() != (s.phone or ''):
        if data['phone'].strip() and not standards.normalize_phone(data['phone']):
            return jsonify({'error': _BAD_PHONE}), 400
        s.phone = standards.clean_phone(data['phone'])
    if 'ic_number'     in data: s.ic_number     = data['ic_number'].strip()
    if 'language_pref' in data: s.language_pref = data['language_pref']
    if 'bill_company_name' in data: s.bill_company_name = data['bill_company_name'].strip()
    if 'bill_business_reg_number' in data: s.bill_business_reg_number = data['bill_business_reg_number'].strip()
    if 'bill_sst_number' in data: s.bill_sst_number = data['bill_sst_number'].strip()
    if 'bill_company_address' in data: s.bill_company_address = data['bill_company_address'].strip()
    if 'email'         in data:
        new_email = data['email'].strip().lower()
        existing  = User.query.filter_by(email=new_email).first()
        if existing and existing.id != uid:
            return jsonify({'error': 'Email already in use'}), 409
        s.email = new_email
    if 'password' in data and data['password']:
        s.set_password(data['password'])
        s.temp_password = data['password']
    db.session.commit()
    return jsonify({'student': s.to_dict()})


# ── Enrollments ───────────────────────────────
@app.route('/api/admin/students/<int:uid>/enroll', methods=['POST'])
@admin_required
def admin_enroll_student(uid):
    data      = request.get_json()
    course_id = data.get('course_id')
    if not course_id:
        return jsonify({'error': 'course_id required'}), 400

    existing = Enrollment.query.filter_by(student_id=uid, course_id=course_id).first()
    if existing:
        return jsonify({'error': 'Already enrolled'}), 409

    enrolled_at = datetime.utcnow()
    if data.get('enrolled_at'):
        try:
            enrolled_at = datetime.strptime(data['enrolled_at'], '%Y-%m-%d')
        except ValueError:
            return jsonify({'error': 'enrolled_at must be YYYY-MM-DD'}), 400

    e = Enrollment(
        student_id      = uid,
        course_id       = course_id,
        enrolled_at     = enrolled_at,
        payment_status  = data.get('payment_status', 'pending'),
        payment_remarks = data.get('payment_remarks', ''),
        class_timing    = data.get('class_timing', ''),
        class_format    = data.get('class_format', ''),
        cohort_id       = data.get('cohort_id') or None,
        teacher_id      = data.get('teacher_id') or None
    )
    db.session.add(e)
    db.session.commit()
    _send_cohort_schedule(e)
    return jsonify({'enrollment': e.to_dict()}), 201


def _send_cohort_schedule(e):
    """Assigning a course is the real "enrolment confirmed" moment in this
    system - once a Class/cohort is picked, generate its recurring Zoom link
    (idempotent, first student to be assigned creates it) and email the
    student their full class-by-class schedule."""
    if not e.cohort_id:
        return
    cohort = Cohort.query.get(e.cohort_id)
    student = User.query.get(e.student_id)
    if cohort and student:
        try:
            zoom_link = ensure_cohort_zoom_link(cohort, cohort.course)
            email_class_schedule(student, cohort.course, cohort, zoom_link)
        except Exception as exc:
            app.logger.warning('Class schedule email failed for enrollment %s: %s', e.id, exc)
    # Put the Class's upcoming sessions on Google Calendar with the student and
    # teacher invited (background: many API calls; never blocks the admin).
    if gcal.enabled():
        threading.Thread(target=_sync_calendar_bg, args=(e.id,), daemon=True).start()


def _sync_calendar_bg(enrollment_id):
    with app.app_context():
        enr = Enrollment.query.get(enrollment_id)
        if enr:
            note = gcal.sync_enrollment(enr, db=db, models=_models, build_timetable=_build_timetable)
            app.logger.info('Enrollment %s %s', enrollment_id, note)


@app.route('/api/enrollments/<int:eid>/enrolled-date', methods=['PUT'])
@teacher_required
def api_set_enrollment_date(eid):
    """Correct an enrollment's start date - this is the baseline the
    auto-computed 'current week' counts from for students without a
    manual week override or a cohort."""
    enr = Enrollment.query.get_or_404(eid)
    if not teacher_can_manage_course(enr.course_id):
        return jsonify({'error': 'Forbidden'}), 403
    scope = teacher_student_scope(enr.course_id)
    if scope is not None and enr.student_id not in scope:
        return jsonify({'error': 'Forbidden'}), 403
    data = request.get_json()
    if not data.get('enrolled_at'):
        return jsonify({'error': 'enrolled_at required'}), 400
    try:
        enr.enrolled_at = datetime.strptime(data['enrolled_at'], '%Y-%m-%d')
    except ValueError:
        return jsonify({'error': 'enrolled_at must be YYYY-MM-DD'}), 400
    db.session.commit()
    return jsonify({'enrollment': enr.to_dict()})


@app.route('/api/integrations/finance/enroll', methods=['POST'])
def finance_enroll():
    """One-way sync target for CNC Finance: when an invoice there is marked
    Paid/Deposit, it posts here to create the student account (if new) and
    enroll them in whichever courses match the invoice's line items.
    Enrollment date/timing/class format are deliberately left blank -
    Finance doesn't know the real class schedule, so those get filled in
    manually here afterwards."""
    if not _FINANCE_SYNC_SECRET or not hmac.compare_digest(
            (request.headers.get('X-Finance-Secret') or '').strip(), _FINANCE_SYNC_SECRET):
        return jsonify({'error': 'Forbidden'}), 403

    data  = request.get_json() or {}
    name  = (data.get('name') or '').strip()
    email = (data.get('email') or '').strip().lower()
    if not name or not email:
        return jsonify({'error': 'name and email required'}), 400

    user = User.query.filter_by(email=email).first()
    account_created = False
    if not user:
        plain_pw = _DEFAULT_STUDENT_PASSWORD
        user = User(
            name=standards.tidy_name(name), email=email, role='student',
            phone=standards.clean_phone(data.get('phone')),
            language_pref='en',
        )
        user.set_password(plain_pw)
        user.temp_password = plain_pw
        db.session.add(user)
        db.session.commit()
        account_created = True
    else:
        phone = standards.clean_phone(data.get('phone'))
        if phone and not user.phone:
            user.phone = phone
            db.session.commit()

    payment_status = 'paid' if data.get('payment_status') == 'paid' else 'pending'
    matched, unmatched = [], []
    for item in (data.get('items') or []):
        title = (item.get('title') or '').strip()
        if not title:
            continue
        course = Course.query.filter(Course.title.ilike(f"%{title}%")).first()
        if not course:
            course = next(
                (c for c in Course.query.all()
                 if c.title.lower() in title.lower() or title.lower() in c.title.lower()),
                None
            )
        if not course:
            unmatched.append({'title': title})
            continue
        existing = Enrollment.query.filter_by(student_id=user.id, course_id=course.id).first()
        if existing:
            matched.append({'title': title, 'course_id': course.id, 'already_enrolled': True})
            continue
        enr = Enrollment(
            student_id=user.id, course_id=course.id,
            class_timing='', class_format='',
            payment_status=payment_status,
        )
        db.session.add(enr)
        db.session.commit()
        # Enrollment.enrolled_at has a Python-side default (datetime.utcnow)
        # that fires even when None is passed explicitly, since the ORM
        # can't tell "explicitly blank" apart from "never set" - force it
        # to NULL directly so it's actually left blank as intended.
        db.session.execute(text('UPDATE enrollments SET enrolled_at = NULL WHERE id = :id'), {'id': enr.id})
        db.session.commit()
        matched.append({'title': title, 'course_id': course.id})

    if account_created:
        email_welcome(user.name, user.email, matched[0]['title'] if matched else 'codencode.my', plain_pw)

    # A paid invoice that came from a registration closes that registration too.
    if matched:
        for reg in Registration.query.filter_by(email=email, status='new').all():
            reg.status = 'enrolled'
            reg.user_id = user.id
        db.session.commit()

    return jsonify({'matched': matched, 'unmatched': unmatched, 'account_created': account_created})


@app.route('/api/admin/enrollments/<int:eid>', methods=['PUT', 'DELETE'])
@admin_required
def admin_unenroll(eid):
    e = Enrollment.query.get_or_404(eid)
    if request.method == 'PUT':
        # Change the directly-assigned teacher on an existing enrolment (it could
        # previously only be set when the student was first enrolled). null =
        # no direct teacher, i.e. fall back to the class/course teacher.
        data = request.get_json(silent=True) or {}
        if 'teacher_id' not in data:
            return jsonify({'error': 'teacher_id required (use null to clear)'}), 400
        tid = data['teacher_id']
        if tid in (None, ''):
            e.teacher_id = None
        else:
            try:
                tid = int(tid)
            except (TypeError, ValueError):
                return jsonify({'error': 'teacher_id must be a number or null'}), 400
            teacher = User.query.get(tid)
            if not teacher or teacher.role not in ('teacher', 'admin'):
                return jsonify({'error': 'Teacher not found'}), 404
            e.teacher_id = teacher.id
        db.session.commit()
        return jsonify({'enrollment': e.to_dict()})
    db.session.delete(e)
    db.session.commit()
    return jsonify({'ok': True})


@app.route('/api/admin/email-diagnostics')
@admin_required
def admin_email_diagnostics():
    """Report exactly why an email send is failing, without needing server log access."""
    to = request.args.get('to')
    info = {
        'brevo_api_key_present': bool(_BREVO_API_KEY),
        'brevo_api_key_length':  len(_BREVO_API_KEY) if _BREVO_API_KEY else 0,
        'email_from':            _EMAIL_FROM,
    }
    if not to:
        info['note'] = 'Pass ?to=someone@example.com to send a real test email and see the result.'
        return jsonify(info)
    if not _BREVO_API_KEY:
        info['sent'] = False
        info['error'] = 'BREVO_API_KEY is not set in this environment.'
        return jsonify(info)
    try:
        payload = _json_mod.dumps({
            'sender':      {'name': _BUSINESS_NAME, 'email': _EMAIL_FROM},
            'to':          [{'email': to}],
            'subject':     'codencode.my — test email',
            'htmlContent': '<p>This is a diagnostic test email from the LMS.</p>',
        }).encode('utf-8')
        req = urllib.request.Request(
            'https://api.brevo.com/v3/smtp/email',
            data    = payload,
            headers = {
                'api-key':      _BREVO_API_KEY,
                'Content-Type': 'application/json',
                'Accept':       'application/json',
            },
            method = 'POST'
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode('utf-8', 'replace')
        info['sent'] = True
        info['brevo_response'] = body
    except Exception as exc:
        info['sent'] = False
        info['error'] = _brevo_error_detail(exc)
    return jsonify(info)


# ── Teachers ──────────────────────────────────
@app.route('/api/admin/teachers', methods=['GET', 'POST'])
@admin_required
def admin_teachers():
    if request.method == 'GET':
        teachers = User.query.filter_by(role='teacher').order_by(User.name).all()
        return jsonify([t.to_dict() for t in teachers])
    # POST
    data  = request.get_json()
    email = data.get('email', '').strip().lower()
    if not email or not data.get('name'):
        return jsonify({'error': 'name and email are required'}), 400
    if User.query.filter_by(email=email).first():
        return jsonify({'error': 'Email already exists'}), 409
    t = User(
        name          = data['name'].strip(),
        email         = email,
        role          = 'teacher',
        phone         = data.get('phone', '').strip(),
        ic_number     = data.get('ic_number', '').strip(),
        language_pref = data.get('language_pref', 'en'),
    )
    plain_pw = data.get('password') or 'codencode123'
    t.set_password(plain_pw)
    t.temp_password = plain_pw
    for field in ('title', 'bio', 'education', 'experience',
                  'specializations', 'website', 'linkedin'):
        if field in data:
            setattr(t, field, (data[field] or '').strip())
    db.session.add(t)
    db.session.commit()
    return jsonify({'teacher': t.to_dict()}), 201


@app.route('/api/admin/teachers/<int:uid>', methods=['PUT', 'DELETE'])
@admin_required
def admin_teacher_detail(uid):
    t = User.query.get_or_404(uid)
    if request.method == 'DELETE':
        db.session.delete(t)
        db.session.commit()
        return jsonify({'ok': True})
    # PUT
    data = request.get_json()
    if 'name'          in data: t.name          = data['name'].strip()
    if 'phone'         in data: t.phone         = data['phone'].strip()
    if 'ic_number'     in data: t.ic_number     = data['ic_number'].strip()
    if 'language_pref' in data: t.language_pref = data['language_pref']
    if 'email'         in data:
        new_email = data['email'].strip().lower()
        existing  = User.query.filter_by(email=new_email).first()
        if existing and existing.id != uid:
            return jsonify({'error': 'Email already in use'}), 409
        t.email = new_email
    if 'password' in data and data['password']:
        t.set_password(data['password'])
        t.temp_password = data['password']
    for field in ('title', 'bio', 'education', 'experience',
                  'specializations', 'website', 'linkedin'):
        if field in data:
            setattr(t, field, (data[field] or '').strip())
    db.session.commit()
    return jsonify({'teacher': t.to_dict()})


# ── Teacher self-service profile ───────────────────────────────
@app.route('/api/teacher/profile', methods=['GET', 'PUT'])
@teacher_required
def teacher_profile():
    if request.method == 'GET':
        return jsonify({'profile': current_user.to_dict()})
    # PUT
    data = request.get_json()
    u = current_user
    for field in ('title', 'bio', 'education', 'experience',
                  'specializations', 'website', 'linkedin'):
        if field in data:
            setattr(u, field, (data[field] or '').strip())
    db.session.commit()
    return jsonify({'profile': u.to_dict()})


@app.route('/api/teacher/profile/avatar', methods=['POST'])
@teacher_required
def teacher_upload_avatar():
    """Upload a profile photo for the logged-in teacher."""
    f = request.files.get('file')
    if not f or f.filename == '':
        return jsonify({'error': 'No file'}), 400
    allowed_img = {'jpg', 'jpeg', 'png', 'webp', 'gif'}
    if not allowed(f.filename, allowed_img):
        return jsonify({'error': 'Image files only (jpg, png, webp, gif)'}), 400
    stored, _ = save_upload(f, 'avatars', allowed_img)
    current_user.avatar_filename = stored
    db.session.commit()
    return jsonify({'avatar_filename': stored})


@app.route('/api/courses/<int:cid>/teacher-profile', methods=['GET'])
@login_required
def course_teacher_profile(cid):
    """Return the assigned teacher's profile for a course.
    Accessible by enrolled students and staff."""
    c = Course.query.get_or_404(cid)
    if not enrolled_or_staff(cid):
        return jsonify({'error': 'Not enrolled'}), 403
    if not c.teacher:
        return jsonify({'teacher': None})
    return jsonify({'teacher': c.teacher.to_dict()})


# ── Courses ───────────────────────────────────
@app.route('/api/admin/courses', methods=['GET', 'POST'])
@admin_required
def admin_courses():
    if request.method == 'GET':
        courses = Course.query.order_by(Course.title).all()
        result  = []
        for c in courses:
            d = c.to_dict()
            d['enrolled_count'] = Enrollment.query.filter_by(course_id=c.id).count()
            result.append(d)
        return jsonify(result)
    # POST
    data = request.get_json()
    if not data.get('title'):
        return jsonify({'error': 'title is required'}), 400
    seat_cap_val = data.get('seat_cap')
    tid = data.get('teacher_id')
    c = Course(
        title           = data['title'].strip(),
        description     = data.get('description', ''),
        total_sessions  = int(data.get('total_sessions', 6)),
        current_session = 1,
        start_date   = datetime.strptime(data['start_date'], '%Y-%m-%d').date() if data.get('start_date') else None,
        programme    = data.get('programme', '').strip(),
        language     = data.get('language', 'en'),
        seat_cap     = int(seat_cap_val) if seat_cap_val else None,
        teacher_id   = int(tid) if tid else None,
        hrdc_claimable = bool(data.get('hrdc_claimable')),
        hrdc_scheme    = (data.get('hrdc_scheme') or '').strip() or None,
        hrdc_course_code = (data.get('hrdc_course_code') or '').strip() or None,
        hrdc_cost_per_pax = (data.get('hrdc_cost_per_pax') or '').strip() or None,
    )
    db.session.add(c)
    db.session.commit()
    return jsonify({'course': c.to_dict()}), 201


# ── Cohort routes ─────────────────────────────────────────────
@app.route('/api/courses/<int:cid>/cohorts', methods=['GET', 'POST'])
@login_required
def api_cohorts(cid):
    if request.method == 'GET':
        cohorts = Cohort.query.filter_by(course_id=cid).order_by(Cohort.start_date).all()
        return jsonify([c.to_dict() for c in cohorts])
    # POST — admin only
    if current_user.role != 'admin':
        return jsonify({'error': 'Admins only'}), 403
    Course.query.get_or_404(cid)
    data = request.get_json()
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'error': 'name required'}), 400
    sd = None
    if data.get('start_date'):
        sd = datetime.strptime(data['start_date'], '%Y-%m-%d').date()
    ed = None
    if data.get('end_date'):
        ed = datetime.strptime(data['end_date'], '%Y-%m-%d').date()
    tid = data.get('teacher_id')
    c = Cohort(course_id=cid, name=name, start_date=sd, end_date=ed, current_session=1,
               teacher_id=int(tid) if tid else None)
    db.session.add(c)
    db.session.commit()
    return jsonify({'cohort': c.to_dict()}), 201

@app.route('/api/admin/cohorts/<int:cohort_id>/session', methods=['PUT'])
@admin_required
def admin_set_cohort_session(cohort_id):
    cohort  = Cohort.query.get_or_404(cohort_id)
    course  = cohort.course
    data    = request.get_json()
    session_num = int(data.get('current_session', cohort.current_session))
    session_num = max(1, min(session_num, course.total_sessions))
    cohort.current_session = session_num
    db.session.commit()
    return jsonify({'cohort': cohort.to_dict()})

@app.route('/api/admin/cohorts/<int:cohort_id>', methods=['PUT', 'DELETE'])
@teacher_required
def admin_cohort_detail(cohort_id):
    cohort = Cohort.query.get_or_404(cohort_id)
    if request.method == 'DELETE':
        if current_user.role != 'admin':
            return jsonify({'error': 'Admins only'}), 403
        db.session.delete(cohort)
        db.session.commit()
        return jsonify({'ok': True})
    # PUT
    import json as _json
    data   = request.get_json()
    if data.get('name'):
        cohort.name = data['name'].strip()
    if 'start_date' in data:
        cohort.start_date = datetime.strptime(data['start_date'], '%Y-%m-%d').date() if data['start_date'] else None
    if 'end_date' in data:
        cohort.end_date = datetime.strptime(data['end_date'], '%Y-%m-%d').date() if data['end_date'] else None
    if 'current_session' in data:
        cohort.current_session = max(1, min(cohort.course.total_sessions, int(data['current_session'])))
    if 'schedule' in data:
        cohort.schedule = _json.dumps(data['schedule']) if data['schedule'] else None
    if 'notes' in data:
        cohort.notes = data['notes']
    if 'teacher_id' in data:
        tid = data['teacher_id']
        cohort.teacher_id = int(tid) if tid else None
    db.session.commit()
    return jsonify({'cohort': cohort.to_dict()})


def _student_week(course_id):
    """Return the week the logged-in student has reached in this course.
    Must match what admins see (_enrollment_week): manual override, then
    cohort progress, then auto-computed from enrolment date, then the course."""
    course = Course.query.get(course_id)
    enrollment = Enrollment.query.filter_by(
        course_id=course_id, student_id=current_user.id).first()
    if enrollment:
        return _enrollment_week(enrollment, course)
    return course.current_session


@app.route('/api/admin/courses/<int:cid>/session', methods=['PUT'])
@admin_required
def admin_set_session(cid):
    c    = Course.query.get_or_404(cid)
    data = request.get_json()
    session_num = int(data.get('current_session', c.current_session))
    session_num = max(1, min(session_num, c.total_sessions))
    c.current_session = session_num
    db.session.commit()
    return jsonify({'course': c.to_dict()})


@app.route('/api/admin/courses/<int:cid>', methods=['PUT', 'DELETE'])
@admin_required
def admin_course_detail(cid):
    c = Course.query.get_or_404(cid)
    if request.method == 'DELETE':
        _models.LessonReconciliation.query.filter_by(course_id=cid).delete()
        Enrollment.query.filter_by(course_id=cid).delete()
        db.session.delete(c)
        db.session.commit()
        return jsonify({'ok': True})
    # PUT
    data = request.get_json()
    if 'title'       in data: c.title       = data['title'].strip()
    if 'description' in data: c.description = data['description'].strip()
    if 'total_sessions' in data: c.total_sessions = int(data['total_sessions'])
    if 'programme'   in data: c.programme   = data['programme'].strip()
    if 'language'    in data: c.language    = data['language']
    if 'seat_cap'    in data:
        c.seat_cap = int(data['seat_cap']) if data['seat_cap'] else None
    if 'start_date'  in data and data['start_date']:
        c.start_date = datetime.strptime(data['start_date'], '%Y-%m-%d').date()
    elif 'start_date' in data and not data['start_date']:
        c.start_date = None
    if 'teacher_id' in data:
        tid = data['teacher_id']
        c.teacher_id = int(tid) if tid else None
    if 'hrdc_claimable' in data:
        c.hrdc_claimable = bool(data['hrdc_claimable'])
    if 'hrdc_scheme' in data:
        c.hrdc_scheme = (data['hrdc_scheme'] or '').strip() or None
    if 'hrdc_course_code' in data:
        c.hrdc_course_code = (data['hrdc_course_code'] or '').strip() or None
    if 'hrdc_cost_per_pax' in data:
        c.hrdc_cost_per_pax = (data['hrdc_cost_per_pax'] or '').strip() or None
    db.session.commit()
    d = c.to_dict()
    d['enrolled_count'] = Enrollment.query.filter_by(course_id=c.id).count()
    return jsonify({'course': d})


@app.route('/api/admin/courses/<int:cid>/students', methods=['GET'])
@teacher_required
def admin_course_students(cid):
    enrollments = Enrollment.query.filter_by(course_id=cid).all()
    scope = teacher_student_scope(cid)
    if scope is not None:
        enrollments = [e for e in enrollments if e.student_id in scope]
    return jsonify([e.to_dict() for e in enrollments])


# ── Materials upload (admin) ───────────────────
def _embed_src(raw):
    """Turn a pasted embed snippet or link (Gamma, Google Slides, Canva...) into
    an https iframe src. Accepts a full <iframe ...> tag or a bare URL.
    Gamma share links (/docs/<slug>-<id>) are rewritten to their /embed/<id>
    form. Returns None if no https URL is found."""
    raw = (raw or '').strip()
    m = re.search(r'src\s*=\s*["\']([^"\']+)["\']', raw, re.I)
    url = (m.group(1) if m else raw).strip()
    if not re.match(r'^https://[^\s<>"\']+$', url):
        return None
    g = re.match(r'^https://gamma\.app/(?:docs|public)/(?:[^/?#]*-)?([a-z0-9]+)(?:[/?#].*)?$', url, re.I)
    if g:
        url = f'https://gamma.app/embed/{g.group(1)}'
    return url[:300]


@app.route('/api/admin/courses/<int:cid>/materials', methods=['POST'])
@admin_required
def admin_upload_material(cid):
    embed_raw = request.form.get('embed', '').strip()
    if embed_raw and not request.files.get('file'):
        src = _embed_src(embed_raw)
        if not src:
            return jsonify({'error': 'Paste an https embed link or the <iframe> code'}), 400
        mat = Material(
            course_id   = cid,
            session     = int(request.form.get('session', 0)),
            title       = (request.form.get('title') or 'Slides').strip(),
            description = request.form.get('description', ''),
            filename    = src,
            file_type   = 'embed',
            file_size   = 'Embed',
        )
        db.session.add(mat)
        db.session.commit()
        return jsonify({'material': mat.to_dict()}), 201
    try:
        stored, original = save_upload(
            request.files.get('file'), 'materials',
            app.config['ALLOWED_MATERIAL'])
    except ValueError as e:
        return jsonify({'error': str(e)}), 400

    ext   = original.rsplit('.', 1)[1].lower() if '.' in original else ''
    fpath = os.path.join(app.config['UPLOAD_FOLDER'], 'materials', stored)

    mat = Material(
        course_id   = cid,
        session     = int(request.form.get('session', 0)),
        title       = request.form.get('title', original),
        description = request.form.get('description', ''),
        filename    = stored,
        file_type   = ext,
        file_size   = human_size(fpath)
    )
    db.session.add(mat)
    db.session.commit()
    return jsonify({'material': mat.to_dict()}), 201


@app.route('/api/admin/materials/<int:mid>', methods=['PUT', 'DELETE'])
@admin_required
def admin_material_detail(mid):
    mat = Material.query.get_or_404(mid)
    if request.method == 'DELETE':
        # Clean up rows that reference this material with no cascade defined,
        # or Postgres rejects the delete with a ForeignKeyViolation (500).
        MaterialProgress.query.filter_by(material_id=mid).delete()
        LastLesson.query.filter_by(material_id=mid).delete()
        Quiz.query.filter_by(gates_material_id=mid).update({'gates_material_id': None})
        # Only remove the file from disk if no other Material row still uses it
        # (the same bundled deck can be shared across courses).
        if Material.query.filter(Material.filename == mat.filename, Material.id != mid).count() == 0:
            fpath = os.path.join(app.config['UPLOAD_FOLDER'], 'materials', mat.filename)
            if os.path.exists(fpath):
                os.remove(fpath)
        db.session.delete(mat)
        db.session.commit()
        return jsonify({'ok': True})
    # PUT
    data = request.get_json()
    if 'session' in data:
        mat.session = max(0, int(data['session']))
    if data.get('title'):
        mat.title = data['title'].strip()
    db.session.commit()
    return jsonify({'material': mat.to_dict()})


# ── Attendance ────────────────────────────────
def _enrollment_week(enrollment, course):
    """Return the session week this enrollment's student has actually reached.
    Priority: manual week_override -> cohort progress (if the student is in
    a cohort) -> auto-computed from how long they've been enrolled -> the
    course's overall session as a last-resort fallback. Individually-paced
    students (rolling enrollment dates, no shared cohort) get a sensible
    default without needing a cohort created for them."""
    if enrollment.week_override:
        return enrollment.week_override
    if enrollment.cohort:
        return enrollment.cohort.current_session
    if enrollment.enrolled_at:
        weeks_elapsed = (datetime.utcnow() - enrollment.enrolled_at).days // 7 + 1
        return max(1, min(weeks_elapsed, course.total_sessions or weeks_elapsed))
    return course.current_session


def _attendance_grid(cid):
    course      = Course.query.get_or_404(cid)
    enrollments = Enrollment.query.filter_by(course_id=cid).all()
    scope = teacher_student_scope(cid)
    if scope is not None:
        enrollments = [e for e in enrollments if e.student_id in scope]
    records     = Attendance.query.filter_by(course_id=cid).all()
    att_map = {(a.student_id, a.session): a for a in records}
    student_weeks = {e.student_id: _enrollment_week(e, course) for e in enrollments}
    max_week = max(student_weeks.values()) if student_weeks else course.current_session
    students_data = []
    for e in enrollments:
        s = e.student
        own_week = student_weeks[s.id]
        weeks_data = {}
        for w in range(1, max_week + 1):
            att = att_map.get((s.id, w))
            weeks_data[str(w)] = att.status if att else 'absent'
        students_data.append({
            'student_id':    s.id,
            'student_name':  s.name,
            'weeks':         weeks_data,
            'current_week':  own_week,
            'enrollment_id': e.id,
            'week_override': e.week_override,
        })
    return {
        'course_id':    cid,
        'current_week': max_week,
        'students':     students_data
    }


@app.route('/api/enrollments/<int:eid>/week', methods=['PUT'])
@teacher_required
def api_set_enrollment_week(eid):
    """Manually set (or clear) an enrollment's week override - for students
    on an individual pace who aren't part of a shared cohort."""
    enr = Enrollment.query.get_or_404(eid)
    if not teacher_can_manage_course(enr.course_id):
        return jsonify({'error': 'Forbidden'}), 403
    scope = teacher_student_scope(enr.course_id)
    if scope is not None and enr.student_id not in scope:
        return jsonify({'error': 'Forbidden'}), 403
    data = request.get_json()
    val = data.get('week_override')
    if val is None or val == '':
        enr.week_override = None
    else:
        try:
            val = int(val)
        except (TypeError, ValueError):
            return jsonify({'error': 'week_override must be an integer or null'}), 400
        course = Course.query.get(enr.course_id)
        cap = course.total_sessions or val
        enr.week_override = max(1, min(val, cap))
    db.session.commit()
    return jsonify({'enrollment': enr.to_dict()})


def _set_attendance(cid, student_id, session_num, status, notes):
    att = Attendance.query.filter_by(
        student_id=student_id, course_id=cid, session=session_num).first()
    if att:
        att.status      = status
        att.notes       = notes
        att.recorded_at = datetime.utcnow()
    else:
        att = Attendance(student_id=student_id, course_id=cid,
                         session=session_num, status=status, notes=notes)
        db.session.add(att)
    db.session.commit()
    return att


@app.route('/api/admin/courses/<int:cid>/attendance', methods=['GET', 'POST'])
@admin_required
def admin_attendance(cid):
    if request.method == 'GET':
        return jsonify(_attendance_grid(cid))
    # POST
    data       = request.get_json()
    student_id = data.get('student_id')
    session_num = data.get('session')
    status     = data.get('status', 'present')
    notes      = data.get('notes', '')
    if not student_id or not session_num:
        return jsonify({'error': 'student_id and session required'}), 400
    if status not in ('present', 'absent', 'late'):
        return jsonify({'error': 'status must be present/absent/late'}), 400
    scope = teacher_student_scope(cid)
    if scope is not None and int(student_id) not in scope:
        return jsonify({'error': 'Forbidden'}), 403
    att = _set_attendance(cid, student_id, session_num, status, notes)
    return jsonify({'attendance': att.to_dict()})


# ── Bulk attendance (whole session at once) ──────
@app.route('/api/admin/courses/<int:cid>/attendance/bulk', methods=['POST'])
@admin_required
def admin_bulk_attendance(cid):
    """Expects { session: int, records: [{student_id, status, notes}] }"""
    data    = request.get_json()
    session_num = data.get('session')
    records = data.get('records', [])
    if not session_num:
        return jsonify({'error': 'session required'}), 400
    scope = teacher_student_scope(cid)
    if scope is not None and any(int(r.get('student_id') or 0) not in scope for r in records):
        return jsonify({'error': 'Forbidden'}), 403

    for r in records:
        _set_attendance(cid, r.get('student_id'), session_num,
                        r.get('status', 'absent'), r.get('notes', ''))
    return jsonify({'ok': True, 'updated': len(records)})


# ── Teacher-facing attendance (own courses only) ──
@app.route('/api/courses/<int:cid>/attendance', methods=['GET', 'POST'])
@teacher_required
def teacher_attendance(cid):
    if not teacher_can_manage_course(cid):
        return jsonify({'error': 'Forbidden'}), 403
    if request.method == 'GET':
        return jsonify(_attendance_grid(cid))
    # POST
    data       = request.get_json()
    student_id = data.get('student_id')
    session_num = data.get('session')
    status     = data.get('status', 'present')
    notes      = data.get('notes', '')
    if not student_id or not session_num:
        return jsonify({'error': 'student_id and session required'}), 400
    if status not in ('present', 'absent', 'late'):
        return jsonify({'error': 'status must be present/absent/late'}), 400
    scope = teacher_student_scope(cid)
    if scope is not None and int(student_id) not in scope:
        return jsonify({'error': 'Forbidden'}), 403
    att = _set_attendance(cid, student_id, session_num, status, notes)
    return jsonify({'attendance': att.to_dict()})


@app.route('/api/courses/<int:cid>/attendance/bulk', methods=['POST'])
@teacher_required
def teacher_bulk_attendance(cid):
    """Expects { session: int, records: [{student_id, status, notes}] }"""
    if not teacher_can_manage_course(cid):
        return jsonify({'error': 'Forbidden'}), 403
    data    = request.get_json()
    session_num = data.get('session')
    records = data.get('records', [])
    if not session_num:
        return jsonify({'error': 'session required'}), 400
    scope = teacher_student_scope(cid)
    if scope is not None and any(int(r.get('student_id') or 0) not in scope for r in records):
        return jsonify({'error': 'Forbidden'}), 403

    for r in records:
        _set_attendance(cid, r.get('student_id'), session_num,
                        r.get('status', 'absent'), r.get('notes', ''))
    return jsonify({'ok': True, 'updated': len(records)})


# ─────────────────────────────────────────────
# Email test route (admin only)
# ─────────────────────────────────────────────
@app.route('/api/admin/test-email')
@login_required
def test_email():
    if current_user.role != 'admin':
        return jsonify({'error': 'Forbidden'}), 403
    to = request.args.get('to', current_user.email)
    ok = send_email(
        to,
        'codencode.my — Email test',
        _email_wrapper('Email is working!',
            '<p>This is a test email from your codencode.my LMS. SMTP is configured correctly.</p>')
    )
    return jsonify({'sent': ok, 'to': to})


# ─────────────────────────────────────────────
# WELCOME REMINDER  (3 days before class starts)
# ─────────────────────────────────────────────

def _build_welcome_email(student_name: str, course_title: str,
                         class_timing: str, class_format: str,
                         login_email: str = '', login_password: str = '',
                         days_before: int = 3) -> str:
    timing_display   = class_timing or 'as scheduled'
    fmt_display      = class_format  or 'Private'
    password_display = login_password or _DEFAULT_STUDENT_PASSWORD
    days_label       = f'{days_before} days' if days_before > 1 else 'tomorrow'
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;background:#0a1a12;color:#e0ffe8;padding:32px;border-radius:12px">
      <div style="text-align:center;margin-bottom:24px">
        <span style="font-size:28px;font-weight:900;letter-spacing:-1px">code<span style="color:#00e5a0">ncode</span>.my</span>
      </div>
      <h2 style="color:#00e5a0;margin-bottom:8px">Your class starts in {days_label}! 🎉</h2>
      <p style="color:#aaa;margin-bottom:24px">Hi <strong style="color:#fff">{student_name}</strong>, we're excited to have you!</p>

      <div style="background:#0d2a1c;border-radius:8px;padding:20px;margin-bottom:20px">
        <p style="margin:4px 0"><strong>📚 Course:</strong> {course_title}</p>
        <p style="margin:4px 0"><strong>🕐 Schedule:</strong> {timing_display}</p>
        <p style="margin:4px 0"><strong>👥 Format:</strong> {fmt_display}</p>
      </div>

      <div style="background:#0a2a1a;border:1px solid #00e5a033;border-radius:8px;padding:20px;margin-bottom:20px">
        <p style="color:#00e5a0;font-weight:700;margin:0 0 12px 0">🔐 Your Login Details</p>
        <p style="margin:6px 0;font-size:14px"><strong>Portal:</strong>
          <a href="https://learn.codencode.my" style="color:#00e5a0">learn.codencode.my</a>
        </p>
        <p style="margin:6px 0;font-size:14px"><strong>Username:</strong>
          <span style="background:#0d3a20;padding:2px 8px;border-radius:4px;font-family:monospace">{login_email}</span>
        </p>
        <p style="margin:6px 0;font-size:14px"><strong>Password:</strong>
          <span style="background:#0d3a20;padding:2px 8px;border-radius:4px;font-family:monospace">{password_display}</span>
        </p>
        <p style="color:#888;font-size:11px;margin-top:10px">Please change your password after your first login.</p>
      </div>

      <h3 style="color:#00e5a0">What to prepare:</h3>
      <ul style="color:#ccc;line-height:1.8">
        <li>Laptop with Python 3.10+ installed (<a href="https://python.org" style="color:#00e5a0">python.org</a>)</li>
        <li>VS Code installed (<a href="https://code.visualstudio.com" style="color:#00e5a0">code.visualstudio.com</a>)</li>
        <li>Stable internet connection</li>
        <li>Notebook &amp; pen for notes</li>
      </ul>
      <hr style="border-color:#1a3a28;margin:24px 0">
      <p style="font-size:11px;color:#666;text-align:center">
        {_BUSINESS_NAME} · SSM {_BUSINESS_SSM}
      </p>
    </div>"""


def _build_welcome_whatsapp(student_name: str, course_title: str,
                             class_timing: str, class_format: str) -> str:
    timing_display = class_timing or 'as scheduled'
    fmt_display    = class_format  or 'Private'
    return (
        f"Hi {student_name}! 👋\n\n"
        f"Your *{course_title}* class starts in *3 days*!\n\n"
        f"📅 Schedule: {timing_display}\n"
        f"👥 Format: {fmt_display}\n\n"
        f"*What to prepare:*\n"
        f"✅ Laptop with Python 3.10+\n"
        f"✅ VS Code installed\n"
        f"✅ Stable internet\n\n"
        f"Log in anytime: https://learn.codencode.my\n\n"
        f"See you soon! 🚀\n"
        f"— {_BUSINESS_NAME}"
    )


def _send_reminders_for_day(days_before: int):
    """Send welcome reminder emails/WhatsApp for courses starting in exactly `days_before` days."""
    target = (datetime.utcnow() + timedelta(days=days_before)).date()
    days_label = f'{days_before} days' if days_before > 1 else 'tomorrow'
    app.logger.info('[Reminder] Checking %d-day reminders for courses starting on %s', days_before, target)

    courses = Course.query.filter_by(start_date=target).all()
    if not courses:
        app.logger.info('[Reminder] No courses starting on %s', target)
        return

    for course in courses:
        for enrollment in course.enrollments:
            student = enrollment.student
            if not student:
                continue

            timing = enrollment.class_timing or ''
            fmt    = enrollment.class_format  or ''

            # Email
            try:
                send_email(
                    student.email,
                    f'Your {course.title} class starts in {days_label}! 🎉',
                    _build_welcome_email(
                        student.name, course.title, timing, fmt,
                        login_email=student.email,
                        login_password=student.temp_password or _DEFAULT_STUDENT_PASSWORD,
                        days_before=days_before
                    )
                )
                app.logger.info('[Reminder] %d-day email sent to %s', days_before, student.email)
            except Exception as exc:
                app.logger.error('[Reminder] %d-day email failed for %s: %s', days_before, student.email, exc)

            # WhatsApp
            if student.phone:
                send_whatsapp(
                    student.phone,
                    _build_welcome_whatsapp(student.name, course.title, timing, fmt)
                )


def send_welcome_reminders():
    """Called daily — sends welcome emails 5 days and 1 day before class starts."""
    with app.app_context():
        _send_reminders_for_day(5)
        _send_reminders_for_day(1)


def _start_scheduler():
    """Start APScheduler background job — runs daily at 9:00 AM."""
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.triggers.cron import CronTrigger
        scheduler = BackgroundScheduler(daemon=True)
        scheduler.add_job(
            send_welcome_reminders,
            trigger=CronTrigger(hour=9, minute=0),
            id='welcome_reminder',
            replace_existing=True,
            misfire_grace_time=3600,
        )
        scheduler.start()
        app.logger.info('[Scheduler] Welcome reminder job scheduled — runs daily at 09:00')
    except Exception as exc:
        app.logger.error('[Scheduler] Failed to start: %s', exc)


# ── Manual trigger endpoint (admin only) ──────
@app.route('/api/admin/trigger-welcome-reminders', methods=['POST'])
@admin_required
def trigger_welcome_reminders():
    """Manually fire the welcome reminder — useful for testing."""
    import threading
    threading.Thread(target=send_welcome_reminders, daemon=True).start()
    return jsonify({'ok': True, 'message': 'Welcome reminders triggered in background'})


# ─────────────────────────────────────────────
# SEED
# ─────────────────────────────────────────────
def seed_demo():
    """Create starter accounts, only when their passwords are given in the environment."""
    created = []
    admin_pw = os.environ.get('SEED_ADMIN_PASSWORD', '')
    demo_pw  = os.environ.get('SEED_DEMO_PASSWORD', '')

    if not User.query.filter_by(role='admin').first():
        if admin_pw:
            admin = User(name='Admin', email='admin@codencode.my', role='admin',
                         phone='010-0000000', ic_number='')
            admin.set_password(admin_pw)
            db.session.add(admin)
            created.append('admin')
        else:
            app.logger.warning('No admin account exists. Set SEED_ADMIN_PASSWORD and restart to create one.')

    if demo_pw:
        for role, phone in (('teacher', '011-2345678'), ('student', '012-3456789')):
            email = f'{role}@codencode.my'
            if not User.query.filter_by(email=email).first():
                user = User(name=role.title(), email=email, role=role, phone=phone, ic_number='')
                user.set_password(demo_pw)
                db.session.add(user)
                created.append(role)

    if created:
        db.session.commit()
        print(f'Starter accounts seeded: {", ".join(created)}')


@app.cli.command('reset-admin-password')
@click.option('--email', default='admin@codencode.my', show_default=True,
              help='Admin account to update.')
@click.option('--password', envvar='ADMIN_NEW_PASSWORD', prompt='New admin password',
              hide_input=True, confirmation_prompt=True,
              help='Avoid passing this directly; use the prompt or ADMIN_NEW_PASSWORD.')
def reset_admin_password_command(email, password):
    """Set a new password for an existing admin account."""
    if len(password) < 12:
        raise click.ClickException('Password must be at least 12 characters.')
    admin = User.query.filter_by(email=email.strip().lower(), role='admin').first()
    if not admin:
        raise click.ClickException(f'No admin account found for {email}.')
    admin.set_password(password)
    admin.temp_password = None
    db.session.commit()
    click.echo(f'Password updated for {admin.email}.')


@app.cli.command('swap-member-numbers')
@click.argument('first')
@click.argument('second')
def swap_member_numbers_command(first, second):
    """Swap two members' IDs, for example: swap-member-numbers CCA0001 CCA0052"""
    found = []
    for mid in (first, second):
        digits = re.fullmatch(r'(?:CCA)?(\d{1,6})', mid.strip().upper())
        m = digits and membership.Membership.query.filter_by(member_number=int(digits[1])).first()
        if not m:
            raise click.ClickException(f'No member has the ID {mid}.')
        found.append(m)
    a, b = found
    if a.id == b.id:
        raise click.ClickException('Those are the same member.')
    click.echo(f'{a.user.name}: {a.member_id} -> {b.member_id}\n{b.user.name}: {b.member_id} -> {a.member_id}')
    click.confirm('Swap these two?', abort=True)
    membership.swap_numbers(a, b)
    click.echo('Done.')


@app.cli.command('reset-certificates')
def reset_certificates_command():
    """Delete all certificate records. Next issued cert starts at CC-111."""
    deleted = Certificate.query.delete()
    db.session.commit()
    print(f'Deleted {deleted} certificate record(s). Next document number is {next_document_number()}.')

def _seed_demo_old():
    # ── Courses ────────────────────────────────
    python_course = Course(
        title='Python Fundamentals',
        description='6 theory classes plus 1 project completion class for beginner-friendly Python.',
        total_sessions=7, current_session=3, programme='Python Fundamentals')
    python_course.start_date = datetime(2026, 5, 8).date()
    ml_course = Course(
        title='Machine Learning Fundamentals',
        description='Practical ML: NumPy, Pandas, scikit-learn, and real projects.',
        total_sessions=6, current_session=2, programme='Machine Learning')
    db.session.add_all([python_course, ml_course])
    db.session.flush()

    # ── Enrollments with payment status ────────
    payment_data = {
        # student_index: (py_status, py_remarks, ml_status, ml_remarks)
        0: ('paid',    'Full payment received',        'paid',    'Full payment received'),
        1: ('paid',    'Paid via bank transfer',        'pending', 'Awaiting payment'),
        2: ('overdue', 'Payment overdue — follow up',  'overdue', 'Reminder sent 3x'),
        3: ('paid',    'Installment plan completed',   'paid',    'Paid in full'),
        4: ('pending', 'Partial payment RM200 received','pending', 'Pending balance RM300'),
        5: ('paid',    'Scholarship — full waiver',    'paid',    'Scholarship student'),
    }
    for si, (py_st, py_rm, ml_st, ml_rm) in payment_data.items():
        db.session.add(Enrollment(
            student_id=students[si].id, course_id=python_course.id,
            payment_status=py_st, payment_remarks=py_rm))
        db.session.add(Enrollment(
            student_id=students[si].id, course_id=ml_course.id,
            payment_status=ml_st, payment_remarks=ml_rm))
    db.session.flush()

    # ── Recordings ─────────────────────────────
    py_sessions = [
        (1,1,'Intro to Python & Environment Setup','45:12'),
        (1,2,'Variables, Data Types & Operators','38:44'),
        (1,3,'Control Flow: If, Loops, Break & Continue','52:01'),
        (1,4,'Lists, Tuples, Dictionaries','41:30'),
        (2,1,'Functions Deep Dive — Args, Kwargs, Scope','58:20'),
        (2,2,'Reading & Writing Files — CSV, JSON, TXT','44:50'),
        (2,3,'Modules & Packages — pip & virtualenv','39:15'),
        (2,4,'Error Handling & Debugging','47:05'),
        (3,1,'OOP Part 1 — Classes & Objects','55:40'),
        (3,2,'OOP Part 2 — Inheritance & Polymorphism','49:30'),
        (4,1,'Pandas: DataFrames, Series, Indexing','62:05'),
        (4,2,'Data Cleaning — Nulls, Duplicates, Dtypes','55:18'),
    ]
    for wk, sn, title, dur in py_sessions:
        db.session.add(Recording(
            course_id=python_course.id, week=wk, session_num=sn,
            title=title, duration=dur, filename='demo_placeholder.mp4'))

    ml_sessions = [
        (1,1,'Introduction to ML & the Data Science Workflow','48:30'),
        (1,2,'NumPy Arrays & Vectorised Operations','42:15'),
        (2,1,'Pandas: DataFrames, Series & Indexing','55:10'),
        (2,2,'Data Cleaning — Nulls, Duplicates & Dtypes','50:05'),
        (3,1,'Your First Model: Linear Regression','60:20'),
        (3,2,'Model Evaluation: MSE, R², Cross-Validation','44:45'),
        (4,1,'Classification: Logistic Regression','53:00'),
        (4,2,'Decision Trees & Overfitting','47:30'),
        (5,1,'Random Forests & Ensemble Methods','58:15'),
        (5,2,'Evaluation Metrics: Precision, Recall, AUC','41:50'),
        (6,1,'Feature Engineering & Selection','56:40'),
        (6,2,'Capstone Project Kickoff & Q&A','38:00'),
    ]
    for wk, sn, title, dur in ml_sessions:
        db.session.add(Recording(
            course_id=ml_course.id, week=wk, session_num=sn,
            title=title, duration=dur, filename='demo_placeholder.mp4'))
    db.session.flush()

    # ── Materials ──────────────────────────────
    py_materials = [
        (0, 'Lecture Slides — All Sessions', 'py_slides.zip',            'zip', '2.9 MB'),
        (0, 'Python Cheat Sheet',            'py_cheat_sheet.py',        'py',  '5.4 KB'),
        (1, 'Session 1 — Variables, Loops & Lists', 'py_week1_exercises.py','py',  '3.0 KB'),
        (2, 'Session 2 — Functions',            'py_week2_exercises.py',    'py',  '3.6 KB'),
        (3, 'Session 3 — OOP: Classes & Objects','py_week3_exercises.py',   'py',  '4.8 KB'),
        (4, 'Session 4 — Files & Error Handling','py_week4_exercises.py',   'py',  '3.9 KB'),
        (5, 'Session 5 — Modules & Pythonic Code','py_week5_exercises.py',  'py',  '5.3 KB'),
        (6, 'Session 6 — Building Real Projects','py_week6_exercises.py',   'py',  '8.8 KB'),
        (7, 'Session 7 — Project Completion Class', 'py_week7_project_completion.py','py','6.9 KB'),
    ]
    for wk, title, fname, ftype, fsize in py_materials:
        db.session.add(Material(course_id=python_course.id, session=wk,
            title=title, filename=fname, file_type=ftype, file_size=fsize))

    ml_materials = [
        (0, 'Lecture Slides — All Sessions',   'ml_slides.zip',                 'zip', '4.7 MB'),
        (0, 'ML Cheat Sheet',                  'ml_cheat_sheet.py',             'py',  '4.6 KB'),
        (1, 'Session 1 — NumPy Fundamentals',     'ml_week1_exercises.py',         'py',  '4.3 KB'),
        (2, 'Session 2 — Pandas Data Wrangling',  'ml_week2_exercises.py',         'py',  '4.7 KB'),
        (3, 'Session 3 — Your First ML Model',    'ml_week3_exercises.py',         'py',  '4.7 KB'),
        (4, 'Session 4 — Classification',         'ml_week4_exercises.py',         'py',  '4.5 KB'),
        (5, 'Session 5 — Random Forest & Eval',   'ml_week5_exercises.py',         'py',  '4.9 KB'),
        (6, 'Session 6 — Feature Engineering',    'ml_week6_feature_engineering.py','py', '6.3 KB'),
        (6, 'Session 6 — Capstone Starter',       'ml_week6_capstone.py',          'py',  '7.6 KB'),
    ]
    for wk, title, fname, ftype, fsize in ml_materials:
        db.session.add(Material(course_id=ml_course.id, session=wk,
            title=title, filename=fname, file_type=ftype, file_size=fsize))
    db.session.flush()

    # ── Assignments ────────────────────────────
    py_assignments = [
        (2, 'Assignment 1 — My Digital Life in Python',
         'Build a Python script that captures and displays your digital life stats.',
         'py_assignment1.py', now + timedelta(days=-20)),
        (4, 'Assignment 2 — Build a Mini Contact Book',
         'Create a command-line contact book with add, search, update and delete.',
         'py_assignment2.py', now + timedelta(days=10)),
    ]
    asgn_objs = []
    for wk, title, desc, brief, due in py_assignments:
        a = Assignment(course_id=python_course.id, session=wk, title=title,
                       description=desc, brief_file=brief, due_date=due, max_points=100)
        db.session.add(a)
        asgn_objs.append(a)

    ml_assignments = [
        (3, 'Assignment 1 — Predict Who Passes the Course',
         'Use a classification model to predict student pass/fail outcomes.',
         'ml_assignment1.py', now + timedelta(days=-10)),
        (6, 'Assignment 2 — JB House Price Predictor',
         'Build a regression model to predict house prices in Johor Bahru.',
         'ml_assignment2.py', now + timedelta(days=14)),
    ]
    ml_asgn_objs = []
    for wk, title, desc, brief, due in ml_assignments:
        a = Assignment(course_id=ml_course.id, session=wk, title=title,
                       description=desc, brief_file=brief, due_date=due, max_points=100)
        db.session.add(a)
        ml_asgn_objs.append(a)
    db.session.flush()

    # ── Submissions & Grades ───────────────────
    py_a1_grades = {0:80, 1:95, 2:60, 3:75, 4:88, 5:92}
    for si, score in py_a1_grades.items():
        db.session.add(Submission(
            assignment_id=asgn_objs[0].id, student_id=students[si].id,
            filename='assignment1_submission.py', notes='',
            submitted_at=now + timedelta(days=-18+si),
            score=score,
            feedback='Good work!' if score >= 80 else 'Needs improvement.',
            graded_at=now + timedelta(days=-15)))

    for si in range(4):
        db.session.add(Submission(
            assignment_id=asgn_objs[1].id, student_id=students[si].id,
            filename='assignment2_submission.py',
            submitted_at=now + timedelta(days=-3+si)))

    ml_a1_grades = {0:78, 1:90, 2:55, 3:82, 4:91, 5:96}
    for si, score in ml_a1_grades.items():
        db.session.add(Submission(
            assignment_id=ml_asgn_objs[0].id, student_id=students[si].id,
            filename='ml_assignment1_submission.py', notes='',
            submitted_at=now + timedelta(days=-8+si),
            score=score,
            feedback='Good work!' if score >= 80 else 'Needs improvement.',
            graded_at=now + timedelta(days=-6)))

    # ── Watch logs ─────────────────────────────
    recs = Recording.query.filter_by(course_id=python_course.id).all()
    watch_map = {0:8, 1:10, 2:5, 3:7, 4:9, 5:10}
    for si, count in watch_map.items():
        for rec in recs[:min(count, len(recs))]:
            db.session.add(WatchLog(student_id=students[si].id, recording_id=rec.id))

    # ── Attendance ─────────────────────────────
    # Python course: weeks 1–3; ML course: weeks 1–2
    py_att = [
        # (student_index, week, status)
        (0,1,'present'),(0,2,'present'),(0,3,'present'),
        (1,1,'present'),(1,2,'present'),(1,3,'late'),
        (2,1,'absent'), (2,2,'present'),(2,3,'absent'),
        (3,1,'present'),(3,2,'late'),   (3,3,'present'),
        (4,1,'present'),(4,2,'present'),(4,3,'present'),
        (5,1,'present'),(5,2,'present'),(5,3,'present'),
    ]
    for si, wk, status in py_att:
        db.session.add(Attendance(
            student_id=students[si].id, course_id=python_course.id,
            session=wk, status=status))

    ml_att = [
        (0,1,'present'),(0,2,'present'),
        (1,1,'present'),(1,2,'present'),
        (2,1,'late'),   (2,2,'absent'),
        (3,1,'present'),(3,2,'present'),
        (4,1,'present'),(4,2,'late'),
        (5,1,'present'),(5,2,'present'),
    ]
    for si, wk, status in ml_att:
        db.session.add(Attendance(
            student_id=students[si].id, course_id=ml_course.id,
            session=wk, status=status))

    db.session.commit()
    print('✓ Demo data seeded (unused)')


# ─────────────────────────────────────────────
# SESSIONS (live class scheduling)
# ─────────────────────────────────────────────

def _zoom_configured():
    return all(os.environ.get(k) for k in ('ZOOM_ACCOUNT_ID', 'ZOOM_CLIENT_ID', 'ZOOM_CLIENT_SECRET'))


def _zoom_access_token():
    if not _zoom_configured():
        return None
    now = time.time()
    if _zoom_token_cache['token'] and _zoom_token_cache['expires_at'] > now + 60:
        return _zoom_token_cache['token']

    client_id = os.environ['ZOOM_CLIENT_ID']
    client_secret = os.environ['ZOOM_CLIENT_SECRET']
    account_id = os.environ['ZOOM_ACCOUNT_ID']
    basic = base64.b64encode(f'{client_id}:{client_secret}'.encode()).decode()
    payload = urllib.parse.urlencode({
        'grant_type': 'account_credentials',
        'account_id': account_id,
    }).encode()
    req = urllib.request.Request(
        'https://zoom.us/oauth/token',
        data=payload,
        headers={
            'Authorization': f'Basic {basic}',
            'Content-Type': 'application/x-www-form-urlencoded',
        },
        method='POST'
    )
    with urllib.request.urlopen(req, timeout=15) as res:
        body = _json_mod.loads(res.read().decode())
    _zoom_token_cache.update({
        'token': body['access_token'],
        'expires_at': now + int(body.get('expires_in', 3600)),
        'api_url': body.get('api_url') or 'https://api.zoom.us',
    })
    return _zoom_token_cache['token']


def _create_zoom_meeting(title, start_dt, duration_minutes):
    token = _zoom_access_token()
    if not token:
        return None
    zoom_user = os.environ.get('ZOOM_USER_ID', 'me')
    timezone = os.environ.get('ZOOM_TIMEZONE', 'Asia/Kuala_Lumpur')
    api_url = _zoom_token_cache.get('api_url') or 'https://api.zoom.us'
    url = f"{api_url}/v2/users/{urllib.parse.quote(zoom_user, safe='')}/meetings"
    payload = _json_mod.dumps({
        'topic': title,
        'type': 2,
        'start_time': start_dt.strftime('%Y-%m-%dT%H:%M:%S'),
        'timezone': timezone,
        'duration': int(duration_minutes or 60),
        'settings': {
            'join_before_host': True,
            'waiting_room': False,
            'mute_upon_entry': True,
            'approval_type': 2,
            'audio': 'both',
        }
    }).encode()
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json',
        },
        method='POST'
    )
    with urllib.request.urlopen(req, timeout=20) as res:
        return _json_mod.loads(res.read().decode())


def _create_recurring_zoom_meeting(title, first_start_dt, weekly_days, time_start, time_end, occurrences):
    """One 'recurring, fixed time' Zoom meeting - same join_url every week,
    matching a class that meets on the same day/time slot(s) every week."""
    token = _zoom_access_token()
    if not token:
        return None
    zoom_user = os.environ.get('ZOOM_USER_ID', 'me')
    timezone = os.environ.get('ZOOM_TIMEZONE', 'Asia/Kuala_Lumpur')
    api_url = _zoom_token_cache.get('api_url') or 'https://api.zoom.us'
    url = f"{api_url}/v2/users/{urllib.parse.quote(zoom_user, safe='')}/meetings"
    duration = _time_duration_minutes(time_start, time_end)
    payload = _json_mod.dumps({
        'topic': title,
        'type': 8,  # recurring meeting, fixed time
        'start_time': first_start_dt.strftime('%Y-%m-%dT%H:%M:%S'),
        'timezone': timezone,
        'duration': duration,
        'recurrence': {
            'type': 2,  # weekly
            'repeat_interval': 1,
            'weekly_days': ','.join(str(d) for d in weekly_days),
            'end_times': min(60, max(1, occurrences)),  # Zoom caps fixed-time recurrence at 60
        },
        'settings': {
            'join_before_host': True,
            'waiting_room': False,
            'mute_upon_entry': True,
            'approval_type': 2,
            'audio': 'both',
        }
    }).encode()
    req = urllib.request.Request(
        url, data=payload,
        headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'},
        method='POST'
    )
    with urllib.request.urlopen(req, timeout=20) as res:
        return _json_mod.loads(res.read().decode())


def _zoom_day_code(day_name):
    """Zoom's weekly_days uses 1=Sunday..7=Saturday; _DAY_INDEX uses Monday=0..Sunday=6."""
    py_weekday = _DAY_INDEX.get(day_name, 0)
    return (py_weekday + 1) % 7 + 1


def ensure_cohort_zoom_link(cohort, course):
    """Idempotent: the first enrolled student triggers creation of one
    recurring Zoom meeting for the whole cohort; everyone after reuses it."""
    if cohort.zoom_link:
        return cohort.zoom_link
    if not _zoom_configured():
        return None
    slots = _cohort_schedule_slots(cohort)
    start_date = cohort.start_date
    if not slots or not start_date:
        return None
    weekly_days = sorted({_zoom_day_code(slot['day']) for slot in slots})
    first_slot = slots[0]
    first_offset = _day_offset(first_slot['day'], start_date)
    first_dt = datetime.combine(start_date, datetime.min.time()) + timedelta(days=first_offset)
    try:
        h, m = first_slot['time_start'].split(':')
        first_dt = first_dt.replace(hour=int(h), minute=int(m))
    except Exception:
        pass
    occurrences = (course.total_sessions or 6) * len(slots)
    try:
        meeting = _create_recurring_zoom_meeting(
            f'{course.title} — {cohort.name}', first_dt, weekly_days,
            first_slot['time_start'], first_slot['time_end'], occurrences
        )
    except Exception as exc:
        app.logger.warning('Zoom recurring meeting creation failed for cohort %s: %s', cohort.id, exc)
        return None
    if not meeting or not meeting.get('join_url'):
        return None
    cohort.zoom_link = meeting['join_url']
    cohort.zoom_meeting_id = str(meeting.get('id') or '')
    db.session.commit()
    return cohort.zoom_link


def email_class_schedule(student, course, cohort, zoom_link):
    if not student.email:
        return False
    timetable = _build_timetable(course, cohort_id=cohort.id if cohort else None)
    rows_html = []
    class_no = 0
    for week_data in timetable['weeks']:
        for sess in week_data['sessions']:
            class_no += 1
            topic = sess.get('topic') or f"Session {sess['session_num']}"
            when = f"{sess['day']}, {sess['date']}" if sess.get('date') else sess['day']
            time_range = f"{sess.get('time_start_display','')}–{sess.get('time_end_display','')}"
            link_html = (f'<a href="{zoom_link}" style="color:#7ec8a0">Join Class →</a>' if zoom_link
                         else '<em style="color:#627160">link to be shared separately</em>')
            rows_html.append(f"""
              <tr style="border-bottom:1px solid rgba(198,206,197,.12)">
                <td style="padding:8px 10px;color:#C6CEC5">Class {class_no}</td>
                <td style="padding:8px 10px;color:#C6CEC5">{topic}</td>
                <td style="padding:8px 10px;color:#A4B4A4;font-size:12px">{when}<br>{time_range}</td>
                <td style="padding:8px 10px">{link_html}</td>
              </tr>""")
    body = f"""
    <p>Hi <strong>{student.name}</strong>,</p>
    <p>You're confirmed for <strong>{course.title}</strong>{f' ({cohort.name})' if cohort else ''}.
    Here's your full class schedule{' — the same Zoom link is used for every class' if zoom_link else ''}:</p>
    <table style="width:100%;border-collapse:collapse;margin:14px 0">{''.join(rows_html)}</table>
    <a class="btn" href="https://learn.codencode.my">Open Student Portal →</a>
    """
    return send_email(
        student.email,
        f"Your Class Schedule — {course.title}",
        _email_wrapper('Your Classes & Zoom Links 📅', body)
    )


def _zoom_verify_webhook_signature(secret_token, timestamp, raw_body, signature_header):
    if not signature_header or not signature_header.startswith('v0='):
        return False
    message = f'v0:{timestamp}:{raw_body}'
    expected = 'v0=' + hmac.new(secret_token.encode(), message.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


@app.route('/api/integrations/zoom/webhook', methods=['POST'])
def zoom_webhook():
    """Zoom Marketplace event subscription target. Handles the one-time
    endpoint.url_validation handshake, then recording.completed events to
    auto-add the cloud recording to the matching cohort's Recordings tab."""
    secret = os.environ.get('ZOOM_WEBHOOK_SECRET_TOKEN', '')
    payload = request.get_json(silent=True) or {}
    event = payload.get('event')

    if event == 'endpoint.url_validation':
        plain_token = (payload.get('payload') or {}).get('plainToken', '')
        if not secret:
            return jsonify({'error': 'ZOOM_WEBHOOK_SECRET_TOKEN not configured'}), 500
        encrypted = hmac.new(secret.encode(), plain_token.encode(), hashlib.sha256).hexdigest()
        return jsonify({'plainToken': plain_token, 'encryptedToken': encrypted})

    if not secret or not _zoom_verify_webhook_signature(
        secret, request.headers.get('x-zm-request-timestamp', ''),
        request.get_data(as_text=True), request.headers.get('x-zm-signature', '')
    ):
        return jsonify({'error': 'Invalid signature'}), 401

    if event == 'recording.completed':
        obj = (payload.get('payload') or {}).get('object') or {}
        meeting_id = str(obj.get('id') or '')
        cohort = Cohort.query.filter_by(zoom_meeting_id=meeting_id).first()
        if not cohort:
            return jsonify({'ok': True, 'skipped': 'no matching cohort'}), 200
        files = obj.get('recording_files') or []
        video = next((f for f in files if f.get('file_type') == 'MP4'), None)
        if not video:
            return jsonify({'ok': True, 'skipped': 'no video file'}), 200
        recording_url = video.get('play_url') or video.get('download_url') or ''

        # Match the recording to a syllabus week/topic by comparing the
        # meeting's calendar date (converted from UTC to Malaysia time -
        # no DST, so a fixed +8h shift is always correct) against the
        # cohort's computed weekly schedule.
        target_week, target_snum, topic = None, 1, obj.get('topic', 'Class Recording')
        start_time_raw = obj.get('start_time')
        if start_time_raw:
            try:
                utc_dt = datetime.strptime(start_time_raw, '%Y-%m-%dT%H:%M:%SZ')
                local_date_iso = (utc_dt + timedelta(hours=8)).strftime('%Y-%m-%d')
                timetable = _build_timetable(cohort.course, cohort_id=cohort.id)
                for week_data in timetable['weeks']:
                    for sess in week_data['sessions']:
                        if sess.get('date_iso') == local_date_iso:
                            target_week = week_data['week']
                            target_snum = sess['session_num']
                            if sess.get('topic'):
                                topic = sess['topic']
                            break
                    if target_week:
                        break
            except Exception:
                pass
        if target_week is None:
            target_week = cohort.current_session or 1

        existing = Recording.query.filter_by(
            course_id=cohort.course_id, cohort_id=cohort.id,
            week=target_week, session_num=target_snum, source_type='zoom'
        ).first()
        if existing:
            existing.recording_url = recording_url
            existing.title = topic
        else:
            db.session.add(Recording(
                course_id=cohort.course_id, cohort_id=cohort.id,
                week=target_week, session_num=target_snum,
                title=topic, recording_url=recording_url, source_type='zoom',
            ))
        db.session.commit()

    return jsonify({'ok': True})


@app.route('/api/sessions', methods=['GET', 'POST'])
@login_required
def api_sessions():
    if request.method == 'GET':
        if current_user.role in ('teacher', 'admin'):
            sessions = Session.query.filter_by(created_by=current_user.id).order_by(Session.start_datetime).all()
            return jsonify([s.to_dict() for s in sessions])
        enrolled_course_ids = {e.course_id for e in current_user.enrollments}
        participant_session_ids = {p.session_id for p in SessionParticipant.query.filter_by(student_id=current_user.id).all()}
        sessions = Session.query.all()
        visible = []
        for s in sessions:
            if s.session_type == 'cohort' and s.course_id in enrolled_course_ids:
                visible.append(s)
            elif s.session_type in ('group', 'private') and s.id in participant_session_ids:
                visible.append(s)
        visible.sort(key=lambda x: x.start_datetime)
        return jsonify([s.to_dict() for s in visible])
    # POST — teacher/admin only
    if current_user.role not in ('teacher', 'admin'):
        return jsonify({'error': 'Teachers only'}), 403
    data = request.get_json()
    title        = data.get('title', '').strip()
    session_type = data.get('session_type', 'cohort')
    course_id    = data.get('course_id')
    start_str    = data.get('start_datetime', '')
    duration     = int(data.get('duration_minutes', 60))
    zoom_link    = data.get('zoom_link', '').strip()
    participant_ids = data.get('participant_ids', [])
    if not title or not start_str:
        return jsonify({'error': 'title and start_datetime are required'}), 400
    try:
        start_dt = datetime.strptime(start_str, '%Y-%m-%dT%H:%M')
    except ValueError:
        return jsonify({'error': 'start_datetime must be YYYY-MM-DDTHH:MM'}), 400
    if not zoom_link and _zoom_configured():
        try:
            meeting = _create_zoom_meeting(title, start_dt, duration)
            zoom_link = (meeting or {}).get('join_url', '')
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors='ignore')
            return jsonify({'error': f'Zoom meeting could not be created: {msg or e.reason}'}), 502
        except Exception as e:
            return jsonify({'error': f'Zoom meeting could not be created: {e}'}), 502
    s = Session(
        title=title, session_type=session_type, course_id=course_id or None,
        start_datetime=start_dt, duration_minutes=duration,
        zoom_link=zoom_link, created_by=current_user.id
    )
    db.session.add(s)
    db.session.flush()
    for sid in participant_ids:
        db.session.add(SessionParticipant(session_id=s.id, student_id=int(sid)))
    db.session.commit()
    return jsonify({'session': s.to_dict()}), 201


@app.route('/api/sessions/timetable', methods=['GET'])
@login_required
def api_sessions_timetable():
    now = datetime.utcnow()
    timetable_items = []
    if current_user.role in ('teacher', 'admin'):
        if current_user.role == 'admin':
            sessions = Session.query.order_by(Session.start_datetime).all()
            courses = Course.query.order_by(Course.title).all()
        else:
            sessions = [
                s for s in Session.query.order_by(Session.start_datetime).all()
                if s.created_by == current_user.id or (s.course and s.course.teacher_id == current_user.id)
            ]
            courses = [
                c for c in Course.query.order_by(Course.title).all()
                if c.teacher_id == current_user.id or any(h.teacher_id == current_user.id for h in c.cohorts)
            ]
        for course in courses:
            if current_user.role == 'admin' or course.teacher_id == current_user.id:
                scopes = [(None, '')] + [(h.id, h.name) for h in course.cohorts]
            else:
                scopes = [(h.id, h.name) for h in course.cohorts if h.teacher_id == current_user.id]
            for cohort_id, cohort_name in scopes:
                data = _build_timetable(course, cohort_id=cohort_id, include_blank=False)
                teacher = data.get('cohort_id') and Cohort.query.get(data['cohort_id'])
                teacher_user = teacher.teacher if teacher and teacher.teacher else course.teacher
                student_names = []
                if cohort_id:
                    student_names = [e.student.name for e in Enrollment.query.filter_by(cohort_id=cohort_id).all() if e.student]
                else:
                    student_names = [e.student.name for e in course.enrollments if e.student and not e.cohort_id]
                for week in data['weeks']:
                    for row in week['sessions']:
                        if not row.get('date_iso') or not row.get('time_start'):
                            continue
                        start_dt = datetime.strptime(
                            f"{row['date_iso']}T{row['time_start']}", '%Y-%m-%dT%H:%M'
                        )
                        timetable_items.append({
                            'id': f"tt-{course.id}-{cohort_id or 'course'}-{week['week']}-{row['session_num']}",
                            'title': row.get('topic') or f"Session {week['week']}",
                            'session_type': 'cohort' if cohort_id else 'class',
                            'course_id': course.id,
                            'course_title': course.title,
                            'cohort_id': cohort_id,
                            'cohort_name': cohort_name,
                            'teacher_id': teacher_user.id if teacher_user else None,
                            'teacher_name': teacher_user.name if teacher_user else '',
                            'student_names': student_names,
                            'start_datetime': start_dt.strftime('%Y-%m-%dT%H:%M'),
                            'start_display': start_dt.strftime('%a, %d %b %Y · %I:%M %p'),
                            'duration_minutes': row.get('duration_minutes') or 60,
                            'zoom_link': '',
                            'recording_url': '',
                            'has_recording': False,
                            'source': 'planned',
                        })
    else:
        enrollments = Enrollment.query.filter_by(student_id=current_user.id).all()
        enrolled_course_ids = {e.course_id for e in enrollments}
        participant_session_ids = {p.session_id for p in SessionParticipant.query.filter_by(student_id=current_user.id).all()}
        sessions = []
        for s in Session.query.order_by(Session.start_datetime).all():
            if s.session_type == 'cohort' and s.course_id in enrolled_course_ids:
                sessions.append(s)
            elif s.session_type in ('group', 'private') and s.id in participant_session_ids:
                sessions.append(s)
        timetable_items = []
        for e in enrollments:
            if not e.course:
                continue
            current_week = e.cohort.current_session if e.cohort else e.course.current_session
            data = _build_timetable(
                e.course,
                cohort_id=e.cohort_id,
                weeks=4,
                start_week=current_week,
                include_blank=False
            )
            for week in data['weeks']:
                for row in week['sessions']:
                    if not row.get('date_iso') or not row.get('time_start'):
                        continue
                    start_dt = datetime.strptime(
                        f"{row['date_iso']}T{row['time_start']}", '%Y-%m-%dT%H:%M'
                    )
                    timetable_items.append({
                        'id': f"tt-{e.course_id}-{e.cohort_id or 'course'}-{week['week']}-{row['session_num']}",
                        'title': row.get('topic') or f"Session {week['week']} Class",
                        'session_type': 'cohort' if e.cohort_id else 'class',
                        'course_id': e.course_id,
                        'course_title': e.course.title,
                        'cohort_id': e.cohort_id,
                        'cohort_name': e.cohort.name if e.cohort else '',
                        'teacher_id': e.cohort.teacher_id if e.cohort and e.cohort.teacher_id else e.course.teacher_id,
                        'teacher_name': e.cohort.teacher.name if e.cohort and e.cohort.teacher else (e.course.teacher.name if e.course.teacher else ''),
                        'student_names': [current_user.name],
                        'start_datetime': start_dt.strftime('%Y-%m-%dT%H:%M'),
                        'start_display': start_dt.strftime('%a, %d %b %Y · %I:%M %p'),
                        'duration_minutes': row.get('duration_minutes') or 60,
                        'zoom_link': '',
                        'recording_url': '',
                        'has_recording': False,
                        'source': 'planned',
                    })
    session_items = []
    for s in sessions:
        item = s.to_dict()
        end_dt = s.start_datetime + timedelta(minutes=s.duration_minutes or 60)
        if s.session_type == 'cohort' and s.course:
            student_names = [e.student.name for e in s.course.enrollments if e.student]
        else:
            student_names = [p.student.name for p in s.participants if p.student]
        item.update({
            'time_end': end_dt.strftime('%H:%M'),
            'date': s.start_datetime.strftime('%Y-%m-%d'),
            'student_names': student_names,
            'source': 'session',
        })
        session_items.append(item)
    all_items = session_items + timetable_items
    for item in all_items:
        start_dt = datetime.strptime(item['start_datetime'], '%Y-%m-%dT%H:%M')
        end_dt = start_dt + timedelta(minutes=item.get('duration_minutes') or 60)
        item['date'] = item.get('date') or start_dt.strftime('%Y-%m-%d')
        item['time_start'] = start_dt.strftime('%H:%M')
        item['time_end'] = item.get('time_end') or end_dt.strftime('%H:%M')
        item['month_key'] = start_dt.strftime('%Y-%m')
    upcoming = [s for s in all_items if datetime.strptime(s['start_datetime'], '%Y-%m-%dT%H:%M') >= now]
    past     = [s for s in all_items if datetime.strptime(s['start_datetime'], '%Y-%m-%dT%H:%M') < now]
    upcoming.sort(key=lambda s: s['start_datetime'])
    past.sort(key=lambda s: s['start_datetime'], reverse=True)
    all_items.sort(key=lambda s: s['start_datetime'])
    return jsonify({'upcoming': upcoming, 'past': past, 'events': all_items})


@app.route('/api/sessions/<int:sid>', methods=['PUT', 'DELETE'])
@teacher_required
def api_session_detail(sid):
    s = Session.query.get_or_404(sid)
    if request.method == 'DELETE':
        db.session.delete(s)
        db.session.commit()
        return jsonify({'ok': True})
    # PUT
    data = request.get_json()
    if 'title'            in data: s.title            = data['title'].strip()
    if 'session_type'     in data: s.session_type     = data['session_type']
    if 'course_id'        in data: s.course_id        = data['course_id'] or None
    if 'duration_minutes' in data: s.duration_minutes = int(data['duration_minutes'])
    if 'zoom_link'        in data: s.zoom_link        = data['zoom_link'].strip()
    if 'start_datetime'   in data:
        try:
            s.start_datetime = datetime.strptime(data['start_datetime'], '%Y-%m-%dT%H:%M')
        except ValueError:
            pass
    if 'participant_ids' in data:
        SessionParticipant.query.filter_by(session_id=sid).delete()
        for pid in data['participant_ids']:
            db.session.add(SessionParticipant(session_id=sid, student_id=int(pid)))
    db.session.commit()
    return jsonify({'session': s.to_dict()})


@app.route('/api/sessions/<int:sid>/recording', methods=['PUT'])
@teacher_required
def api_session_recording(sid):
    s    = Session.query.get_or_404(sid)
    data = request.get_json()
    s.recording_url = data.get('recording_url', '').strip()
    db.session.commit()
    return jsonify({'session': s.to_dict()})


@app.route('/api/admin/sessions', methods=['GET'])
@admin_required
def admin_list_sessions():
    sessions = Session.query.order_by(Session.start_datetime.desc()).all()
    return jsonify([s.to_dict() for s in sessions])


@app.route('/api/admin/calendar', methods=['GET'])
@admin_required
def admin_calendar():
    """Session calendar data for admin scheduling and availability checks."""
    start_str = request.args.get('start')
    teacher_id = request.args.get('teacher_id')
    try:
        start_day = datetime.strptime(start_str, '%Y-%m-%d').date() if start_str else datetime.utcnow().date()
    except ValueError:
        start_day = datetime.utcnow().date()
    start_day = start_day - timedelta(days=start_day.weekday())
    end_day = start_day + timedelta(days=7)

    events = []
    query = Session.query.filter(
        Session.start_datetime >= datetime.combine(start_day, datetime.min.time()),
        Session.start_datetime < datetime.combine(end_day, datetime.min.time())
    ).order_by(Session.start_datetime)
    for s in query.all():
        item = s.to_dict()
        if teacher_id and str(item.get('teacher_id') or item.get('created_by')) != str(teacher_id):
            continue
        end_dt = s.start_datetime + timedelta(minutes=s.duration_minutes or 60)
        item.update({
            'source': 'session',
            'date': s.start_datetime.strftime('%Y-%m-%d'),
            'time_start': s.start_datetime.strftime('%H:%M'),
            'time_end': end_dt.strftime('%H:%M'),
            'end_datetime': end_dt.strftime('%Y-%m-%dT%H:%M'),
        })
        events.append(item)

    courses = Course.query.all()
    for course in courses:
        scopes = [None] + list(course.cohorts)
        for cohort in scopes:
            current_week = cohort.current_session if cohort else course.current_session
            data = _build_timetable(
                course,
                cohort_id=cohort.id if cohort else None,
                weeks=8,
                start_week=current_week or 1,
                include_blank=False
            )
            event_teacher = cohort.teacher if cohort and cohort.teacher else course.teacher
            if teacher_id and str(event_teacher.id if event_teacher else '') != str(teacher_id):
                continue
            for week in data['weeks']:
                for row in week['sessions']:
                    if not row.get('date_iso') or not row.get('time_start'):
                        continue
                    if not (start_day <= datetime.strptime(row['date_iso'], '%Y-%m-%d').date() < end_day):
                        continue
                    title = row.get('topic') or f"Session {week['week']} Class"
                    start_dt = datetime.strptime(f"{row['date_iso']}T{row['time_start']}", '%Y-%m-%dT%H:%M')
                    end_dt = start_dt + timedelta(minutes=row.get('duration_minutes') or 60)
                    events.append({
                        'id': f"tt-{course.id}-{cohort.id if cohort else 'course'}-{week['week']}-{row['session_num']}",
                        'source': 'timetable',
                        'title': title,
                        'session_type': 'cohort' if cohort else 'class',
                        'course_id': course.id,
                        'course_title': course.title,
                        'cohort_id': cohort.id if cohort else None,
                        'cohort_name': cohort.name if cohort else '',
                        'teacher_id': event_teacher.id if event_teacher else None,
                        'teacher_name': event_teacher.name if event_teacher else '',
                        'date': row['date_iso'],
                        'time_start': row.get('time_start'),
                        'time_end': row.get('time_end'),
                        'start_datetime': start_dt.strftime('%Y-%m-%dT%H:%M'),
                        'end_datetime': end_dt.strftime('%Y-%m-%dT%H:%M'),
                        'start_display': start_dt.strftime('%a, %d %b %Y · %I:%M %p'),
                        'duration_minutes': row.get('duration_minutes') or 60,
                    })

    teachers = User.query.filter_by(role='teacher').order_by(User.name).all()
    return jsonify({
        'start': start_day.strftime('%Y-%m-%d'),
        'end': (end_day - timedelta(days=1)).strftime('%Y-%m-%d'),
        'teachers': [{'id': t.id, 'name': t.name} for t in teachers],
        'events': sorted(events, key=lambda e: e['start_datetime']),
    })


# ─────────────────────────────────────────────
# NOTIFICATIONS
# ─────────────────────────────────────────────

@app.route('/api/notifications', methods=['GET'])
@login_required
def api_notifications():
    notifs = Notification.query.filter_by(user_id=current_user.id)\
        .order_by(Notification.created_at.desc()).limit(50).all()
    return jsonify([n.to_dict() for n in notifs])


@app.route('/api/notifications/<int:nid>/read', methods=['PUT'])
@login_required
def api_mark_notification_read(nid):
    n = Notification.query.get_or_404(nid)
    if n.user_id != current_user.id:
        return jsonify({'error': 'Forbidden'}), 403
    n.read_at = datetime.utcnow()
    db.session.commit()
    return jsonify({'ok': True})


@app.route('/api/notifications/read-all', methods=['PUT'])
@login_required
def api_mark_all_notifications_read():
    Notification.query.filter_by(user_id=current_user.id, read_at=None)\
        .update({'read_at': datetime.utcnow()})
    db.session.commit()
    return jsonify({'ok': True})


# ─────────────────────────────────────────────
# ANNOUNCEMENTS
# ─────────────────────────────────────────────

@app.route('/api/announcements', methods=['GET', 'POST'])
@login_required
def api_announcements():
    if request.method == 'GET':
        if current_user.role in ('teacher', 'admin'):
            anns = Announcement.query.order_by(Announcement.created_at.desc()).all()
        else:
            enrolled_course_ids = list({e.course_id for e in current_user.enrollments})
            if enrolled_course_ids:
                anns = Announcement.query.filter(
                    (Announcement.course_id == None) |
                    (Announcement.course_id.in_(enrolled_course_ids))
                ).order_by(Announcement.created_at.desc()).all()
            else:
                anns = Announcement.query.filter(
                    Announcement.course_id == None
                ).order_by(Announcement.created_at.desc()).all()
        return jsonify([a.to_dict() for a in anns])
    # POST — teacher/admin only
    if current_user.role not in ('teacher', 'admin'):
        return jsonify({'error': 'Teachers only'}), 403
    data      = request.get_json()
    title     = data.get('title', '').strip()
    content   = data.get('content', '').strip()
    course_id = data.get('course_id')
    if not title or not content:
        return jsonify({'error': 'title and content required'}), 400
    ann = Announcement(
        title=title, content=content,
        course_id=course_id or None,
        created_by=current_user.id
    )
    db.session.add(ann)
    db.session.commit()
    if course_id:
        students = [e.student for e in Enrollment.query.filter_by(course_id=course_id).all() if e.student]
    else:
        students = User.query.filter_by(role='student', is_active=True).all()
    for s in students:
        if s.email:
            email_announcement(s.name, s.email, title, content)
    return jsonify({'announcement': ann.to_dict()}), 201


@app.route('/api/announcements/<int:aid>', methods=['DELETE'])
@teacher_required
def api_delete_announcement(aid):
    ann = Announcement.query.get_or_404(aid)
    db.session.delete(ann)
    db.session.commit()
    return jsonify({'ok': True})


# ─────────────────────────────────────────────
# TIMETABLE
# ─────────────────────────────────────────────
_DEFAULT_TIMETABLE_SLOTS = [
    {'session_num': 1, 'day': 'Friday',   'time_start': '20:00', 'time_end': '22:00', 'day_offset': 0},
    {'session_num': 2, 'day': 'Saturday', 'time_start': '09:00', 'time_end': '11:00', 'day_offset': 1},
    {'session_num': 3, 'day': 'Sunday',   'time_start': '09:00', 'time_end': '11:00', 'day_offset': 2},
]

_DAY_INDEX = {
    'Monday': 0, 'Tuesday': 1, 'Wednesday': 2, 'Thursday': 3,
    'Friday': 4, 'Saturday': 5, 'Sunday': 6,
}


def _time_label(value):
    if not value:
        return ''
    try:
        return datetime.strptime(value, '%H:%M').strftime('%-I:%M %p')
    except ValueError:
        return value


def _time_duration_minutes(start, end):
    try:
        s = datetime.strptime(start, '%H:%M')
        e = datetime.strptime(end, '%H:%M')
        minutes = int((e - s).total_seconds() // 60)
        return minutes if minutes > 0 else 60
    except Exception:
        return 60


def _day_offset(day_name, start_date=None):
    if not start_date:
        return {'Friday': 0, 'Saturday': 1, 'Sunday': 2}.get(day_name, _DAY_INDEX.get(day_name, 0))
    return (_DAY_INDEX.get(day_name, start_date.weekday()) - start_date.weekday()) % 7


def _scope_for_timetable(course, cohort_id=None):
    cohort = None
    if cohort_id:
        cohort = Cohort.query.filter_by(id=int(cohort_id), course_id=course.id).first_or_404()
    return {
        'cohort': cohort,
        'start_date': cohort.start_date if cohort and cohort.start_date else course.start_date,
        'current_week': cohort.current_session if cohort else course.current_session,
    }


def _cohort_schedule_slots(cohort):
    if not cohort or not cohort.schedule:
        return []
    try:
        raw_slots = _json_mod.loads(cohort.schedule)
    except Exception:
        return []
    slots = []
    for i, slot in enumerate(raw_slots, start=1):
        day = slot.get('day') or 'Friday'
        slots.append({
            'session_num': i,
            'day': day,
            'time_start': slot.get('start') or '20:00',
            'time_end': slot.get('end') or '22:00',
            'day_offset': None,
        })
    return slots


def _build_timetable(course, cohort_id=None, weeks=None, start_week=1, include_blank=True):
    from datetime import timedelta, date as date_type
    scope = _scope_for_timetable(course, cohort_id)
    cohort = scope['cohort']
    start_date = scope['start_date']
    current_week = scope['current_week']
    max_week = course.total_sessions
    end_week = min(max_week, start_week + weeks - 1) if weeks else max_week
    start_week = max(1, min(start_week, max_week))
    slots = _cohort_schedule_slots(cohort) or _DEFAULT_TIMETABLE_SLOTS
    shared_rows = TimetableSession.query.filter_by(course_id=course.id, cohort_id=None).all()
    scoped_rows = []
    if cohort:
        scoped_rows = TimetableSession.query.filter_by(course_id=course.id, cohort_id=cohort.id).all()
    shared = {(s.week, s.session_num): s for s in shared_rows}
    scoped = {(s.week, s.session_num): s for s in scoped_rows}
    query = shared_rows + scoped_rows
    today = date_type.today()
    weeks_out = []
    for w in range(start_week, end_week + 1):
        nums = sorted({slot['session_num'] for slot in slots} |
                      {s.session_num for s in query if s.week == w})
        sessions = []
        for snum in nums:
            base = next((slot for slot in slots if slot['session_num'] == snum), None) or {
                'session_num': snum, 'day': 'Friday', 'time_start': '20:00', 'time_end': '22:00', 'day_offset': 0
            }
            shared_s = shared.get((w, snum))
            scoped_s = scoped.get((w, snum))
            db_s = scoped_s or shared_s
            timing_s = scoped_s or shared_s
            day_name = timing_s.day_name if timing_s and timing_s.day_name else base['day']
            time_start = timing_s.time_start if timing_s and timing_s.time_start else base['time_start']
            time_end = timing_s.time_end if timing_s and timing_s.time_end else base['time_end']
            day_offset = _day_offset(day_name, start_date)
            if start_date:
                sd = start_date + timedelta(weeks=w - 1, days=day_offset)
                date_str = sd.strftime('%d %b %Y')
                date_iso = sd.strftime('%Y-%m-%d')
                is_past = sd < today
                is_today = sd == today
            else:
                date_str = date_iso = None
                is_past = is_today = False
            topic = shared_s.topic if shared_s else None
            notes = shared_s.notes if shared_s else None
            if not include_blank and not topic:
                continue
            sessions.append({
                'id': db_s.id if db_s else None,
                'session_num': snum,
                'day': day_name,
                'date': date_str,
                'date_iso': date_iso,
                'time_start': time_start,
                'time_start_display': _time_label(time_start),
                'time_end': time_end,
                'time_end_display': _time_label(time_end),
                'topic': topic,
                'notes': notes,
                'is_past': is_past,
                'is_today': is_today,
                'duration_minutes': _time_duration_minutes(time_start, time_end),
            })
        weeks_out.append({'week': w, 'sessions': sessions})
    return {
        'weeks': weeks_out,
        'current_week': current_week,
        'start_date': start_date.strftime('%Y-%m-%d') if start_date else None,
        'cohort_id': cohort.id if cohort else None,
        'cohort_name': cohort.name if cohort else '',
    }


@app.route('/api/courses/<int:cid>/timetable')
@login_required
def api_get_timetable(cid):
    if not enrolled_or_staff(cid):
        return jsonify({'error': 'Not enrolled'}), 403
    course = Course.query.get_or_404(cid)
    cohort_id = request.args.get('cohort_id') or None
    return jsonify(_build_timetable(course, cohort_id=cohort_id))


@app.route('/api/courses/<int:cid>/timetable', methods=['PUT'])
@login_required
def api_save_timetable_session(cid):
    if current_user.role not in ('teacher', 'admin'):
        return jsonify({'error': 'Teachers only'}), 403
    data    = request.get_json()
    week    = int(data.get('week'))
    cohort_id = data.get('cohort_id') or None
    snum    = data.get('session_num')
    topic   = (data.get('topic')   or '').strip()
    notes   = (data.get('notes')   or '').strip()
    day_name = data.get('day') or data.get('day_name') or 'Friday'
    time_start = data.get('time_start') or '20:00'
    time_end = data.get('time_end') or '22:00'
    day_offset = data.get('day_offset')
    if day_offset is None:
        course = Course.query.get_or_404(cid)
        cohort = Cohort.query.filter_by(id=int(cohort_id), course_id=cid).first() if cohort_id else None
        base_date = cohort.start_date if cohort and cohort.start_date else course.start_date
        day_offset = _day_offset(day_name, base_date)
    if cohort_id:
        Cohort.query.filter_by(id=int(cohort_id), course_id=cid).first_or_404()
    if not snum:
        max_num = db.session.query(db.func.max(TimetableSession.session_num)).filter_by(
            course_id=cid, cohort_id=int(cohort_id) if cohort_id else None, week=week
        ).scalar() or 0
        snum = max(max_num + 1, 4)
    snum = int(snum)
    shared_s = TimetableSession.query.filter_by(
        course_id=cid, cohort_id=None, week=week, session_num=snum
    ).first()
    if shared_s:
        shared_s.topic = topic
        shared_s.notes = notes
    else:
        shared_s = TimetableSession(
            course_id=cid, cohort_id=None, week=week, session_num=snum,
            day_name=day_name if not cohort_id else None,
            time_start=time_start if not cohort_id else None,
            time_end=time_end if not cohort_id else None,
            day_offset=int(day_offset) if not cohort_id else 0,
            topic=topic, notes=notes
        )
        db.session.add(shared_s)
    if not cohort_id:
        db.session.commit()
        return jsonify({'ok': True})
    s = TimetableSession.query.filter_by(
        course_id=cid, cohort_id=int(cohort_id), week=week, session_num=snum
    ).first()
    if s:
        s.day_name = day_name; s.time_start = time_start; s.time_end = time_end; s.day_offset = int(day_offset)
    else:
        s = TimetableSession(
            course_id=cid, cohort_id=int(cohort_id),
            week=week, session_num=snum, day_name=day_name,
            time_start=time_start, time_end=time_end, day_offset=int(day_offset),
            topic=None, notes=None
        )
        db.session.add(s)
    db.session.commit()
    return jsonify({'ok': True})


@app.route('/api/courses/<int:cid>/start_date', methods=['PUT'])
@login_required
def api_set_start_date(cid):
    if current_user.role not in ('teacher', 'admin'):
        return jsonify({'error': 'Teachers only'}), 403
    data     = request.get_json()
    date_str = data.get('start_date', '')
    course   = Course.query.get_or_404(cid)
    if date_str:
        course.start_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        db.session.commit()
    return jsonify({'ok': True, 'start_date': date_str})


# ─────────────────────────────────────────────
# A5 — Material publish/schedule/reorder
# ─────────────────────────────────────────────
@app.route('/api/materials/<int:mid>/publish', methods=['PUT'])
@teacher_required
def api_material_publish(mid):
    mat = Material.query.get_or_404(mid)
    mat.is_published = not (mat.is_published if mat.is_published is not None else True)
    db.session.commit()
    return jsonify({'material': mat.to_dict()})


@app.route('/api/materials/<int:mid>/schedule', methods=['PUT'])
@teacher_required
def api_material_schedule(mid):
    mat = Material.query.get_or_404(mid)
    data = request.get_json()
    publish_at_str = data.get('publish_at', '')
    if publish_at_str:
        for fmt in ('%Y-%m-%dT%H:%M', '%Y-%m-%d'):
            try:
                mat.publish_at = datetime.strptime(publish_at_str, fmt)
                break
            except ValueError:
                continue
    else:
        mat.publish_at = None
    db.session.commit()
    return jsonify({'material': mat.to_dict()})


@app.route('/api/materials/<int:mid>/order', methods=['PUT'])
@teacher_required
def api_material_order(mid):
    mat = Material.query.get_or_404(mid)
    data = request.get_json()
    mat.order_index = int(data.get('order_index', 0))
    db.session.commit()
    return jsonify({'material': mat.to_dict()})


# ─────────────────────────────────────────────
# A6 — Analytics CSV export + login activity
# ─────────────────────────────────────────────
@app.route('/api/admin/analytics/export')
@admin_required
def admin_analytics_export():
    course_id = request.args.get('course_id', type=int)
    export_type = request.args.get('type', 'students')

    output = io.StringIO()
    writer = csv.writer(output)

    if export_type == 'students':
        writer.writerow(['Name', 'Email', 'Phone', 'IC Number', 'Enrolled At', 'Payment Status', 'Last Login'])
        q = Enrollment.query
        if course_id:
            q = q.filter_by(course_id=course_id)
        for e in q.all():
            s = e.student
            writer.writerow([
                s.name, s.email, s.phone or '', s.ic_number or '',
                e.enrolled_at.strftime('%Y-%m-%d'),
                e.payment_status or '',
                s.last_login.strftime('%Y-%m-%d %H:%M') if s.last_login else ''
            ])
    elif export_type == 'submissions':
        writer.writerow(['Student', 'Email', 'Assignment', 'Session', 'Submitted At', 'Score', 'Max Points', 'Feedback'])
        q = Submission.query.join(Assignment)
        if course_id:
            q = q.filter(Assignment.course_id == course_id)
        for sub in q.all():
            writer.writerow([
                sub.student.name, sub.student.email,
                sub.assignment.title, sub.assignment.session,
                sub.submitted_at.strftime('%Y-%m-%d %H:%M'),
                sub.score or '', sub.assignment.max_points,
                sub.feedback or ''
            ])
    elif export_type == 'attendance':
        if not course_id:
            return jsonify({'error': 'course_id required for attendance export'}), 400
        course = Course.query.get_or_404(course_id)
        week_headers = [f'Session {w}' for w in range(1, course.current_session + 1)]
        writer.writerow(['Student', 'Email'] + week_headers + ['Present', 'Absent', 'Late'])
        enrollments = Enrollment.query.filter_by(course_id=course_id).all()
        att_records = Attendance.query.filter_by(course_id=course_id).all()
        att_map = {(a.student_id, a.session): a.status for a in att_records}
        for e in enrollments:
            s = e.student
            week_statuses = [att_map.get((s.id, w), 'absent') for w in range(1, course.current_session + 1)]
            present = week_statuses.count('present')
            absent  = week_statuses.count('absent')
            late    = week_statuses.count('late')
            writer.writerow([s.name, s.email] + week_statuses + [present, absent, late])

    output.seek(0)
    from flask import Response
    filename = f'export_{export_type}_{course_id or "all"}.csv'
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename={filename}'}
    )


@app.route('/api/admin/analytics/login_activity')
@admin_required
def admin_login_activity():
    course_id = request.args.get('course_id', type=int)
    if course_id:
        student_ids = [e.student_id for e in Enrollment.query.filter_by(course_id=course_id).all()]
        logs = LoginLog.query.filter(LoginLog.user_id.in_(student_ids))\
            .order_by(LoginLog.login_at.desc()).limit(30).all()
    else:
        logs = LoginLog.query.order_by(LoginLog.login_at.desc()).limit(30).all()
    return jsonify([l.to_dict() for l in logs])


# ─────────────────────────────────────────────
# A8+S10 — Certificates
# ─────────────────────────────────────────────
@app.route('/api/admin/certificates', methods=['GET', 'POST'])
@teacher_required
def admin_certificates():
    if request.method == 'GET':
        query = Certificate.query
        if current_user.role == 'teacher':
            course_ids = teacher_manageable_course_ids()
            if not course_ids:
                return jsonify([])
            query = query.filter(Certificate.course_id.in_(course_ids))
        certs = query.order_by(Certificate.issued_at.desc()).all()
        return jsonify([c.to_dict() for c in certs])
    # POST
    data       = request.get_json() or {}
    student_ids = _certificate_student_ids(data)
    course_id  = data.get('course_id')
    workshop_id = data.get('workshop_id')
    target_type = data.get('target_type') or ('workshop' if workshop_id else 'course')
    blank_name = bool(data.get('blank_name'))
    send_email_now = bool(data.get('send_email', True))
    certificate_date, date_err = _parse_certificate_date(data)
    if date_err:
        return jsonify({'error': date_err}), 400
    if certificate_date and certificate_date > datetime.utcnow().date():
        send_email_now = False  # issued ahead of graduation: email once the date arrives
    if target_type == 'workshop':
        if not workshop_id or (not blank_name and not student_ids):
            return jsonify({'error': 'workshop_id required; student_id required unless blank_name is true'}), 400
        if not teacher_can_manage_workshop(workshop_id):
            return jsonify({'error': 'Forbidden'}), 403
        workshop = Workshop.query.get_or_404(workshop_id)
        course_id = certificate_course_for_workshop(workshop).id
    else:
        if not course_id or (not blank_name and not student_ids):
            return jsonify({'error': 'course_id required; student_id required unless blank_name is true'}), 400
        if not teacher_can_manage_course(course_id):
            return jsonify({'error': 'Forbidden'}), 403
    if blank_name:
        qty, qty_err = _certificate_quantity(data)
        if qty_err:
            msg, status = qty_err
            return jsonify({'error': msg}), status
        certs = []
        for _ in range(qty):
            cert, err = issue_blank_name_certificate_for(course_id, certificate_date=certificate_date)
            if err:
                msg, status = err
                return jsonify({'error': msg, 'certificates': [c.to_dict() for c in certs]}), status
            certs.append(cert)
        return jsonify({
            'certificate': certs[0].to_dict(),
            'certificates': [c.to_dict() for c in certs],
            'count': len(certs)
        }), 201

    # Named certificates: one or many students. A student who already has a
    # certificate for this course is skipped (their existing certificate is kept as-is).
    if len(student_ids) > 200:
        return jsonify({'error': 'You can issue at most 200 certificates at a time'}), 400
    issued, skipped, failed = [], [], []
    for sid in student_ids:
        existing = Certificate.query.filter_by(student_id=sid, course_id=course_id).first()
        if existing:
            skipped.append(existing)
            continue
        if target_type == 'workshop':
            cert, err = issue_workshop_certificate_for(sid, workshop_id, send_email_now=send_email_now,
                                                       certificate_date=certificate_date)
        else:
            cert, err = issue_certificate_for(sid, course_id, send_email_now=send_email_now,
                                              certificate_date=certificate_date)
        if err:
            student = User.query.get(sid)
            failed.append({'student_id': sid, 'student_name': student.name if student else '', 'error': err[0]})
        else:
            issued.append(cert)
    if not issued and not skipped and failed:
        return jsonify({'error': failed[0]['error'], 'failed': failed}), 400
    all_certs = issued + skipped
    return jsonify({
        'certificate': all_certs[0].to_dict() if all_certs else None,
        'certificates': [c.to_dict() for c in issued],
        'skipped': [c.to_dict() for c in skipped],
        'failed': failed,
        'count': len(issued)
    }), 201


def _certificate_student_ids(data):
    """Accept either `student_ids` (list) or a single `student_id`; returns unique ints in order."""
    raw = data.get('student_ids')
    if not isinstance(raw, list):
        raw = [data.get('student_id')] if data.get('student_id') else []
    ids = []
    for value in raw:
        try:
            sid = int(value)
        except (TypeError, ValueError):
            continue
        if sid not in ids:
            ids.append(sid)
    return ids


def _parse_certificate_date(data):
    """Optional `certificate_date` (YYYY-MM-DD): the date printed on the certificate."""
    raw = data.get('certificate_date')
    raw = raw.strip() if isinstance(raw, str) else ''
    if not raw:
        return None, None
    try:
        return datetime.strptime(raw, '%Y-%m-%d').date(), None
    except ValueError:
        return None, 'certificate_date must be in YYYY-MM-DD format'


@app.route('/api/admin/certificates/send', methods=['POST'])
@teacher_required
def admin_send_certificate_emails_bulk():
    """Email several certificates at once (e.g. on graduation day)."""
    data = request.get_json(silent=True) or {}
    ids = []
    for raw_id in data.get('ids') or []:
        try:
            cert_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        if cert_id not in ids:
            ids.append(cert_id)
    if not ids:
        return jsonify({'error': 'Select at least one certificate'}), 400
    if len(ids) > 200:
        return jsonify({'error': 'You can email at most 200 certificates at a time'}), 400
    certs = Certificate.query.filter(Certificate.id.in_(ids)).all()
    for cert in certs:
        if not teacher_can_manage_course(cert.course_id):
            return jsonify({'error': 'Forbidden'}), 403
    sent, skipped = [], []
    for cert in certs:
        if not cert.student:
            skipped.append({'id': cert.id, 'cert_number': cert.cert_number, 'reason': 'No name on certificate'})
        elif not cert.student.email:
            skipped.append({'id': cert.id, 'cert_number': cert.cert_number, 'reason': 'Student has no email address'})
        elif not cert.is_released:
            skipped.append({'id': cert.id, 'cert_number': cert.cert_number,
                            'reason': f'Certificate date is {cert.display_date.strftime("%d %b %Y")}'})
        elif not send_certificate_email(cert):
            skipped.append({'id': cert.id, 'cert_number': cert.cert_number, 'reason': 'Email could not be sent'})
        else:
            sent.append(cert.id)
    return jsonify({'sent': len(sent), 'sent_ids': sent, 'skipped': skipped})


@app.route('/api/admin/certificates/<int:cert_id>', methods=['DELETE'])
@teacher_required
def admin_delete_certificate(cert_id):
    cert = Certificate.query.get_or_404(cert_id)
    if not teacher_can_manage_course(cert.course_id):
        return jsonify({'error': 'Forbidden'}), 403
    db.session.delete(cert)
    db.session.commit()
    return jsonify({'ok': True, 'deleted': cert_id})


@app.route('/api/admin/certificates/<int:cert_id>/send', methods=['POST'])
@teacher_required
def admin_send_certificate_email(cert_id):
    cert = Certificate.query.get_or_404(cert_id)
    if not teacher_can_manage_course(cert.course_id):
        return jsonify({'error': 'Forbidden'}), 403
    if not cert.student:
        return jsonify({'error': 'Blank-name certificates are not linked to a student'}), 400
    if not cert.student.email:
        return jsonify({'error': 'Student has no email address'}), 400
    if not send_certificate_email(cert):
        return jsonify({'error': 'Email could not be sent. Check email configuration.'}), 500
    return jsonify({'ok': True, 'certificate': cert.to_dict()})


def _static_image_data_url(relative_path, mime='image/png'):
    try:
        path = os.path.join(app.static_folder or '', relative_path.replace('/', os.sep))
        with open(path, 'rb') as f:
            encoded = base64.b64encode(f.read()).decode('ascii')
        return f'data:{mime};base64,{encoded}'
    except Exception as exc:
        app.logger.warning('Could not inline static image %s: %s', relative_path, exc)
        return ''


# Certificate PDF geometry mirrors templates/certificate.html: both lay the page out on a
# 1123 x 794 px (A4 landscape) grid, use the bundled fonts in static/fonts and the same
# static/img/cert_template.png background, so the HTML preview, print and PDF match.
_CERT_FONT_FILES = {
    'CC-Allura':           ('Allura-Regular.ttf',   0.80, 0.45),
    'CC-Serif':            ('LibreBaskerville.ttf', 0.97, 0.27),
    'CC-Poppins':          ('Poppins-Regular.ttf',  1.05, 0.35),
    'CC-Poppins-Medium':   ('Poppins-Medium.ttf',   1.05, 0.35),
    'CC-Poppins-SemiBold': ('Poppins-SemiBold.ttf', 1.05, 0.35),
}
_CERT_FONT_FALLBACK = {
    'CC-Allura': 'Times-Italic', 'CC-Serif': 'Times-Roman', 'CC-Poppins': 'Helvetica',
    'CC-Poppins-Medium': 'Helvetica', 'CC-Poppins-SemiBold': 'Helvetica-Bold',
}
_cert_fonts_ready = {}


def _certificate_fonts():
    """Register the certificate fonts once; falls back to built-in faces if a file is missing."""
    if _cert_fonts_ready:
        return _cert_fonts_ready
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    for name, (filename, asc, desc) in _CERT_FONT_FILES.items():
        try:
            path = os.path.join(app.static_folder or '', 'fonts', filename)
            pdfmetrics.registerFont(TTFont(name, path))
            _cert_fonts_ready[name] = (name, asc, desc)
        except Exception as exc:
            app.logger.warning('Could not load certificate font %s: %s', filename, exc)
            _cert_fonts_ready[name] = (_CERT_FONT_FALLBACK[name], 0.9, 0.25)
    return _cert_fonts_ready


def _certificate_pdf_bytes(cert, verify_url, cert_data=None):
    from reportlab.lib.pagesizes import landscape, A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas
    import qrcode

    cert_data = cert_data or cert.to_dict()
    cert_number = cert_data.get('cert_number') or getattr(cert, 'cert_number', '') or ''
    student_name = (cert_data.get('student_name') or '').strip()
    course_title = (cert_data.get('course_title') or '').strip()
    if not course_title and getattr(cert, 'course', None):
        course_title = cert.course.title or ''
    issued_label = ''
    if getattr(cert, 'display_date', None):
        issued_label = cert.display_date.strftime('%d %B %Y')
    elif cert_data.get('issued_at'):
        issued_label = str(cert_data['issued_at'])

    fonts = _certificate_fonts()
    DARK, TURQ, INK = '#006B59', '#00DCB4', '#101010'  # logo teal family; matches certificate.html

    buf = io.BytesIO()
    width, height = landscape(A4)
    S = width / 1123.0                      # px (design grid) -> pt
    c = canvas.Canvas(buf, pagesize=(width, height))

    def Y(px):
        return height - px * S

    def sw(font, size, text, spacing=0.0):
        """Width in px of `text`, including trailing letter-spacing like a browser."""
        return stringWidth(text, fonts[font][0], size * S) / S + spacing * len(text)

    def baseline(top, font, size, line_height):
        """Baseline y (px) of a line whose box starts at `top` with the given line-height (px)."""
        _, asc, desc = fonts[font]
        return top + (line_height - (asc + desc) * size) / 2 + asc * size

    def draw(x, base, text, font, size, color, spacing=0.0):
        t = c.beginText()
        t.setTextOrigin(x * S, Y(base))
        t.setFont(fonts[font][0], size * S)
        t.setCharSpace(spacing * S)
        t.setFillColor(color)
        t.textOut(text)
        c.drawText(t)

    def draw_centered(cx, base, text, font, size, color, spacing=0.0, visible=True):
        """Centre on cx. visible=True centres the ink (trailing spacing cancelled, as the
        template does for the heading); False centres the full box like a plain block."""
        w = sw(font, size, text, spacing) - (spacing if visible else 0)
        draw(cx - w / 2, base, text, font, size, color, spacing)

    def rule(x1, x2, y, thickness, color):
        c.setStrokeColor(color)
        c.setLineWidth(thickness * S)
        c.line(x1 * S, Y(y), x2 * S, Y(y))

    def wrap_lines(text, font, size, spacing, max_w):
        lines, line = [], ''
        for word in text.split():
            trial = (line + ' ' + word).strip()
            if line and sw(font, size, trial, spacing) > max_w:
                lines.append(line)
                line = word
            else:
                line = trial
        if line:
            lines.append(line)
        return lines

    # Background: supplied template artwork (waves, thin border, corner brackets) in cert_template.png
    c.setFillColor('white')
    c.rect(0, 0, width, height, stroke=0, fill=1)
    try:
        bg_path = os.path.join(app.static_folder or '', 'img', 'cert_template.png')
        c.drawImage(bg_path, 0, 0, width=width, height=height, mask='auto')
    except Exception as exc:
        app.logger.warning('Could not render certificate background: %s', exc)

    # Logo (existing asset, aspect ratio preserved)
    try:
        logo_path = os.path.join(app.static_folder or '', 'img', 'logo_full.png')
        logo_w = 320
        logo_h = logo_w * 514 / 3229
        c.drawImage(logo_path, (1123 - logo_w) / 2 * S, Y(96 + logo_h), width=logo_w * S,
                    height=logo_h * S, preserveAspectRatio=True, mask='auto')
    except Exception as exc:
        app.logger.warning('Could not render certificate logo: %s', exc)
        draw_centered(561.5, 130, 'codencode.my', 'CC-Poppins-SemiBold', 32, INK, visible=False)

    # Heading + decorative rules
    head, head_sp = 'CERTIFICATE', 36 * 0.2
    head_w = sw('CC-Serif', 36, head, head_sp) - head_sp
    head_base = baseline(214, 'CC-Serif', 36, 36 * 1.2)
    draw_centered(561.5, head_base, head, 'CC-Serif', 36, INK, head_sp)
    rule(561.5 - head_w / 2 - 30 - 84, 561.5 - head_w / 2 - 30, 214 + 36 * 1.2 / 2, 1.5, DARK)
    rule(561.5 + head_w / 2 + 30, 561.5 + head_w / 2 + 30 + 84, 214 + 36 * 1.2 / 2, 1.5, DARK)
    draw_centered(561.5, baseline(266, 'CC-Poppins-SemiBold', 17, 17 * 1.5), 'OF ACHIEVEMENT',
                  'CC-Poppins-SemiBold', 17, TURQ, 17 * 0.42)

    has_name = bool(student_name)
    if has_name:
        draw_centered(561.5, baseline(312, 'CC-Serif', 19, 19 * 1.4), 'This certifies that',
                      'CC-Serif', 19, INK, visible=False)

        # Participant name: shrink to fit, wrap onto two lines only when very long
        name_size = 100.0
        lines = [student_name]
        while sw('CC-Allura', name_size, student_name) > 641 and name_size > 64:
            name_size -= 2
        if sw('CC-Allura', name_size, student_name) > 641:
            while name_size > 30:
                lines = wrap_lines(student_name, 'CC-Allura', name_size, 0, 641)
                if (max(sw('CC-Allura', name_size, ln) for ln in lines) <= 641
                        and len(lines) * name_size <= 124):
                    break
                name_size -= 2
            lines = wrap_lines(student_name, 'CC-Allura', name_size, 0, 641)
        line_h = name_size * (1.0 if len(lines) > 1 else 1.1)
        block_top = 338 + (130 - line_h * len(lines)) / 2
        for i, ln in enumerate(lines):
            draw_centered(561.5, baseline(block_top + i * line_h, 'CC-Allura', name_size, line_h),
                          ln, 'CC-Allura', name_size, INK, visible=False)
        rule(241, 882, 465 + 0.75, 1.5, DARK)
        draw_centered(561.5, baseline(487, 'CC-Serif', 20, 20 * 1.4),
                      'has successfully completed the course', 'CC-Serif', 20, INK, visible=False)
        course_top, course_size0 = 520, 36
    else:
        draw_centered(561.5, baseline(360, 'CC-Serif', 20, 20 * 1.4),
                      'For successful completion of', 'CC-Serif', 20, INK, visible=False)
        course_top, course_size0 = 420, 44

    # Course title: uppercase, shrink to fit, then wrap
    course_text = (course_title or 'Course').upper()
    csize = float(course_size0)
    while sw('CC-Poppins-SemiBold', csize, course_text, csize * 0.04) > 801 and csize > 26:
        csize -= 2
    course_lines = [course_text]
    if sw('CC-Poppins-SemiBold', csize, course_text, csize * 0.04) > 801:
        csize = min(csize, 30)
        course_lines = wrap_lines(course_text, 'CC-Poppins-SemiBold', csize, csize * 0.04, 801)
    for i, ln in enumerate(course_lines):
        draw_centered(561.5, baseline(course_top + i * csize * 1.2, 'CC-Poppins-SemiBold', csize, csize * 1.2),
                      ln, 'CC-Poppins-SemiBold', csize, DARK, csize * 0.04, visible=False)

    # Footer - left: date + certificate number
    label_h = 10.5 * 1.5

    def label(x, top, text):
        draw(x, baseline(top, 'CC-Poppins-Medium', 10.5, label_h), text.upper(),
             'CC-Poppins-Medium', 10.5, '#3a3a3a', 10.5 * 0.22)

    label(94, 580, 'Date Issued')
    date_top = 580 + label_h + 6
    draw(94, baseline(date_top, 'CC-Poppins', 17, 17 * 1.5), issued_label, 'CC-Poppins', 17, INK)
    label2_top = date_top + 17 * 1.5 + 20
    label(94, label2_top, 'Certificate No.')
    badge_top = label2_top + label_h + 4
    c.setStrokeColor(TURQ)
    c.setLineWidth(1.5 * S)
    c.rect((94 + 0.75) * S, Y(badge_top + 47 - 0.75), (154 - 1.5) * S, (47 - 1.5) * S, stroke=1, fill=0)
    draw_centered(94 + 77, baseline(badge_top + 1.5 + 7, 'CC-Poppins-SemiBold', 20, 30),
                  cert_number, 'CC-Poppins-SemiBold', 20, DARK, visible=False)

    # Footer - centre: signature, signatory and designation
    try:
        sig_path = os.path.join(app.static_folder or '', 'img', 'signature.png')
        c.drawImage(sig_path, (562 - 85) * S, Y(590 + 68.5 - 4), width=170 * S, height=66 * S,
                    preserveAspectRatio=True, anchor='c', mask='auto')
    except Exception as exc:
        app.logger.warning('Could not render certificate signature: %s', exc)
    rule(431, 693, 590 + 70 - 0.75, 1.5, INK)
    draw_centered(562, baseline(670, 'CC-Poppins-SemiBold', 17, 17 * 1.25), 'Natasya Khoo',
                  'CC-Poppins-SemiBold', 17, INK, visible=False)
    draw_centered(562, baseline(670 + 17 * 1.25 + 2, 'CC-Poppins', 14, 14 * 1.5), 'Managing Director',
                  'CC-Poppins', 14, '#444444', visible=False)

    # Footer - right: QR verification
    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_M,
                       box_size=8, border=2)
    qr.add_data(verify_url)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color='#0a3d2a', back_color='white')
    qr_buf = io.BytesIO()
    qr_img.save(qr_buf, format='PNG')
    qr_buf.seek(0)
    draw_centered(884, baseline(576, 'CC-Poppins-Medium', 10.5, label_h), 'SCAN TO VERIFY',
                  'CC-Poppins-Medium', 10.5, '#3a3a3a', 10.5 * 0.22)
    qr_top = 576 + label_h + 8
    c.drawImage(ImageReader(qr_buf), (884 - 42 + 4.5) * S, Y(qr_top + 84 - 4.5), width=75 * S, height=75 * S,
                mask='auto')
    c.setStrokeColor(TURQ)
    c.setLineWidth(1.5 * S)
    c.rect((884 - 42 + 0.75) * S, Y(qr_top + 84 - 0.75), (84 - 1.5) * S, (84 - 1.5) * S, stroke=1, fill=0)
    draw_centered(884, baseline(qr_top + 84 + 10, 'CC-Poppins', 12.5, 12.5 * 1.5),
                  f'learn.codencode.my/verify/{cert_number}', 'CC-Poppins', 12.5, DARK, visible=False)

    c.showPage()
    c.save()
    buf.seek(0)
    return buf.getvalue()


@app.route('/api/admin/certificates/download', methods=['POST'])
@teacher_required
def admin_download_certificates_bulk():
    import zipfile

    data = request.get_json(silent=True) or {}
    raw_ids = data.get('ids') or []
    ids = []
    for raw_id in raw_ids:
        try:
            cert_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        if cert_id not in ids:
            ids.append(cert_id)

    if not ids:
        return jsonify({'error': 'Select at least one certificate'}), 400
    if len(ids) > 200:
        return jsonify({'error': 'Bulk download is limited to 200 certificates at a time'}), 400

    certs = Certificate.query.options(
        joinedload(Certificate.student),
        joinedload(Certificate.course)
    ).filter(Certificate.id.in_(ids)).all()
    cert_by_id = {cert.id: cert for cert in certs}
    missing = [cert_id for cert_id in ids if cert_id not in cert_by_id]
    if missing:
        return jsonify({'error': 'One or more selected certificates no longer exist'}), 404

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for cert_id in ids:
            cert = cert_by_id[cert_id]
            if not teacher_can_manage_course(cert.course_id):
                return jsonify({'error': 'Forbidden'}), 403

            cert_data = cert.to_dict()
            cert_number = cert_data.get('cert_number') or f'certificate-{cert.id}'
            verify_url = f'https://learn.codencode.my/verify/{cert_number}'
            parts = [cert_number]
            if cert_data.get('student_name'):
                parts.append(cert_data['student_name'])
            elif cert_data.get('course_title'):
                parts.append(cert_data['course_title'])
            filename = secure_filename(' - '.join(parts)) or f'certificate-{cert.id}'
            pdf = _certificate_pdf_bytes(cert, verify_url, cert_data=cert_data)
            zf.writestr(f'{filename}.pdf', pdf)

    buf.seek(0)
    stamp = datetime.utcnow().strftime('%Y%m%d-%H%M%S')
    return send_file(
        buf,
        mimetype='application/zip',
        as_attachment=True,
        download_name=f'codencode-certificates-{stamp}.zip'
    )


@app.route('/api/admin/certificates/reset', methods=['POST'])
@admin_required
def admin_reset_certificates():
    deleted = Certificate.query.delete()
    db.session.commit()
    return jsonify({
        'deleted': deleted,
        'next_document_number': next_document_number()
    })


@app.route('/api/teacher/certificate-options')
@teacher_required
def teacher_certificate_options():
    course_ids = teacher_manageable_course_ids()
    courses = Course.query.filter(Course.id.in_(course_ids)).order_by(Course.title).all() if course_ids else []
    enrollments = Enrollment.query.filter(Enrollment.course_id.in_(course_ids)).all() if course_ids else []
    workshops = Workshop.query.order_by(Workshop.title).all()

    student_map = {}
    option_rows = []
    for enrollment in enrollments:
        if not enrollment.student or enrollment.student.role != 'student':
            continue
        student_map[enrollment.student.id] = enrollment.student
        option_rows.append({
            'student_id': enrollment.student.id,
            'student_name': enrollment.student.name,
            'course_id': enrollment.course_id,
            'course_title': enrollment.course.title if enrollment.course else ''
        })

    for attendee in WorkshopAttendee.query.join(WorkshopRun).all():
        if not attendee.client or attendee.client.role != 'student':
            continue
        student_map[attendee.client.id] = attendee.client
        if attendee.run and attendee.run.workshop:
            option_rows.append({
                'student_id': attendee.client.id,
                'student_name': attendee.client.name,
                'course_id': f'workshop:{attendee.run.workshop.id}',
                'course_title': attendee.run.workshop.title
            })

    course_options = []
    for c in courses:
        row = c.to_dict()
        row.update({'target_type': 'course', 'target_id': c.id, 'option_value': f'course:{c.id}'})
        course_options.append(row)
    for w in workshops:
        course_options.append({
            'id': f'workshop:{w.id}',
            'title': w.title,
            'description': w.description or '',
            'target_type': 'workshop',
            'target_id': w.id,
            'option_value': f'workshop:{w.id}',
        })

    return jsonify({
        'courses': sorted(course_options, key=lambda row: row['title'].lower()),
        'students': [s.to_dict() for s in sorted(student_map.values(), key=lambda u: u.name.lower())],
        'enrollments': sorted(option_rows, key=lambda row: (row['course_title'].lower(), row['student_name'].lower()))
    })


@app.route('/api/teacher/students', methods=['POST'])
@teacher_required
def teacher_add_student():
    data = request.get_json() or {}
    course_id = data.get('course_id')
    if not course_id:
        return jsonify({'error': 'course_id required'}), 400
    course = Course.query.get_or_404(course_id)
    if not teacher_can_manage_course(course.id):
        return jsonify({'error': 'Forbidden'}), 403

    name = (data.get('name') or '').strip()
    email = (data.get('email') or '').strip().lower()
    if not name or not email:
        return jsonify({'error': 'name and email are required'}), 400

    student = User.query.filter_by(email=email).first()
    created = False
    if student:
        if student.role != 'student':
            return jsonify({'error': 'Email belongs to a non-student account'}), 409
    else:
        plain_pw = data.get('password') or _DEFAULT_STUDENT_PASSWORD
        student = User(
            name=standards.tidy_name(name),
            email=email,
            role='student',
            phone=standards.clean_phone(data.get('phone')),
            ic_number=(data.get('ic_number') or '').strip(),
            language_pref=data.get('language_pref', 'en'),
        )
        student.set_password(plain_pw)
        student.temp_password = plain_pw
        db.session.add(student)
        db.session.flush()
        created = True

    if course.teacher_id is None and current_user.role == 'teacher':
        course.teacher_id = current_user.id

    enrollment = Enrollment.query.filter_by(
        student_id=student.id, course_id=course.id
    ).first()
    if not enrollment:
        enrollment = Enrollment(
            student_id=student.id,
            course_id=course.id,
            payment_status=data.get('payment_status', 'pending'),
            payment_remarks=data.get('payment_remarks', ''),
            class_timing=data.get('class_timing', ''),
            class_format=data.get('class_format', ''),
            cohort_id=data.get('cohort_id') or None,
        )
        db.session.add(enrollment)

    db.session.commit()
    return jsonify({
        'student': student.to_dict(),
        'enrollment': enrollment.to_dict(),
        'created': created
    }), 201


@app.route('/api/teacher/certificates', methods=['POST'])
@teacher_required
def teacher_issue_certificate():
    data = request.get_json() or {}
    student_id = data.get('student_id')
    course_id = data.get('course_id')
    blank_name = bool(data.get('blank_name'))
    send_email_now = bool(data.get('send_email', True))
    certificate_date, date_err = _parse_certificate_date(data)
    if date_err:
        return jsonify({'error': date_err}), 400
    if certificate_date and certificate_date > datetime.utcnow().date():
        send_email_now = False  # issued ahead of graduation: email once the date arrives
    if not course_id or (not blank_name and not student_id):
        return jsonify({'error': 'course_id required; student_id required unless blank_name is true'}), 400
    if not teacher_can_manage_course(course_id):
        return jsonify({'error': 'Forbidden'}), 403
    if blank_name:
        qty, qty_err = _certificate_quantity(data)
        if qty_err:
            msg, status = qty_err
            return jsonify({'error': msg}), status
        certs = []
        for _ in range(qty):
            cert, err = issue_blank_name_certificate_for(course_id, certificate_date=certificate_date)
            if err:
                msg, status = err
                return jsonify({'error': msg, 'certificates': [c.to_dict() for c in certs]}), status
            certs.append(cert)
        return jsonify({
            'certificate': certs[0].to_dict(),
            'certificates': [c.to_dict() for c in certs],
            'count': len(certs)
        }), 201

    cert, err = issue_certificate_for(student_id, course_id, send_email_now=send_email_now,
                                      certificate_date=certificate_date)
    if err:
        msg, status = err
        return jsonify({'error': msg}), status
    return jsonify({'certificate': cert.to_dict()}), 201


@app.route('/api/certificates/me')
@login_required
def my_certificates():
    certs = Certificate.query.filter_by(student_id=current_user.id)\
        .order_by(Certificate.issued_at.desc()).all()
    # Certificates issued ahead of graduation stay hidden until their certificate date.
    return jsonify([c.to_dict() for c in certs if c.is_released])


@app.route('/api/certificates/<int:cert_id>/download')
@login_required
def download_certificate(cert_id):
    from flask import render_template
    cert = Certificate.query.get_or_404(cert_id)
    if current_user.role == 'student' and cert.student_id != current_user.id:
        return jsonify({'error': 'Forbidden'}), 403
    if current_user.role == 'student' and not cert.is_released:
        return jsonify({'error': 'This certificate is not available yet'}), 403
    if current_user.role == 'teacher' and not teacher_can_manage_course(cert.course_id):
        return jsonify({'error': 'Forbidden'}), 403

    verify_url = f'https://learn.codencode.my/verify/{cert.cert_number}'
    qr_b64 = ''
    try:
        import qrcode, base64 as _b64, io as _io
        qr = qrcode.QRCode(version=1,
                           error_correction=qrcode.constants.ERROR_CORRECT_M,
                           box_size=4, border=3)
        qr.add_data(verify_url)
        qr.make(fit=True)
        img = qr.make_image(fill_color='#0a3d2a', back_color='white')
        buf = _io.BytesIO()
        img.save(buf, format='PNG')
        qr_b64 = _b64.b64encode(buf.getvalue()).decode()
    except Exception as exc:
        app.logger.warning('QR generation failed for cert %s: %s', cert_id, exc)

    html = render_template('certificate.html', cert=cert,
                           qr_b64=qr_b64, verify_url=verify_url)
    return html, 200, {'Content-Type': 'text/html'}


@app.route('/verify/<cert_number>')
def verify_certificate_public(cert_number):
    """Public certificate verification page — no login required."""
    from flask import render_template
    cert = Certificate.query.filter_by(cert_number=cert_number).first()
    return render_template('verify.html', cert=cert, cert_number=cert_number), \
           (200 if cert else 404)


# ─────────────────────────────────────────────
# WORKSHOPS — one-off in-person events (Mount Austin etc.)
# ─────────────────────────────────────────────
_GOOGLE_REVIEW_URL = os.environ.get('GOOGLE_REVIEW_URL', '')


def _qr_png_base64(data: str, fill='#0a3d2a') -> str:
    """Generate a QR code PNG as a base64 data string. Same helper used for
    certificate verification QR codes."""
    import qrcode, base64 as _b64, io as _io
    qr = qrcode.QRCode(version=1, error_correction=qrcode.constants.ERROR_CORRECT_M,
                        box_size=6, border=3)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color=fill, back_color='white')
    buf = _io.BytesIO()
    img.save(buf, format='PNG')
    return _b64.b64encode(buf.getvalue()).decode()


def _find_or_create_client(name, email, phone=None):
    """Find an existing User by email, or create a minimal student-role User
    for a workshop attendee who has never touched the LMS before."""
    email = (email or '').strip().lower()
    if not email:
        return None, 'email is required', None
    user = User.query.filter_by(email=email).first()
    if user:
        repaired = False
        if user.role == 'student' and not user.temp_password and not user.last_login:
            user.set_password(_DEFAULT_STUDENT_PASSWORD)
            user.temp_password = _DEFAULT_STUDENT_PASSWORD
            repaired = True
        if phone and not user.phone:
            user.phone = standards.clean_phone(phone)
        return user, None, {
            'created': False,
            'repaired_login': repaired,
            'login_email': user.email,
            'login_password': user.temp_password if repaired else None,
        }
    user = User(
        name=standards.tidy_name(name) or email,
        email=email,
        role='student',
        phone=standards.clean_phone(phone),
        language_pref='en',
    )
    user.set_password(_DEFAULT_STUDENT_PASSWORD)
    user.temp_password = _DEFAULT_STUDENT_PASSWORD
    db.session.add(user)
    db.session.flush()
    return user, None, {
        'created': True,
        'repaired_login': False,
        'login_email': user.email,
        'login_password': _DEFAULT_STUDENT_PASSWORD,
    }


def _ensure_workshop_client_login(user):
    """Give older never-logged-in workshop student accounts a known LMS password."""
    if not user or user.role != 'student':
        return {
            'created': False,
            'repaired_login': False,
            'login_email': user.email if user else '',
            'login_password': None,
        }
    repaired = False
    if not user.temp_password and not user.last_login:
        user.set_password(_DEFAULT_STUDENT_PASSWORD)
        user.temp_password = _DEFAULT_STUDENT_PASSWORD
        repaired = True
    return {
        'created': False,
        'repaired_login': repaired,
        'login_email': user.email,
        'login_password': user.temp_password if repaired else None,
    }


def repair_workshop_attendee_logins():
    """Repair legacy workshop attendees created before workshop logins were enabled."""
    repaired = 0
    attendee_user_ids = [
        uid for (uid,) in WorkshopAttendee.query.with_entities(WorkshopAttendee.client_id).distinct().all()
    ]
    if not attendee_user_ids:
        return 0
    users = User.query.filter(User.id.in_(attendee_user_ids), User.role == 'student').all()
    for user in users:
        if not user.temp_password and not user.last_login:
            user.set_password(_DEFAULT_STUDENT_PASSWORD)
            user.temp_password = _DEFAULT_STUDENT_PASSWORD
            repaired += 1
    if repaired:
        db.session.commit()
        app.logger.info('Repaired LMS login for %d legacy workshop attendee account(s)', repaired)
    return repaired


def _create_workshop(data):
    title = data['title'].strip()
    description = data.get('description', '')
    duration_hours = float(data.get('duration_hours', 4))
    price_per_pax = float(data['price_per_pax']) if data.get('price_per_pax') not in (None, '') else None

    from sqlalchemy import inspect as _sa_inspect
    insp = _sa_inspect(db.engine)
    workshop_cols = {c['name'] for c in insp.get_columns('workshops')}

    # Production may still have the first workshop schema. It has required
    # columns such as workshop_date that are not part of the current catalogue
    # model, so ORM inserts cannot satisfy its NOT NULL constraints.
    if 'workshop_date' in workshop_cols:
        legacy_defaults = {
            'title': title,
            'description': description,
            'workshop_date': None,
            'start_time': None,
            'end_time': None,
            'format': 'physical',
            'language': 'English',
            'category': 'python',
            'is_active': False,
            'created_at': datetime.utcnow(),
            'updated_at': datetime.utcnow(),
            'duration_hours': duration_hours,
            'price_per_pax': price_per_pax,
        }
        insert_values = {k: v for k, v in legacy_defaults.items() if k in workshop_cols}
        col_sql = ', '.join(insert_values.keys())
        val_sql = ', '.join(f':{k}' for k in insert_values)
        result = db.session.execute(
            text(f'INSERT INTO workshops ({col_sql}) VALUES ({val_sql}) RETURNING id'),
            insert_values
        )
        db.session.commit()
        return Workshop.query.get(result.scalar_one())

    w = Workshop(
        title=title,
        description=description,
        duration_hours=duration_hours,
        price_per_pax=price_per_pax,
    )
    db.session.add(w)
    db.session.commit()
    return w


PREDEFINED_WORKSHOPS = [
    'AI for Automation',
    'AI for HR',
    'AI for Event Management',
    'AI for Workplace',
    'AI for Marketing',
]


def seed_predefined_workshops():
    created, updated = [], []
    for title in PREDEFINED_WORKSHOPS:
        workshop = Workshop.query.filter_by(title=title).first()
        if workshop:
            if workshop.duration_hours != 4:
                workshop.duration_hours = 4
                updated.append(title)
            continue
        _create_workshop({
            'title': title,
            'description': '',
            'duration_hours': 4,
            'price_per_pax': None,
        })
        created.append(title)
    if created or updated:
        db.session.commit()
    if created:
        print(f'Predefined workshops seeded: {", ".join(created)}')
    if updated:
        print(f'Predefined workshops updated to 4 hours: {", ".join(updated)}')


@app.route('/api/admin/workshops', methods=['GET', 'POST'])
@admin_required
def admin_workshops():
    if request.method == 'GET':
        workshops = Workshop.query.order_by(Workshop.title).all()
        return jsonify([w.to_dict() for w in workshops])
    data = request.get_json()
    if not data.get('title'):
        return jsonify({'error': 'title is required'}), 400
    try:
        w = _create_workshop(data)
    except Exception as exc:
        db.session.rollback()
        app.logger.exception('Create workshop failed')
        return jsonify({'error': f'Could not save workshop: {exc}'}), 500
    return jsonify({'workshop': w.to_dict()}), 201


@app.route('/api/admin/workshops/<int:wid>', methods=['PUT', 'DELETE'])
@admin_required
def admin_workshop_detail(wid):
    w = Workshop.query.get_or_404(wid)
    if request.method == 'DELETE':
        db.session.delete(w)
        db.session.commit()
        return jsonify({'ok': True})
    data = request.get_json()
    if data.get('title'): w.title = data['title'].strip()
    if 'description' in data: w.description = data['description']
    if 'duration_hours' in data: w.duration_hours = float(data['duration_hours'])
    if 'price_per_pax' in data:
        w.price_per_pax = float(data['price_per_pax']) if data['price_per_pax'] not in (None, '') else None
    db.session.commit()
    return jsonify({'workshop': w.to_dict()})


@app.route('/api/admin/workshop-runs', methods=['GET'])
@admin_required
def admin_list_workshop_runs():
    """All runs, most recent first — used for the Upcoming Runs view."""
    upcoming_only = request.args.get('upcoming') == '1'
    q = WorkshopRun.query
    if upcoming_only:
        now = datetime.utcnow()
        q = q.filter(db.or_(
            WorkshopRun.start_datetime >= now,
            WorkshopRun.end_datetime >= now
        ))
    runs = q.order_by(WorkshopRun.start_datetime).all()
    return jsonify([r.to_dict() for r in runs])


@app.route('/api/admin/workshops/<int:wid>/runs', methods=['POST'])
@admin_required
def admin_create_workshop_run(wid):
    Workshop.query.get_or_404(wid)
    data = request.get_json()
    if not data.get('start_datetime'):
        return jsonify({'error': 'start_datetime is required'}), 400
    run = WorkshopRun(
        workshop_id=wid,
        start_datetime=datetime.strptime(data['start_datetime'], '%Y-%m-%dT%H:%M'),
        end_datetime=datetime.strptime(data['end_datetime'], '%Y-%m-%dT%H:%M') if data.get('end_datetime') else None,
        venue=data.get('venue', '').strip(),
        capacity=int(data['capacity']) if data.get('capacity') else None,
        price_per_pax=float(data['price_per_pax']) if data.get('price_per_pax') not in (None, '') else None,
        teacher_id=int(data['teacher_id']) if data.get('teacher_id') else None,
        google_review_url=data.get('google_review_url', '').strip(),
        feedback_token=uuid.uuid4().hex[:20],
    )
    db.session.add(run)
    db.session.commit()
    return jsonify({'run': run.to_dict()}), 201


@app.route('/api/admin/workshop-runs/<int:rid>', methods=['GET', 'PUT', 'DELETE'])
@admin_required
def admin_workshop_run_detail(rid):
    run = WorkshopRun.query.get_or_404(rid)
    if request.method == 'DELETE':
        db.session.delete(run)
        db.session.commit()
        return jsonify({'ok': True})
    if request.method == 'GET':
        d = run.to_dict()
        d['attendees'] = [a.to_dict() for a in run.attendees]
        d['feedback'] = [f.to_dict() for f in run.feedback]
        return jsonify(d)
    # PUT
    data = request.get_json()
    if data.get('start_datetime'):
        run.start_datetime = datetime.strptime(data['start_datetime'], '%Y-%m-%dT%H:%M')
    if 'end_datetime' in data:
        run.end_datetime = datetime.strptime(data['end_datetime'], '%Y-%m-%dT%H:%M') if data['end_datetime'] else None
    if 'venue' in data: run.venue = data['venue'].strip()
    if 'capacity' in data: run.capacity = int(data['capacity']) if data['capacity'] else None
    if 'price_per_pax' in data:
        run.price_per_pax = float(data['price_per_pax']) if data['price_per_pax'] not in (None, '') else None
    if 'teacher_id' in data: run.teacher_id = int(data['teacher_id']) if data['teacher_id'] else None
    if 'google_review_url' in data: run.google_review_url = data['google_review_url'].strip()
    db.session.commit()
    return jsonify({'run': run.to_dict()})


@app.route('/api/admin/workshop-runs/<int:rid>/attendees', methods=['POST'])
@admin_required
def admin_add_workshop_attendee(rid):
    run = WorkshopRun.query.get_or_404(rid)
    data = request.get_json()
    client_id = data.get('client_id')
    account = None
    if client_id:
        client = User.query.get_or_404(int(client_id))
        account = _ensure_workshop_client_login(client)
    else:
        client, err, account = _find_or_create_client(data.get('name'), data.get('email'), data.get('phone'))
        if err:
            return jsonify({'error': err}), 400
    existing = WorkshopAttendee.query.filter_by(run_id=rid, client_id=client.id).first()
    if existing:
        return jsonify({'error': f'{client.name} is already registered for this run'}), 409
    price = run.effective_price()
    att = WorkshopAttendee(
        run_id=rid, client_id=client.id,
        payment_amount=price,
    )
    db.session.add(att)
    db.session.commit()
    return jsonify({'attendee': att.to_dict(), 'account': account}), 201


@app.route('/api/admin/workshop-runs/<int:rid>/attendees/<int:aid>', methods=['PUT', 'DELETE'])
@admin_required
def admin_workshop_attendee_detail(rid, aid):
    att = WorkshopAttendee.query.filter_by(id=aid, run_id=rid).first_or_404()
    if request.method == 'DELETE':
        db.session.delete(att)
        db.session.commit()
        return jsonify({'ok': True})
    data = request.get_json()
    if 'attended' in data: att.attended = bool(data['attended'])
    db.session.commit()
    return jsonify({'attendee': att.to_dict()})


@app.route('/api/admin/workshop-runs/<int:rid>/qr')
@admin_required
def admin_workshop_run_qr(rid):
    """Two QR codes for a run: one to the public feedback form, one to the
    Google Business review link (per-run override, else the business default)."""
    run = WorkshopRun.query.get_or_404(rid)
    feedback_url = f'https://learn.codencode.my/feedback/{run.feedback_token}'
    review_url = run.google_review_url or _GOOGLE_REVIEW_URL
    return jsonify({
        'feedback_url': feedback_url,
        'feedback_qr_png_base64': _qr_png_base64(feedback_url),
        'review_url': review_url or None,
        'review_qr_png_base64': _qr_png_base64(review_url) if review_url else None,
    })


@app.route('/api/admin/workshop-runs/classify-existing-students', methods=['POST'])
@admin_required
def admin_classify_existing_students_workshop():
    """One-time utility: create the 'AI for Workplace' workshop + its run
    (16 Jun - 7 Aug 2026, Foon Yew School), then register every current
    student as an attendee EXCEPT the named Core Subjects students, who
    keep their existing course enrollments untouched. Safe to run more than
    once — skips students already registered and reuses the existing
    workshop/run if already created."""
    core_subject_names = {'ban soon', 'vanessa', 'henry', 'sya sya', 'buan jeng', 'jaylene'}

    try:
        workshop = Workshop.query.filter_by(title='AI for Workplace').first()
        if not workshop:
            workshop = Workshop(title='AI for Workplace', duration_hours=2)
            db.session.add(workshop)
            db.session.flush()
        elif not workshop.duration_hours:
            workshop.duration_hours = 2

        run = WorkshopRun.query.filter_by(workshop_id=workshop.id, venue='Foon Yew School').first()
        if not run:
            run = WorkshopRun(
                workshop_id=workshop.id,
                start_datetime=datetime(2026, 6, 16, 19, 30),
                end_datetime=datetime(2026, 8, 7, 21, 30),
                venue='Foon Yew School',
                feedback_token=uuid.uuid4().hex[:20],
            )
            db.session.add(run)
            db.session.flush()
        else:
            if not run.start_datetime:
                run.start_datetime = datetime(2026, 6, 16, 19, 30)
            if not run.end_datetime:
                run.end_datetime = datetime(2026, 8, 7, 21, 30)
            if not run.feedback_token:
                run.feedback_token = uuid.uuid4().hex[:20]

        added, already_registered, skipped_core = [], [], []
        for s in User.query.filter_by(role='student').all():
            name_lower = (s.name or '').strip().lower()
            if any(core in name_lower for core in core_subject_names):
                skipped_core.append(s.name)
                continue
            if WorkshopAttendee.query.filter_by(run_id=run.id, client_id=s.id).first():
                already_registered.append(s.name)
                continue
            db.session.add(WorkshopAttendee(run_id=run.id, client_id=s.id))
            added.append(s.name)
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        app.logger.exception('Classify existing students for workshop failed')
        return jsonify({'error': f'Could not classify existing students: {exc}'}), 500

    return jsonify({
        'workshop_id': workshop.id,
        'run_id': run.id,
        'added': added,
        'already_registered': already_registered,
        'skipped_as_core_subjects': skipped_core,
    })


@app.route('/feedback/<token>')
def public_workshop_feedback_page(token):
    """Public, no-login feedback form for a workshop run — reached via QR code."""
    from flask import render_template
    run = WorkshopRun.query.filter_by(feedback_token=token).first()
    if not run:
        return render_template('workshop_feedback.html', run=None), 404
    review_url = run.google_review_url or _GOOGLE_REVIEW_URL
    return render_template('workshop_feedback.html', run=run, review_url=review_url)


@app.route('/api/public/workshop-feedback/<token>', methods=['POST'])
def submit_workshop_feedback(token):
    run = WorkshopRun.query.filter_by(feedback_token=token).first()
    if not run:
        return jsonify({'error': 'Invalid feedback link'}), 404
    data = request.get_json()
    event_rating = data.get('event_rating')
    teacher_rating = data.get('teacher_rating')
    if not event_rating:
        return jsonify({'error': 'An event rating is required'}), 400
    attendee_id = None
    email = (data.get('email') or '').strip().lower()
    if email:
        client = User.query.filter_by(email=email).first()
        if client:
            att = WorkshopAttendee.query.filter_by(run_id=run.id, client_id=client.id).first()
            if att:
                attendee_id = att.id
    fb = WorkshopFeedback(
        run_id=run.id,
        attendee_id=attendee_id,
        event_rating=int(event_rating),
        teacher_rating=int(teacher_rating) if teacher_rating else None,
        comment=(data.get('comment') or '').strip(),
    )
    db.session.add(fb)
    db.session.commit()
    return jsonify({'ok': True})


# ─────────────────────────────────────────────
# S5+T2 — Quizzes
# ─────────────────────────────────────────────
def _quiz_unlocked_for_student(quiz):
    """A quiz tied to a week (Quiz.session) only opens once the student
    reaches that week - same rule as lessons and materials."""
    return not quiz.session or quiz.session <= _student_week(quiz.course_id)


@app.route('/api/courses/<int:cid>/quizzes')
@login_required
def api_list_quizzes(cid):
    if not enrolled_or_staff(cid):
        return jsonify({'error': 'Not enrolled'}), 403
    if current_user.role == 'student':
        quizzes = [q for q in Quiz.query.filter_by(course_id=cid, is_published=True).all()
                   if _quiz_unlocked_for_student(q)]
    else:
        quizzes = Quiz.query.filter_by(course_id=cid).all()
    result = []
    for q in quizzes:
        d = q.to_dict()
        if current_user.role == 'student':
            attempts_used = QuizAttempt.query.filter_by(
                quiz_id=q.id, student_id=current_user.id,
                submitted_at=None
            ).count()
            completed = QuizAttempt.query.filter(
                QuizAttempt.quiz_id == q.id,
                QuizAttempt.student_id == current_user.id,
                QuizAttempt.submitted_at != None
            ).count()
            d['attempts_used'] = completed
            d['attempts_remaining'] = max(0, (q.max_attempts or 2) - completed)
            best = QuizAttempt.query.filter(
                QuizAttempt.quiz_id == q.id,
                QuizAttempt.student_id == current_user.id,
                QuizAttempt.submitted_at != None
            ).order_by(QuizAttempt.score.desc()).first()
            d['best_score'] = best.score if best else None
            d['best_passed'] = best.passed if best else None
        result.append(d)
    return jsonify(result)


@app.route('/api/quizzes/<int:qid>')
@login_required
def api_get_quiz(qid):
    q = Quiz.query.get_or_404(qid)
    if not enrolled_or_staff(q.course_id):
        return jsonify({'error': 'Not enrolled'}), 403
    hide_correct = (current_user.role == 'student')
    if hide_correct and not _quiz_unlocked_for_student(q):
        return jsonify({'error': 'Not available yet'}), 403
    return jsonify(q.to_dict(include_questions=True, hide_correct=hide_correct))


@app.route('/api/quizzes', methods=['POST'])
@teacher_required
def api_create_quiz():
    data = request.get_json()
    if not data.get('title') or not data.get('course_id'):
        return jsonify({'error': 'title and course_id required'}), 400
    q = Quiz(
        course_id       = data['course_id'],
        title           = data['title'].strip(),
        description     = data.get('description', ''),
        session         = data.get('session'),
        pass_score      = int(data.get('pass_score', 70)),
        max_attempts    = int(data.get('max_attempts', 2)),
        time_limit_mins = int(data['time_limit_mins']) if data.get('time_limit_mins') else None,
        created_by      = current_user.id
    )
    db.session.add(q)
    db.session.commit()
    return jsonify({'quiz': q.to_dict()}), 201


@app.route('/api/quizzes/<int:qid>', methods=['PUT', 'DELETE'])
@teacher_required
def api_quiz_detail(qid):
    q = Quiz.query.get_or_404(qid)
    if request.method == 'DELETE':
        db.session.delete(q)
        db.session.commit()
        return jsonify({'ok': True})
    # PUT
    data = request.get_json()
    if 'title'           in data: q.title           = data['title'].strip()
    if 'description'     in data: q.description     = data['description']
    if 'session'         in data: q.session          = data['session']
    if 'pass_score'      in data: q.pass_score       = int(data['pass_score'])
    if 'max_attempts'    in data: q.max_attempts     = int(data['max_attempts'])
    if 'time_limit_mins' in data:
        q.time_limit_mins = int(data['time_limit_mins']) if data['time_limit_mins'] else None
    db.session.commit()
    return jsonify({'quiz': q.to_dict()})


@app.route('/api/quizzes/<int:qid>/publish', methods=['PUT'])
@teacher_required
def api_quiz_publish(qid):
    q = Quiz.query.get_or_404(qid)
    q.is_published = not q.is_published
    db.session.commit()
    return jsonify({'quiz': q.to_dict()})


@app.route('/api/quizzes/<int:qid>/questions', methods=['POST'])
@teacher_required
def api_add_quiz_question(qid):
    quiz = Quiz.query.get_or_404(qid)
    data = request.get_json()
    if not data.get('question_text'):
        return jsonify({'error': 'question_text required'}), 400

    order = len(quiz.questions)
    qq = QuizQuestion(
        quiz_id       = qid,
        question_text = data['question_text'],
        question_type = data.get('question_type', 'mcq'),
        points        = int(data.get('points', 1)),
        explanation   = data.get('explanation', ''),
        order_index   = order
    )
    db.session.add(qq)
    db.session.flush()

    for c in data.get('choices', []):
        db.session.add(QuizChoice(
            question_id = qq.id,
            choice_text = c.get('choice_text', ''),
            is_correct  = bool(c.get('is_correct', False))
        ))
    db.session.commit()
    return jsonify({'question': qq.to_dict()}), 201


@app.route('/api/quizzes/<int:qid>/questions/<int:qqid>', methods=['PUT', 'DELETE'])
@teacher_required
def api_quiz_question_detail(qid, qqid):
    qq = QuizQuestion.query.get_or_404(qqid)
    if request.method == 'DELETE':
        db.session.delete(qq)
        db.session.commit()
        return jsonify({'ok': True})
    # PUT
    data = request.get_json()
    if 'question_text' in data: qq.question_text = data['question_text']
    if 'question_type' in data: qq.question_type = data['question_type']
    if 'points'        in data: qq.points        = int(data['points'])
    if 'explanation'   in data: qq.explanation   = data['explanation']
    if 'order_index'   in data: qq.order_index   = int(data['order_index'])
    if 'choices' in data:
        QuizChoice.query.filter_by(question_id=qqid).delete()
        for c in data['choices']:
            db.session.add(QuizChoice(
                question_id = qqid,
                choice_text = c.get('choice_text', ''),
                is_correct  = bool(c.get('is_correct', False))
            ))
    db.session.commit()
    return jsonify({'question': qq.to_dict()})


@app.route('/api/quizzes/<int:qid>/attempt', methods=['POST'])
@login_required
def api_quiz_attempt(qid):
    quiz = Quiz.query.get_or_404(qid)
    if not enrolled_or_staff(quiz.course_id):
        return jsonify({'error': 'Not enrolled'}), 403
    if current_user.role == 'student' and not _quiz_unlocked_for_student(quiz):
        return jsonify({'error': 'Not available yet'}), 403

    data = request.get_json() or {}
    is_submit = data.get('submit', False)

    # Count completed attempts
    completed_count = QuizAttempt.query.filter(
        QuizAttempt.quiz_id == qid,
        QuizAttempt.student_id == current_user.id,
        QuizAttempt.submitted_at != None
    ).count()

    if is_submit:
        if completed_count >= (quiz.max_attempts or 2):
            return jsonify({'error': 'Max attempts reached'}), 400

        # Grade the attempt
        answers_data = data.get('answers', {})  # {question_id: choice_id or text}
        attempt = QuizAttempt(
            quiz_id    = qid,
            student_id = current_user.id,
            started_at = datetime.utcnow(),
            submitted_at = datetime.utcnow()
        )
        db.session.add(attempt)
        db.session.flush()

        total_points = 0
        earned_points = 0
        result_answers = []

        for q in quiz.questions:
            total_points += q.points
            user_answer = answers_data.get(str(q.id))
            is_correct = False
            selected_choice_id = None
            short_text = None

            if q.question_type == 'mcq' and user_answer:
                selected_choice_id = int(user_answer)
                choice = QuizChoice.query.get(selected_choice_id)
                is_correct = choice.is_correct if choice else False
                if is_correct:
                    earned_points += q.points
            elif q.question_type == 'short':
                short_text = str(user_answer) if user_answer else ''

            ans = QuizAnswer(
                attempt_id         = attempt.id,
                question_id        = q.id,
                selected_choice_id = selected_choice_id,
                short_answer_text  = short_text,
                is_correct         = is_correct
            )
            db.session.add(ans)
            result_answers.append({
                'question_id': q.id,
                'question_text': q.question_text,
                'is_correct': is_correct,
                'explanation': q.explanation or '',
                'selected_choice_id': selected_choice_id,
                'correct_choice_id': next((c.id for c in q.choices if c.is_correct), None)
            })

        score = round((earned_points / total_points * 100), 1) if total_points > 0 else 0
        passed = score >= (quiz.pass_score or 70)
        attempt.score = score
        attempt.passed = passed
        db.session.commit()

        return jsonify({
            'attempt': attempt.to_dict(),
            'score': score,
            'passed': passed,
            'answers': result_answers,
            'attempts_used': completed_count + 1,
            'attempts_remaining': max(0, (quiz.max_attempts or 2) - completed_count - 1)
        })
    else:
        # Just return quiz info for starting
        if completed_count >= (quiz.max_attempts or 2):
            return jsonify({'error': 'Max attempts reached'}), 400
        return jsonify({'quiz': quiz.to_dict(include_questions=True, hide_correct=True)})


@app.route('/api/quizzes/<int:qid>/attempts')
@login_required
def api_quiz_attempts(qid):
    attempts = QuizAttempt.query.filter_by(
        quiz_id=qid, student_id=current_user.id
    ).filter(QuizAttempt.submitted_at != None)\
    .order_by(QuizAttempt.submitted_at.desc()).all()
    return jsonify([a.to_dict() for a in attempts])


def _quiz_results_payload(quiz):
    """Class-wide results for one quiz: one row per enrolled student, a
    summary, and how each question was answered (using every student's
    latest submitted attempt so retakes are not double counted)."""
    enrollments = Enrollment.query.filter_by(course_id=quiz.course_id).all()
    rows, latest_ids = [], []
    for e in enrollments:
        st = e.student
        if not st or st.role != 'student':
            continue
        attempts = QuizAttempt.query.filter(
            QuizAttempt.quiz_id == quiz.id, QuizAttempt.student_id == st.id,
            QuizAttempt.submitted_at != None
        ).order_by(QuizAttempt.submitted_at.desc(), QuizAttempt.id.desc()).all()
        best = max(attempts, key=lambda a: a.score or 0) if attempts else None
        last = attempts[0] if attempts else None
        if last:
            latest_ids.append(last.id)
        rows.append({
            'student_id': st.id,
            'name': st.name,
            'email': st.email,
            'class': e.cohort.name if e.cohort else '',
            'attempts': len(attempts),
            'best_score': best.score if best else None,
            'latest_score': last.score if last else None,
            'passed': bool(best.passed) if best else False,
            'status': ('passed' if best and best.passed else 'not_passed') if best else 'not_started',
            'last_submitted': last.submitted_at.strftime('%d %b %Y %H:%M') if last else '',
        })
    order = {'not_passed': 0, 'not_started': 1, 'passed': 2}
    rows.sort(key=lambda r: (order[r['status']], (r['name'] or '').lower()))

    counts = {q.id: [0, 0] for q in quiz.questions}   # question_id -> [answered, correct]
    if latest_ids:
        for a in QuizAnswer.query.filter(QuizAnswer.attempt_id.in_(latest_ids)).all():
            if a.question_id in counts:
                counts[a.question_id][0] += 1
                counts[a.question_id][1] += 1 if a.is_correct else 0
    questions = []
    for i, q in enumerate(quiz.questions, start=1):
        answered, correct = counts[q.id]
        questions.append({
            'number': i, 'question_text': q.question_text, 'answered': answered, 'correct': correct,
            'pct_correct': round(correct / answered * 100) if answered else None,
        })

    attempted = [r for r in rows if r['attempts']]
    best_scores = [r['best_score'] for r in attempted if r['best_score'] is not None]
    return {
        'quiz': quiz.to_dict(),
        'summary': {
            'enrolled': len(rows),
            'attempted': len(attempted),
            'passed': sum(1 for r in rows if r['passed']),
            'average_best': round(sum(best_scores) / len(best_scores), 1) if best_scores else None,
        },
        'students': rows,
        'questions': questions,
    }


def _csv_safe(value):
    """Stop spreadsheet apps treating a name/email as a formula."""
    v = '' if value is None else str(value)
    return "'" + v if v[:1] in ('=', '+', '-', '@') else v


@app.route('/api/quizzes/<int:qid>/results')
@teacher_required
def api_quiz_results(qid):
    quiz = Quiz.query.get_or_404(qid)
    if not teacher_can_manage_course(quiz.course_id):
        return jsonify({'error': 'Forbidden'}), 403
    payload = _quiz_results_payload(quiz)
    if request.args.get('format') != 'csv':
        return jsonify(payload)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['Student', 'Email', 'Class', 'Attempts', 'Best score %', 'Latest score %', 'Status', 'Last submitted'])
    labels = {'passed': 'Passed', 'not_passed': 'Not passed', 'not_started': 'Not started'}
    for r in payload['students']:
        w.writerow([_csv_safe(r['name']), _csv_safe(r['email']), _csv_safe(r['class']), r['attempts'],
                    '' if r['best_score'] is None else r['best_score'],
                    '' if r['latest_score'] is None else r['latest_score'],
                    labels[r['status']], r['last_submitted']])
    fname = re.sub(r'[^A-Za-z0-9_-]+', '_', quiz.title).strip('_') or 'quiz'
    return app.response_class(
        '\ufeff' + buf.getvalue(), mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename="{fname}_results.csv"'})


# ─────────────────────────────────────────────
# S8+T8 — Discussion / Q&A
# ─────────────────────────────────────────────
@app.route('/api/courses/<int:cid>/discussions')
@login_required
def api_list_discussions(cid):
    if not enrolled_or_staff(cid):
        return jsonify({'error': 'Not enrolled'}), 403
    session_num = request.args.get('session', type=int)
    q = DiscussionPost.query.filter_by(course_id=cid)
    if session_num:
        q = q.filter_by(session=session_num)
    posts = q.all()
    # Sort: pinned first, then by upvotes desc, then by created_at desc
    posts.sort(key=lambda p: (not p.is_pinned, -len(p.upvotes), -p.created_at.timestamp()))
    return jsonify([p.to_dict(current_user_id=current_user.id) for p in posts])


@app.route('/api/courses/<int:cid>/discussions', methods=['POST'])
@login_required
def api_create_discussion(cid):
    if not enrolled_or_staff(cid):
        return jsonify({'error': 'Not enrolled'}), 403
    data = request.get_json()
    if not data.get('body'):
        return jsonify({'error': 'body required'}), 400
    post = DiscussionPost(
        course_id = cid,
        session   = data.get('session'),
        author_id = current_user.id,
        title     = data.get('title', ''),
        body      = data['body']
    )
    db.session.add(post)
    db.session.commit()
    return jsonify({'post': post.to_dict(current_user_id=current_user.id)}), 201


@app.route('/api/discussions/<int:pid>', methods=['DELETE'])
@login_required
def api_delete_discussion(pid):
    post = DiscussionPost.query.get_or_404(pid)
    if current_user.role not in ('teacher', 'admin') and post.author_id != current_user.id:
        return jsonify({'error': 'Forbidden'}), 403
    db.session.delete(post)
    db.session.commit()
    return jsonify({'ok': True})


@app.route('/api/discussions/<int:pid>/pin', methods=['PUT'])
@teacher_required
def api_pin_discussion(pid):
    post = DiscussionPost.query.get_or_404(pid)
    post.is_pinned = not post.is_pinned
    db.session.commit()
    return jsonify({'post': post.to_dict(current_user_id=current_user.id)})


@app.route('/api/discussions/<int:pid>/resolve', methods=['PUT'])
@login_required
def api_resolve_discussion(pid):
    post = DiscussionPost.query.get_or_404(pid)
    if current_user.role not in ('teacher', 'admin') and post.author_id != current_user.id:
        return jsonify({'error': 'Forbidden'}), 403
    post.is_resolved = not post.is_resolved
    db.session.commit()
    return jsonify({'post': post.to_dict(current_user_id=current_user.id)})


@app.route('/api/discussions/<int:pid>/replies', methods=['POST'])
@login_required
def api_add_reply(pid):
    post = DiscussionPost.query.get_or_404(pid)
    if not enrolled_or_staff(post.course_id):
        return jsonify({'error': 'Not enrolled'}), 403
    data = request.get_json()
    if not data.get('body'):
        return jsonify({'error': 'body required'}), 400
    reply = DiscussionReply(
        post_id       = pid,
        author_id     = current_user.id,
        body          = data['body'],
        is_instructor = current_user.role in ('teacher', 'admin')
    )
    db.session.add(reply)
    db.session.commit()
    return jsonify({'reply': reply.to_dict()}), 201


@app.route('/api/discussions/replies/<int:rid>', methods=['DELETE'])
@login_required
def api_delete_reply(rid):
    reply = DiscussionReply.query.get_or_404(rid)
    if current_user.role not in ('teacher', 'admin') and reply.author_id != current_user.id:
        return jsonify({'error': 'Forbidden'}), 403
    db.session.delete(reply)
    db.session.commit()
    return jsonify({'ok': True})


@app.route('/api/discussions/<int:pid>/upvote', methods=['POST'])
@login_required
def api_upvote_discussion(pid):
    post = DiscussionPost.query.get_or_404(pid)
    existing = PostUpvote.query.filter_by(post_id=pid, user_id=current_user.id).first()
    if existing:
        db.session.delete(existing)
        upvoted = False
    else:
        db.session.add(PostUpvote(post_id=pid, user_id=current_user.id))
        upvoted = True
    db.session.commit()
    return jsonify({'upvoted': upvoted, 'upvote_count': len(post.upvotes)})


@app.route('/api/discussions/<int:pid>')
@login_required
def api_get_discussion(pid):
    post = DiscussionPost.query.get_or_404(pid)
    if not enrolled_or_staff(post.course_id):
        return jsonify({'error': 'Not enrolled'}), 403
    d = post.to_dict(current_user_id=current_user.id)
    d['replies'] = [r.to_dict() for r in post.replies]
    return jsonify(d)


# ─────────────────────────────────────────────
# S11 — Resume Last Lesson
# ─────────────────────────────────────────────
@app.route('/api/courses/<int:cid>/last_lesson', methods=['PUT'])
@login_required
def api_set_last_lesson(cid):
    if current_user.role != 'student':
        return jsonify({'ok': True})
    data = request.get_json()
    material_id = data.get('material_id')
    if not material_id:
        return jsonify({'error': 'material_id required'}), 400

    ll = LastLesson.query.filter_by(student_id=current_user.id, course_id=cid).first()
    if ll:
        ll.material_id = material_id
        ll.updated_at = datetime.utcnow()
    else:
        ll = LastLesson(student_id=current_user.id, course_id=cid, material_id=material_id)
        db.session.add(ll)
    db.session.commit()
    return jsonify({'ok': True, 'last_lesson': ll.to_dict()})


@app.route('/api/courses/<int:cid>/last_lesson')
@login_required
def api_get_last_lesson(cid):
    ll = LastLesson.query.filter_by(student_id=current_user.id, course_id=cid).first()
    if not ll:
        return jsonify({'last_lesson': None})
    return jsonify({'last_lesson': ll.to_dict()})


# ─────────────────────────────────────────────
#  Learn UI  (lesson viewer + practice screens)
# ─────────────────────────────────────────────

def _visible_materials(cid):
    """Materials a student may see for a course, in display order.
    Mirrors the gating in api_materials()."""
    course = Course.query.get_or_404(cid)
    _ensure_slide_materials(course)
    now = datetime.utcnow()
    _legacy_deck = re.compile(r'^Session_\d+_Student_.*\.html$')
    mats = Material.query.filter_by(course_id=cid).order_by(
        Material.session, Material.order_index, Material.uploaded_at).all()
    # the learn outline shows structured curriculum only, not legacy demo decks
    mats = [m for m in mats if not _legacy_deck.match(m.filename or '')]
    if current_user.role == 'student':
        wk = _student_week(cid)
        mats = [m for m in mats
                if (m.session == 0 or m.session <= wk)
                and (m.is_published if m.is_published is not None else True)
                and (m.publish_at is None or m.publish_at <= now)]
    return course, mats


def _drill_state(quiz_id):
    """Best attempt summary for the current user on a drill/quiz."""
    best = QuizAttempt.query.filter(
        QuizAttempt.quiz_id == quiz_id,
        QuizAttempt.student_id == current_user.id,
        QuizAttempt.submitted_at != None
    ).order_by(QuizAttempt.score.desc()).first()
    used = QuizAttempt.query.filter(
        QuizAttempt.quiz_id == quiz_id,
        QuizAttempt.student_id == current_user.id,
        QuizAttempt.submitted_at != None
    ).count()
    return {
        'attempted': used > 0,
        'passed': bool(best.passed) if best else False,
        'best_score': best.score if best else None,
        'attempts_used': used,
    }


@app.route('/api/lms/course/<int:cid>/outline')
@login_required
def api_lms_outline(cid):
    if not enrolled_or_staff(cid):
        return jsonify({'error': 'Not enrolled'}), 403
    course, mats = _visible_materials(cid)
    sid = current_user.id if current_user.role == 'student' else None

    # required drills for this course, indexed by the lesson they gate
    drills = Quiz.query.filter_by(course_id=cid, is_required=True).all()
    if current_user.role == 'student':
        drills = [q for q in drills if q.is_published and _quiz_unlocked_for_student(q)]
    drills_by_mat = {}
    loose_drills = []
    for q in drills:
        (drills_by_mat.setdefault(q.gates_material_id, []).append(q)
         if q.gates_material_id else loose_drills.append(q))

    def drill_item(q):
        st = _drill_state(q.id) if sid else {'attempted': False, 'passed': False}
        return {
            'type': 'drill', 'id': q.id, 'title': q.title,
            'sub': q.description or '', 'session': q.session or 0,
            'icon': 'fa-flag-checkered',
            'passed': st['passed'], 'attempted': st['attempted'],
            'best_score': st.get('best_score'),
        }

    # group into sessions
    sessions = {}
    flat = []
    for m in mats:
        s = m.session or 0
        bucket = sessions.setdefault(s, {'session': s, 'items': []})
        item = m.to_learn_dict(sid)
        item['type'] = 'lesson'
        bucket['items'].append(item)
        flat.append({'type': 'lesson', 'id': m.id})
        for q in drills_by_mat.get(m.id, []):
            di = drill_item(q)
            bucket['items'].append(di)
            flat.append({'type': 'drill', 'id': q.id})
    for q in loose_drills:
        s = q.session or 0
        bucket = sessions.setdefault(s, {'session': s, 'items': []})
        di = drill_item(q)
        bucket['items'].append(di)
        flat.append({'type': 'drill', 'id': q.id})

    # Weekly homework and the final-week Assignment both live in Materials, in
    # their week. The course's last week is flagged is_final (labelled
    # "Assignment"). Not added to `flat` - that list drives lesson/quiz
    # next-prev navigation.
    total_weeks = course.total_sessions or 0
    hw = Assignment.query.filter_by(course_id=cid).order_by(Assignment.session, Assignment.id).all()
    if current_user.role == 'student':
        wk = _student_week(cid)
        hw = [a for a in hw if a.session <= wk]
    for a in hw:
        sub = (Submission.query.filter_by(assignment_id=a.id, student_id=sid).first()
               if sid else None)
        item = a.to_dict(submission=sub)
        item['type'] = 'homework'
        item['is_final'] = bool(total_weeks and a.session >= total_weeks)
        bucket = sessions.setdefault(a.session, {'session': a.session, 'items': []})
        bucket['items'].append(item)

    ordered = [sessions[k] for k in sorted(sessions.keys())]
    return jsonify({
        'course': course.to_dict(),
        'sessions': ordered,
        'flat': flat,
    })


@app.route('/api/lms/material/<int:mid>')
@login_required
def api_lms_material(mid):
    m = Material.query.get_or_404(mid)
    if not enrolled_or_staff(m.course_id):
        return jsonify({'error': 'Not enrolled'}), 403
    course, mats = _visible_materials(m.course_id)
    if current_user.role == 'student' and m.id not in {x.id for x in mats}:
        return jsonify({'error': 'Not available yet'}), 403

    sid = current_user.id if current_user.role == 'student' else None
    data = m.to_learn_dict(sid)
    data['course'] = {'id': course.id, 'title': course.title,
                      'programme': course.programme or '', 'icon': course.icon or 'fa-book-open'}
    data['file_url'] = (m.filename if m.file_type == 'embed'
                        else f'/uploads/materials/{m.filename}')

    ids = [x.id for x in mats]
    if m.id in ids:
        i = ids.index(m.id)
        prev_m = mats[i - 1] if i > 0 else None
        next_m = mats[i + 1] if i < len(ids) - 1 else None
        data['prev'] = {'id': prev_m.id, 'title': prev_m.title} if prev_m else None
        data['next'] = {'id': next_m.id, 'title': next_m.title} if next_m else None

    gate = Quiz.query.filter_by(gates_material_id=m.id, is_required=True).first()
    if gate and (gate.is_published or current_user.role != 'student'):
        st = _drill_state(gate.id) if sid else {'passed': False, 'attempted': False}
        data['drill'] = {'id': gate.id, 'title': gate.title,
                         'passed': st['passed'], 'attempted': st['attempted']}
    return jsonify(data)


@app.route('/api/lms/material/<int:mid>/progress', methods=['POST'])
@login_required
def api_lms_material_progress(mid):
    m = Material.query.get_or_404(mid)
    if current_user.role != 'student':
        return jsonify({'ok': True, 'progress': 0, 'completed': False})
    if not enrolled_or_staff(m.course_id):
        return jsonify({'error': 'Not enrolled'}), 403

    body = request.get_json() or {}
    row = MaterialProgress.query.filter_by(
        student_id=current_user.id, material_id=mid).first()
    if not row:
        row = MaterialProgress(student_id=current_user.id, material_id=mid, percent=0)
        db.session.add(row)

    if body.get('complete'):
        row.percent = 100
    elif 'percent' in body:
        try:
            p = max(0, min(100, int(body['percent'])))
        except (TypeError, ValueError):
            p = row.percent or 0
        row.percent = max(row.percent or 0, p)   # progress only moves forward

    if row.percent >= 100 and row.completed_at is None:
        row.completed_at = datetime.utcnow()
    row.last_viewed_at = datetime.utcnow()

    # keep the "continue where you left off" pointer in sync
    ll = LastLesson.query.filter_by(
        student_id=current_user.id, course_id=m.course_id).first()
    if ll:
        ll.material_id = mid
        ll.updated_at = datetime.utcnow()
    else:
        db.session.add(LastLesson(student_id=current_user.id,
                                  course_id=m.course_id, material_id=mid))
    db.session.commit()
    return jsonify({'ok': True, 'progress': row.percent,
                    'completed': row.completed_at is not None})


@app.route('/api/lms/drill/<int:qid>')
@login_required
def api_lms_drill(qid):
    q = Quiz.query.get_or_404(qid)
    if not enrolled_or_staff(q.course_id):
        return jsonify({'error': 'Not enrolled'}), 403
    hide = (current_user.role == 'student')
    if hide and not _quiz_unlocked_for_student(q):
        return jsonify({'error': 'Not available yet'}), 403
    d = q.to_dict(include_questions=True, hide_correct=hide)
    d['state'] = _drill_state(qid) if current_user.role == 'student' else {}
    d['attempts_remaining'] = max(0, (q.max_attempts or 2) - d['state'].get('attempts_used', 0)) \
        if current_user.role == 'student' else None
    return jsonify(d)


# ─────────────────────────────────────────────
# R1/R2/R3 — Recording Access Control
# ─────────────────────────────────────────────
@app.route('/api/sessions/<int:sid>/recording/access')
@login_required
def get_recording_access(sid):
    s = Session.query.get_or_404(sid)

    # Admin and teacher always have access
    if current_user.role in ('admin', 'teacher'):
        return jsonify({'url': s.recording_url or ''})

    if not s.recording_url:
        return jsonify({'error': 'No recording available'}), 404

    if s.session_type == 'cohort':
        enrollment = Enrollment.query.filter_by(
            student_id=current_user.id,
            course_id=s.course_id
        ).first()
        if enrollment:
            return jsonify({'url': s.recording_url})
    elif s.session_type in ('group', 'private'):
        participant = SessionParticipant.query.filter_by(
            session_id=sid,
            student_id=current_user.id
        ).first()
        if participant:
            return jsonify({'url': s.recording_url})

    return jsonify({'error': 'Access denied'}), 403


# ─────────────────────────────────────────────
# SY3 — Language preference
# ─────────────────────────────────────────────
@app.route('/api/settings/language', methods=['PUT'])
@login_required
def api_set_language():
    data = request.get_json()
    lang = data.get('language', 'en')
    if lang not in ('en', 'zh', 'bm'):
        return jsonify({'error': 'Invalid language'}), 400
    current_user.language_pref = lang
    db.session.commit()
    return jsonify({'ok': True, 'language': lang})


# ─────────────────────────────────────────────
# SY6 — Full-text search
# ─────────────────────────────────────────────
@app.route('/api/search')
@login_required
def api_search():
    q = request.args.get('q', '').strip()
    if len(q) < 2:
        return jsonify({'results': []})

    results = []

    # Get enrolled course IDs
    if current_user.role == 'student':
        enrolled_course_ids = [e.course_id for e in Enrollment.query.filter_by(student_id=current_user.id).all()]
    else:
        enrolled_course_ids = [c.id for c in Course.query.all()]

    # Search materials
    mats = Material.query.filter(
        Material.course_id.in_(enrolled_course_ids),
        Material.title.ilike(f'%{q}%')
    ).limit(10).all()
    for m in mats:
        results.append({'type': 'material', 'id': m.id, 'title': m.title,
                        'course': m.course.title if m.course else '', 'session': m.session})

    # Search assignments
    assignments = Assignment.query.filter(
        Assignment.course_id.in_(enrolled_course_ids),
        Assignment.title.ilike(f'%{q}%')
    ).limit(5).all()
    for a in assignments:
        results.append({'type': 'assignment', 'id': a.id, 'title': a.title,
                        'course': a.course.title if a.course else ''})

    # Search discussion posts
    try:
        posts = DiscussionPost.query.filter(
            DiscussionPost.course_id.in_(enrolled_course_ids),
            db.or_(DiscussionPost.title.ilike(f'%{q}%'), DiscussionPost.body.ilike(f'%{q}%'))
        ).limit(5).all()
        for p in posts:
            course_obj = Course.query.get(p.course_id)
            results.append({'type': 'discussion', 'id': p.id, 'title': p.title or p.body[:50],
                            'course': course_obj.title if course_obj else ''})
    except Exception:
        pass

    return jsonify({'results': results, 'query': q})


def _courses_matching(include, exclude=()):
    q = Course.query
    for term in include:
        q = q.filter(db.func.lower(Course.title).like(f'%{term}%'))
    for term in exclude:
        q = q.filter(~db.func.lower(Course.title).like(f'%{term}%'))
    return q.all()


def _python_target_courses():
    """Every course with Python Fundamentals content at sessions 1-7: the
    standalone course, and the "Python and Machine Learning" bundle course
    (Python sits unshifted at 1-7 there too - only the ML side is offset).
    Reads course-matching straight from curriculum_seed.CURRICULUM so this
    always agrees with where the actual lesson materials were placed."""
    from curriculum_seed import CURRICULUM
    seen = {}
    for spec in CURRICULUM:
        if 'python fundamentals' not in spec['include'] and 'fixup_ml_cutoff' not in spec:
            continue
        for c in _courses_matching(spec['include'], spec.get('exclude', [])):
            seen[c.id] = c
    return list(seen.values())


def _ml_target_courses():
    """(course, session_offset) for every course with Machine Learning
    content: the standalone course at offset 0, and the bundle course with
    ML sessions shifted by however many Python sessions precede them there
    (so Week 4 of ML becomes the bundle's actual session 4+offset)."""
    from curriculum_seed import CURRICULUM
    out = []
    for spec in CURRICULUM:
        is_ml_standalone = 'python' in spec.get('exclude', []) and any('machine learning' in t for t in spec['include'])
        is_bundle = 'fixup_ml_cutoff' in spec
        if not (is_ml_standalone or is_bundle):
            continue
        offset = spec.get('fixup_ml_cutoff', 0)
        for c in _courses_matching(spec['include'], spec.get('exclude', [])):
            out.append((c, offset))
    return out


def seed_python_fundamentals_quizzes():
    """Week 4 and Week 7 checkpoint MCQ quizzes for Python Fundamentals -
    the standalone course AND the "Python and Machine Learning" bundle
    (Python is unshifted there, so the same week numbers apply). Created
    PUBLISHED (students only see each one once they reach its week), and
    re-published on every start if a teacher unpublishes it. Idempotent by
    (course, title). A deleted quiz is re-created on the next start. To
    stop this, remove the seed_python_fundamentals_quizzes() call at
    startup. Never blocks startup."""
    try:
        import random
        from quiz_seed_python import PYTHON_FUNDAMENTALS_QUIZZES, RETIRED_TITLES
        for course in _python_target_courses():
            for old in Quiz.query.filter(Quiz.course_id == course.id, Quiz.title.in_(RETIRED_TITLES)).all():
                if not QuizAttempt.query.filter_by(quiz_id=old.id).first():
                    db.session.delete(old)
                elif old.is_published:
                    # Someone already attempted this quiz — keep the record but
                    # stop showing it to students now that it has been replaced.
                    old.is_published = False
            for spec in PYTHON_FUNDAMENTALS_QUIZZES:
                existing = Quiz.query.filter_by(course_id=course.id, title=spec['title']).first()
                if existing:
                    if not existing.is_published:
                        existing.is_published = True
                    if not existing.is_required:
                        existing.is_required = True
                    continue
                quiz = Quiz(course_id=course.id, title=spec['title'], description=spec['description'],
                            session=spec['week'], pass_score=70, max_attempts=2, is_published=True,
                            is_required=True)
                db.session.add(quiz)
                db.session.flush()
                for idx, (text_, correct, wrong, explanation) in enumerate(spec['questions']):
                    qq = QuizQuestion(quiz_id=quiz.id, question_text=text_, question_type='mcq',
                                      points=1, explanation=explanation, order_index=idx)
                    db.session.add(qq)
                    db.session.flush()
                    choices = [(correct, True)] + [(w, False) for w in wrong]
                    random.Random(f"{spec['week']}-{idx}").shuffle(choices)
                    for choice_text, is_correct in choices:
                        db.session.add(QuizChoice(question_id=qq.id, choice_text=choice_text, is_correct=is_correct))
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        app.logger.warning('Python Fundamentals quiz seed skipped: %s', exc)


def seed_python_homework():
    """Homework at Weeks 2 and 5 for Python Fundamentals - the standalone
    course AND the "Python and Machine Learning" bundle - each question set
    taken directly from that session's own 'Your Turn' build. ADDS a missing
    assignment, and refreshes the description text on one of these four
    known titles if it's out of date (this is Claude-authored content, not
    a teacher's) - session, title and points are left alone either way, so
    a teacher who moved or repointed one keeps that change. Idempotent,
    never blocks startup."""
    specs = [
        (2, 'Homework 2: Conditionals & Logic',
         'Build two small programs and push both to python-bootcamp/week2/.\n\n'
         'Part A - ATM lock\n'
         '1. Store a correct PIN. Ask for it up to three times.\n'
         '2. Correct PIN: print "Welcome" and stop asking.\n'
         '3. Three wrong PINs in a row: print "Card locked".\n'
         '4. Test it four ways: right on the first try, right on the third try, '
         'three wrong in a row, and letters typed instead of digits (it must not crash).\n\n'
         'Part B - tax calculator\n'
         '5. Ask for an annual income (RM).\n'
         '6. Compute tax using the five bands from class: 0-5,000 (0%), 5,000-20,000 (1%), '
         '20,000-35,000 (3%), 35,000-50,000 (6%), above 50,000 (11%).\n'
         '7. Print one breakdown line per band that the income actually reaches, then '
         'the total tax and the effective rate.\n'
         '8. Check your result for an income of RM 40,000 - it must match the worked '
         'example shown in Session 2.'),
        (5, 'Homework 5: Object-Oriented Programming',
         'Design your own class hierarchy and push it to python-bootcamp/week5/.\n\n'
         '1. Pick something real: a library, a gym, a food-delivery order, or a game inventory.\n'
         '2. Write the parent class - only the attributes and methods every version shares.\n'
         '3. Write two child classes that are genuinely a kind of the parent, each '
         'overriding at least one method.\n'
         '4. Give every class a docstring, a __str__ method, and one protected attribute '
         '(e.g. self._something) exposed through a read-only @property.\n'
         '5. Write five lines of code that prove the two child classes behave differently '
         'from each other.'),
    ]
    try:
        for course in _python_target_courses():
            for session_num, title, description in specs:
                existing = Assignment.query.filter_by(course_id=course.id, title=title).first()
                if existing:
                    if existing.description != description:
                        existing.description = description
                    continue
                db.session.add(Assignment(course_id=course.id, session=session_num,
                                          title=title, description=description, max_points=100))
            db.session.commit()
    except Exception as exc:
        db.session.rollback()
        app.logger.warning('Python homework seed skipped: %s', exc)


def seed_ml_quizzes():
    """Week 4 and Week 7 checkpoint MCQ quizzes for Machine Learning content -
    the standalone course, and the "Python and Machine Learning" bundle
    (ML sessions shifted there, e.g. Week 4 lands at the bundle's actual
    session 4+offset). Same behaviour as seed_python_fundamentals_quizzes():
    created PUBLISHED and required, re-published if a teacher unpublishes,
    idempotent by (course, title), never blocks startup."""
    try:
        import random
        from ml_quiz_seed import ML_QUIZZES
        for course, offset in _ml_target_courses():
            for spec in ML_QUIZZES:
                existing = Quiz.query.filter_by(course_id=course.id, title=spec['title']).first()
                if existing:
                    if not existing.is_published:
                        existing.is_published = True
                    if not existing.is_required:
                        existing.is_required = True
                    continue
                quiz = Quiz(course_id=course.id, title=spec['title'], description=spec['description'],
                            session=spec['week'] + offset, pass_score=70, max_attempts=2,
                            is_published=True, is_required=True)
                db.session.add(quiz)
                db.session.flush()
                for idx, (text_, correct, wrong, explanation) in enumerate(spec['questions']):
                    qq = QuizQuestion(quiz_id=quiz.id, question_text=text_, question_type='mcq',
                                      points=1, explanation=explanation, order_index=idx)
                    db.session.add(qq)
                    db.session.flush()
                    choices = [(correct, True)] + [(w, False) for w in wrong]
                    random.Random(f"ml-{course.id}-{spec['week']}-{idx}").shuffle(choices)
                    for choice_text, is_correct in choices:
                        db.session.add(QuizChoice(question_id=qq.id, choice_text=choice_text, is_correct=is_correct))
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        app.logger.warning('ML quiz seed skipped: %s', exc)


def seed_ml_homework_and_assignment():
    """Homework at Weeks 3 and 6 (offset in the bundle course), and the
    final capstone Assignment at the course's actual last week, for Machine
    Learning content - the standalone course and the bundle. Each question
    set taken directly from that session's own hands-on lab. ADDS a missing
    assignment, and refreshes the description text on one of these three
    known titles if it's out of date (this is Claude-authored content, not
    a teacher's) - session, title and points are left alone either way, so
    a teacher who moved or repointed one keeps that change. Idempotent,
    never blocks startup."""
    specs = [
        (3, 'Homework 3: Regression Model Comparison',
         'Using the Malaysia house-price dataset from class:\n'
         '1. Fit four models on the same train/test split: Linear Regression, '
         'Ridge (alpha=1.0), Lasso (alpha=0.1), and XGBoost.\n'
         '2. Cross-validate each with 5 folds, scoring on MAE.\n'
         '3. Build one results table: model name, mean MAE, standard deviation.\n'
         '4. For Lasso, count how many coefficients it drove to exactly zero, and list '
         'which features survived.\n'
         '5. Name the model you would actually ship, and explain why in one sentence - '
         'the best score is not automatically the right answer.'),
        (6, 'Homework 6: Sales Forecast with LSTM',
         'Using the daily sales dataset from class:\n'
         '1. Load the series, sort by date, and fill any missing days.\n'
         '2. Split by date, not randomly: everything before 2025-07-01 is training, '
         'the rest is test.\n'
         '3. Fit your scaler on the training period only, then transform both periods.\n'
         '4. Window the series into 30-day sequences. Print the shapes and confirm '
         'they are 3-D: (samples, 30, 1).\n'
         '5. Train your LSTM with shuffle=False and EarlyStopping.\n'
         '6. Plot actual vs predicted over the test period, and report your LSTM’s MAE '
         'against the naive baseline (predicting tomorrow = today) - it must beat naive '
         'to count as a working model.'),
    ]
    try:
        for course, offset in _ml_target_courses():
            for session_num, title, description in specs:
                existing = Assignment.query.filter_by(course_id=course.id, title=title).first()
                if existing:
                    if existing.description != description:
                        existing.description = description
                    continue
                db.session.add(Assignment(course_id=course.id, session=session_num + offset,
                                          title=title, description=description, max_points=100))
            final_title = 'Final Assignment: Capstone Project'
            final_description = (
                'Bring your own dataset and a question you care about, and work through the full '
                'pipeline from class:\n'
                '1. Write a half-page brief: the question in one sentence (name your target), '
                'what one row of your data is, where the data comes from, three features you '
                'expect to matter and why, and a leakage check - would you genuinely have every '
                'feature at prediction time?\n'
                '2. Set up a clean repo: data/, notebooks/, src/, requirements.txt, README.md, '
                'and set random_state=42 everywhere.\n'
                '3. Load and look - .shape, .dtypes, .describe(), plot the target.\n'
                '4. Split before you clean anything (by date if it is a time series).\n'
                '5. Clean and engineer features, fitting only on the training set.\n'
                '6. Fit a baseline (mean, or the majority class) and write its score down.\n'
                '7. Fit your real model, cross-validate, then evaluate on the test set once.\n'
                '8. Run the leakage audit from class before you believe your score.\n'
                '9. Submit a notebook that runs top to bottom from a clean environment (Restart '
                'kernel and run all), plus a four-line README: question, data source, how to run '
                'it, and your finding stated in plain language - not just a metric.'
            )
            existing_final = Assignment.query.filter_by(course_id=course.id, title=final_title).first()
            if existing_final:
                if existing_final.description != final_description:
                    existing_final.description = final_description
            else:
                # The course's own total_sessions is already the right final week for
                # either case: 8 for the standalone course, or the bundle's true last
                # week (Python's 7 + ML's 8) - no extra offset math needed here.
                final_week = course.total_sessions or (8 + offset)
                db.session.add(Assignment(
                    course_id=course.id, session=final_week, title=final_title,
                    description=final_description, max_points=100))
            db.session.commit()
    except Exception as exc:
        db.session.rollback()
        app.logger.warning('ML homework/assignment seed skipped: %s', exc)


def _dedupe_quizzes_by_title():
    """gunicorn runs multiple worker processes, and each one runs every
    seed_* function independently at boot - two workers can both check
    "does this quiz exist" at nearly the same moment, both see no, and both
    insert, producing two identical quizzes. This finds any (course_id,
    title) group with more than one row and keeps exactly one: whichever
    copy has student attempts if any do (never discard real attempt data),
    otherwise the oldest. Never blocks startup."""
    try:
        from collections import defaultdict
        groups = defaultdict(list)
        for q in Quiz.query.all():
            groups[(q.course_id, q.title)].append(q)
        removed = 0
        for (_, _), rows in groups.items():
            if len(rows) < 2:
                continue
            rows.sort(key=lambda q: (
                -QuizAttempt.query.filter_by(quiz_id=q.id).count(), q.id))
            for dup in rows[1:]:
                QuizAttempt.query.filter_by(quiz_id=dup.id).delete()
                db.session.delete(dup)
                removed += 1
        if removed:
            db.session.commit()
            app.logger.info('Dedupe: removed %d duplicate quiz(zes)', removed)
    except Exception as exc:
        db.session.rollback()
        app.logger.warning('Quiz dedupe skipped: %s', exc)


def _dedupe_assignments_by_title():
    """Same race as _dedupe_quizzes_by_title(), for Assignment rows (weekly
    homework / the final capstone). Keeps whichever copy has student
    submissions if any do, otherwise the oldest. Never blocks startup."""
    try:
        from collections import defaultdict
        groups = defaultdict(list)
        for a in Assignment.query.all():
            groups[(a.course_id, a.title)].append(a)
        removed = 0
        for (_, _), rows in groups.items():
            if len(rows) < 2:
                continue
            rows.sort(key=lambda a: (
                -Submission.query.filter_by(assignment_id=a.id).count(), a.id))
            for dup in rows[1:]:
                Submission.query.filter_by(assignment_id=dup.id).delete()
                db.session.delete(dup)
                removed += 1
        if removed:
            db.session.commit()
            app.logger.info('Dedupe: removed %d duplicate assignment(s)', removed)
    except Exception as exc:
        db.session.rollback()
        app.logger.warning('Assignment dedupe skipped: %s', exc)


def _sync_bundled_materials():
    """uploads/ sits on Railway's persistent volume, which is mounted OVER
    whatever the Docker image has at that path - a file placed there via git
    never actually reaches the running container; the volume's existing
    content (from whenever it was first populated) wins every deploy, silently.
    This bit multiple things: new curriculum decks never appeared, and an
    earlier commit that edited an existing legacy deck's content in place
    never reached production either.

    So every git-shipped, code-owned material file (session decks, cheat
    sheets, exercise bundles - anything a student downloads or views that
    isn't a one-off admin upload) ships from bundled_materials/ instead,
    outside uploads/ where the volume can't shadow it, and gets synced onto
    the live uploads/materials/ here on every start: created if missing,
    overwritten if its content differs from what's in the image (so edits to
    these specific, known files always propagate), left alone otherwise.
    Never touches any other file already on the volume (teacher/admin
    uploads use randomly-generated names and are never in this source dir).
    Never blocks startup."""
    src_dir = os.path.join(os.path.dirname(__file__), 'bundled_materials')
    dst_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'materials')
    if not os.path.isdir(src_dir):
        return
    os.makedirs(dst_dir, exist_ok=True)
    created, updated = 0, 0
    # Top-level files, plus learn/ (slide images for LessonSlide rows, served
    # at /uploads/materials/learn/...).
    pairs = [(os.path.join(src_dir, fn), os.path.join(dst_dir, fn), fn)
             for fn in os.listdir(src_dir)]
    learn_src = os.path.join(src_dir, 'learn')
    if os.path.isdir(learn_src):
        os.makedirs(os.path.join(dst_dir, 'learn'), exist_ok=True)
        pairs += [(os.path.join(learn_src, fn), os.path.join(dst_dir, 'learn', fn), 'learn/' + fn)
                  for fn in os.listdir(learn_src)]
    for src, dst, filename in pairs:
        if not os.path.isfile(src):
            continue
        try:
            with open(src, 'rb') as f:
                src_bytes = f.read()
            if os.path.exists(dst):
                with open(dst, 'rb') as f:
                    if f.read() == src_bytes:
                        continue
                updated += 1
            else:
                created += 1
            with open(dst, 'wb') as f:
                f.write(src_bytes)
        except Exception as exc:
            app.logger.warning('Bundled material sync: %s failed: %s', filename, exc)
    if created or updated:
        app.logger.info('Bundled material sync: %d new, %d updated onto the volume', created, updated)


def enforce_python_fundamentals_curriculum_materials():
    """Owner's rule for Python Fundamentals: sessions 1..7 show OUR OWN
    pf-session-01..07.html decks, period - nothing else.

    seed_course_curriculum_materials() is deliberately conservative: it
    never touches a session that already has ANY material under a
    different filename, so as not to clobber a teacher's own upload. That
    is the right default everywhere else, but it also means an old,
    stale deck sitting in one of these 7 sessions from before this
    curriculum system existed silently blocks our own deck forever -
    exactly what happened here (a leftover "Codelah"-branded Session 2
    deck kept showing to students no matter how many times the new
    pf-session-02.html was pushed).

    This is an ENFORCED, standing rule (like enforce_python_homework_quiz_
    policy): for every course with Python Fundamentals content, sessions
    1..len(PYTHON_SESSIONS), delete any material whose filename isn't one
    of our own pf-session-*.html files (deleting its progress rows first
    so no orphaned data is left behind), then let seed_course_curriculum_
    materials() (which must run AFTER this) fill the now-empty slot with
    the correct file. Only touches sessions in Python's own range - the
    bundle course's ML content at higher session numbers is never in
    range and is never touched. Runs on every start; a no-op once only
    our own files remain. Never blocks startup."""
    try:
        from curriculum_seed import PYTHON_SESSIONS, PYTHON_SESSION_EXTRAS
    except Exception as exc:
        app.logger.warning('Python Fundamentals material policy skipped (import): %s', exc)
        return
    max_session = len(PYTHON_SESSIONS)
    # Our own decks plus our own per-session extras (practice-file bundles).
    own_filenames = ({fn for _, _, fn in PYTHON_SESSIONS}
                     | {fn for _, _, fn, _ in PYTHON_SESSION_EXTRAS})
    for course in _python_target_courses():
        try:
            removed = 0
            for m in Material.query.filter(
                Material.course_id == course.id,
                db.or_(Material.session == None, Material.session <= max_session),
                ~Material.filename.in_(own_filenames),
            ).all():
                app.logger.info('Python Fundamentals material policy: removing %r (course %s, session %s, file %s)',
                                m.title, course.id, m.session, m.filename)
                MaterialProgress.query.filter_by(material_id=m.id).delete()
                LastLesson.query.filter_by(material_id=m.id).delete()
                Quiz.query.filter_by(gates_material_id=m.id).update({'gates_material_id': None})
                db.session.delete(m)
                removed += 1
            if removed:
                db.session.commit()
        except Exception as exc:
            db.session.rollback()
            app.logger.warning('Python Fundamentals material policy failed for course %s (%r): %s',
                               course.id, course.title, exc)


def enforce_python_intermediate_curriculum_materials():
    """Same idea as enforce_python_fundamentals_curriculum_materials but for
    Python Intermediate. Removes old admin-uploaded SLIDE materials (titles
    starting with "Session") whose filename isn't one of our own
    pi-session-*.html files, so the seeder can replace them with the
    bundled versions. Homework files (titles starting with "Homework") are
    kept untouched."""
    try:
        from curriculum_seed import PYTHON_INTERMEDIATE_SESSIONS
    except Exception as exc:
        app.logger.warning('Python Intermediate material policy skipped (import): %s', exc)
        return
    own_filenames = {fn for _, _, fn in PYTHON_INTERMEDIATE_SESSIONS}
    max_session = len(PYTHON_INTERMEDIATE_SESSIONS)
    courses = Course.query.filter(
        db.func.lower(Course.title).like('%python intermediate%')
    ).all()
    for course in courses:
        try:
            removed = 0
            for m in Material.query.filter(
                Material.course_id == course.id,
                Material.session <= max_session,
                Material.session > 0,
                ~Material.filename.in_(own_filenames),
                Material.title.like('Session %'),
            ).all():
                app.logger.info('Python Intermediate material policy: removing %r (course %s, session %s, file %s)',
                                m.title, course.id, m.session, m.filename)
                MaterialProgress.query.filter_by(material_id=m.id).delete()
                LastLesson.query.filter_by(material_id=m.id).delete()
                Quiz.query.filter_by(gates_material_id=m.id).update({'gates_material_id': None})
                db.session.delete(m)
                removed += 1
            if removed:
                db.session.commit()
        except Exception as exc:
            db.session.rollback()
            app.logger.warning('Python Intermediate material policy failed for course %s (%r): %s',
                               course.id, course.title, exc)


def enforce_cybersecurity_curriculum_materials():
    """Remove old admin-uploaded SLIDE and ACTIVITY materials for
    Cybersecurity courses whose filename isn't one of our own bundled
    cyber-session-*.html / activity files, so the seeder can replace them."""
    try:
        from curriculum_seed import CYBERSECURITY_SESSIONS, CYBERSECURITY_SESSION_EXTRAS
    except Exception as exc:
        app.logger.warning('Cybersecurity material policy skipped (import): %s', exc)
        return
    own_filenames = {fn for _, _, fn in CYBERSECURITY_SESSIONS}
    own_filenames |= {fn for _, _, fn, _ in CYBERSECURITY_SESSION_EXTRAS}
    max_session = len(CYBERSECURITY_SESSIONS)
    courses = Course.query.filter(
        db.func.lower(Course.title).like('%cybersecurity%')
    ).all()
    for course in courses:
        try:
            removed = 0
            for m in Material.query.filter(
                Material.course_id == course.id,
                Material.session <= max_session,
                Material.session > 0,
                ~Material.filename.in_(own_filenames),
                db.or_(Material.title.like('Session %'), Material.title.like('Activity:%')),
            ).all():
                app.logger.info('Cybersecurity material policy: removing %r (course %s, session %s, file %s)',
                                m.title, course.id, m.session, m.filename)
                MaterialProgress.query.filter_by(material_id=m.id).delete()
                LastLesson.query.filter_by(material_id=m.id).delete()
                Quiz.query.filter_by(gates_material_id=m.id).update({'gates_material_id': None})
                db.session.delete(m)
                removed += 1
            if removed:
                db.session.commit()
        except Exception as exc:
            db.session.rollback()
            app.logger.warning('Cybersecurity material policy failed for course %s (%r): %s',
                               course.id, course.title, exc)


@app.route('/api/admin/debug/python-fundamentals')
@admin_required
def api_debug_python_fundamentals():
    """Temporary diagnostic: dump exactly what's live for every course
    matched as Python Fundamentals content, plus whether each of our own
    pf-session-NN.html files actually exists on disk (bundled_materials/
    source AND the served uploads/materials/ copy) so a stale-slide report
    can be root-caused instead of guessed at. Safe to remove once the
    stale-material issue is confirmed resolved."""
    from curriculum_seed import PYTHON_SESSIONS
    bundled_dir = os.path.join(os.path.dirname(__file__), 'bundled_materials')
    served_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'materials')
    own_filenames = [fn for _, _, fn in PYTHON_SESSIONS]
    files = {}
    for fn in own_filenames:
        b = os.path.join(bundled_dir, fn)
        s = os.path.join(served_dir, fn)
        files[fn] = {
            'in_bundled_materials': os.path.exists(b),
            'bundled_size': os.path.getsize(b) if os.path.exists(b) else None,
            'in_served_uploads': os.path.exists(s),
            'served_size': os.path.getsize(s) if os.path.exists(s) else None,
        }
    courses_out = []
    for course in _python_target_courses():
        mats = Material.query.filter_by(course_id=course.id).order_by(Material.session).all()
        courses_out.append({
            'course_id': course.id,
            'course_title': course.title,
            'course_programme': course.programme,
            'total_sessions': course.total_sessions,
            'materials': [
                {'session': m.session, 'title': m.title, 'filename': m.filename,
                 'is_own_file': m.filename in own_filenames, 'id': m.id}
                for m in mats
            ],
        })
    # every course row in the DB whose title even loosely mentions "python",
    # in case the real course's title doesn't actually contain "fundamentals"
    all_python_ish = [
        {'id': c.id, 'title': c.title, 'programme': c.programme}
        for c in Course.query.filter(db.func.lower(Course.title).like('%python%')).all()
    ]
    return jsonify({
        'own_filenames': own_filenames,
        'files_on_disk': files,
        'matched_courses': courses_out,
        'all_courses_with_python_in_title': all_python_ish,
    })


@app.route('/api/admin/resync-curriculum-materials', methods=['POST'])
@admin_required
def api_resync_curriculum_materials():
    """Manually re-run the curriculum material pipeline right now, without
    waiting for a deploy. The boot-time seeders only run at app startup, so
    if an admin deletes a material through the live site (stale or not),
    nothing recreates it until the next restart - this closes that gap.
    Runs the same three steps as startup, in the same order: sync the
    bundled deck files onto the volume, clear anything that isn't one of
    our own pf-session-NN.html files from Python Fundamentals' 7 sessions,
    then add back whatever's missing. Safe to call repeatedly."""
    _sync_bundled_materials()
    enforce_python_fundamentals_curriculum_materials()
    enforce_python_intermediate_curriculum_materials()
    enforce_cybersecurity_curriculum_materials()
    seed_course_curriculum_materials()
    seed_embed_curriculum_materials()
    return jsonify({'ok': True})


# Slide decks hosted elsewhere (Gamma etc.), shown in the lesson viewer as an
# iframe. They live in code, not on the uploads volume, so a lost upload can't
# blank the lesson.
# 'slides': image renders of the deck (bundled_materials/learn/<prefix>NN.jpg,
# titles in slide_captions/<captions>); 'range' = first..last slide number for
# that session. The lesson shows these first, since they always load; learners
# can switch to the Gamma version (the whole course deck).
# Vibe Coding uses the "Work Smarter with AI" deck: intro + Class 1, then one
# class per session.
EMBED_CURRICULUM = [
    {'include': ['vibe coding'], 'session': n, 'title': f'SESSION {n} - VIBE CODING',
     'url': 'https://gamma.app/embed/ey9xbn8sgb5hp43',
     'slides': {'prefix': 'wsai-', 'captions': 'wsai.json', 'range': rng}}
    for n, rng in ((1, (1, 20)), (2, (21, 42)), (3, (43, 53)), (4, (54, 68)))
]


def _sync_embed_slides(material, slides_spec):
    """Make the material's LessonSlide rows match the bundled slide images."""
    import json as _json
    learn_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'materials', 'learn')
    prefix = slides_spec['prefix']
    files = sorted(f for f in (os.listdir(learn_dir) if os.path.isdir(learn_dir) else [])
                   if f.startswith(prefix) and f.lower().endswith(('.jpg', '.png')))
    if not files:
        return
    try:
        with open(os.path.join(os.path.dirname(__file__), 'slide_captions',
                               slides_spec['captions']), encoding='utf-8') as fh:
            captions = _json.load(fh)
    except Exception:
        captions = []
    want = [(f'/uploads/materials/learn/{f}', captions[i] if i < len(captions) else '')
            for i, f in enumerate(files)]
    lo, hi = slides_spec.get('range', (1, len(want)))
    want = want[lo - 1:hi]
    have = [(s.image_url, s.caption or '') for s in material.slides]
    if have == want:
        return
    LessonSlide.query.filter_by(material_id=material.id).delete()
    for i, (url, cap) in enumerate(want):
        db.session.add(LessonSlide(material_id=material.id, image_url=url,
                                   caption=cap, order_index=i))


def seed_embed_curriculum_materials():
    """Add each EMBED_CURRICULUM deck to its matching courses if missing, and
    drop any HTML deck in that same session whose file is gone from disk (it
    only ever showed 'Not Found'). Idempotent; never blocks startup."""
    materials_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'materials')
    for spec in EMBED_CURRICULUM:
        for course in _courses_matching(spec['include'], spec.get('exclude', ())):
            try:
                mats = Material.query.filter_by(course_id=course.id, session=spec['session']).all()
                for m in mats:
                    if (m.file_type in ('html', 'htm') and m.filename != spec['url']
                            and not os.path.exists(os.path.join(materials_dir, m.filename))):
                        MaterialProgress.query.filter_by(material_id=m.id).delete()
                        LastLesson.query.filter_by(material_id=m.id).delete()
                        Quiz.query.filter_by(gates_material_id=m.id).update({'gates_material_id': None})
                        db.session.delete(m)
                # One deck can back several sessions, so match on the session too.
                mat = Material.query.filter_by(course_id=course.id, session=spec['session'],
                                               filename=spec['url']).first()
                if not mat:
                    mat = Material(
                        course_id=course.id, session=spec['session'], title=spec['title'],
                        description='Session slides', filename=spec['url'],
                        file_type='embed', file_size='Embed',
                        is_published=True, order_index=spec['session'],
                    )
                    db.session.add(mat)
                    db.session.flush()
                if spec.get('slides'):
                    _sync_embed_slides(mat, spec['slides'])
                db.session.commit()
            except Exception as exc:
                db.session.rollback()
                app.logger.warning('Embed curriculum seed failed for course %s: %s', course.id, exc)


_STARTUP_SEED_LOCK_KEY = 72510001  # any fixed number, shared by all workers


@contextmanager
def _startup_seed_lock():
    """Postgres advisory lock so only one gunicorn worker runs the startup
    seeders at a time. Held on its own connection (the seeders use the normal
    session), released at the end. If the lock can't be taken within 25s, or
    the database isn't Postgres (local SQLite), seeding just runs unlocked as
    before - the existing dedupe steps still clean up after a race."""
    conn = None
    if db.engine.dialect.name == 'postgresql':
        try:
            conn = db.engine.connect()
            conn.execute(text("SET lock_timeout = '25s'"))
            conn.execute(text('SELECT pg_advisory_lock(:k)'), {'k': _STARTUP_SEED_LOCK_KEY})
        except Exception as exc:
            app.logger.warning('Startup seed lock not taken, seeding unlocked: %s', exc)
            if conn is not None:
                conn.invalidate()
                conn.close()
            conn = None
    try:
        yield
    finally:
        if conn is not None:
            try:
                conn.execute(text('SELECT pg_advisory_unlock(:k)'), {'k': _STARTUP_SEED_LOCK_KEY})
                conn.commit()
            except Exception:
                conn.invalidate()  # drop the connection so the lock can't linger in the pool
            finally:
                conn.close()


def _looks_like_session_deck(material):
    """True if a material reads as a session's slide deck (something a teacher
    might upload to replace our bundled deck), not homework or another extra."""
    title = (material.title or '').strip().lower()
    if title.startswith(('homework', 'practice', 'exercise', 'assignment', 'quiz', 'project brief')):
        return False
    return True


def seed_course_curriculum_materials():
    """Real per-session lesson decks (curriculum_seed.py) for Python
    Fundamentals and Machine Learning. Each session file already has its own
    slide nav, so it's stored as a single HTML Material (like the site's
    existing 'Session_NN_Student_*.html' decks) rather than split into
    LessonSlide rows. Gated by week like any other Material.

    Only ADDS materials that don't already exist (matched by filename) -
    never edits or removes a material a teacher has already customised.
    Also never adds a second lesson to a session that already has ANY
    material under a different filename - a course with its own
    teacher-curated "Python Basics" for Session 1 never gets a competing
    "Session 01: Python Basics" from here too. If an earlier run of this
    function already created that kind of duplicate (matched precisely by
    one of this spec's own known filenames), it is removed here.
    Bumps a course's total_sessions up (never down) so every session is
    reachable. Each course commits on its own, so one course failing (a bad
    row, a locked file, anything) can never roll back another course's
    materials in the same run. Idempotent, never blocks startup.

    Assumes _sync_bundled_materials() already ran this start, so every
    filename curriculum_seed.py references is already on disk."""
    try:
        from curriculum_seed import CURRICULUM
    except Exception as exc:
        app.logger.warning('Course curriculum material seed skipped (import): %s', exc)
        return
    materials_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'materials')
    for spec in CURRICULUM:
        try:
            q = Course.query
            for term in spec['include']:
                q = q.filter(db.func.lower(Course.title).like(f'%{term}%'))
            for term in spec.get('exclude', []):
                q = q.filter(~db.func.lower(Course.title).like(f'%{term}%'))
            courses = q.all()
        except Exception as exc:
            db.session.rollback()
            app.logger.warning('Course curriculum material seed: lookup for %r failed: %s',
                               spec['include'], exc)
            continue
        for course in courses:
            try:
                # One-time correction: an earlier, looser course-match wrote this
                # course's ML sessions at 1-N (colliding with its Python sessions)
                # instead of offset after them. Delete those specific rows so the
                # add-if-missing loop below recreates them at the right session.
                cutoff = spec.get('fixup_ml_cutoff')
                if cutoff:
                    wrong = Material.query.filter(
                        Material.course_id == course.id,
                        Material.filename.like('ml-session-%'),
                        Material.session <= cutoff,
                    ).all()
                    for m in wrong:
                        db.session.delete(m)
                    if wrong:
                        db.session.flush()

                extras = spec.get('extras', [])
                # Extras count as our own too, so a practice-file bundle never
                # looks like "other material" that would displace the deck.
                own_filenames = ({fn for _, _, fn in spec['sessions']}
                                 | {fn for _, _, fn, _ in extras})
                existing_materials = Material.query.filter_by(course_id=course.id).all()

                # gunicorn runs this startup in every worker at once, so two
                # workers can both see a file as missing and both add it. Keep
                # the oldest row per own filename and drop the rest (only our
                # own files - never a teacher's upload).
                kept, dupes = {}, []
                for m in sorted(existing_materials, key=lambda m: m.id):
                    if m.filename not in own_filenames:
                        continue
                    if m.filename in kept:
                        dupes.append(m)
                    else:
                        kept[m.filename] = m
                for m in dupes:
                    MaterialProgress.query.filter_by(material_id=m.id).delete()
                    LastLesson.query.filter_by(material_id=m.id).delete()
                    Quiz.query.filter_by(gates_material_id=m.id).update({'gates_material_id': None})
                    db.session.delete(m)
                if dupes:
                    db.session.flush()
                    dupe_ids = {m.id for m in dupes}
                    existing_materials = [m for m in existing_materials if m.id not in dupe_ids]
                existing_filenames = {m.filename for m in existing_materials}

                # Keep the title in sync for our own known files if a session's
                # deck got replaced with a new topic (e.g. pf-session-07.html
                # went from "Vibe Coding & Capstone" to "Building Your Own
                # Software") - never touches a teacher-set title since this
                # only matches by filenames this spec itself owns.
                title_by_filename = {fn: title for _, title, fn in spec['sessions']}
                for m in existing_materials:
                    new_title = title_by_filename.get(m.filename)
                    if new_title and m.title != new_title:
                        m.title = new_title

                # Cleanup: remove any of OUR OWN files that duplicate a session
                # which already has a different-filename material (teacher content,
                # or content from before this per-session check existed).
                # Homework, practice files and other non-deck uploads sit
                # alongside a session's slides rather than replacing them, so
                # only another *slide deck* counts as the teacher's version.
                # (Python Intermediate has Homework 1-7 in sessions 1-7; counting
                # those made every session look "taken" and no slides were added.)
                sessions_with_other_material = {
                    m.session for m in existing_materials
                    if m.filename not in own_filenames and m.session
                    and _looks_like_session_deck(m)
                }
                for m in existing_materials:
                    if m.filename in own_filenames and m.session in sessions_with_other_material:
                        MaterialProgress.query.filter_by(material_id=m.id).delete()
                        LastLesson.query.filter_by(material_id=m.id).delete()
                        Quiz.query.filter_by(gates_material_id=m.id).update({'gates_material_id': None})
                        db.session.delete(m)
                        existing_filenames.discard(m.filename)
                if sessions_with_other_material:
                    db.session.flush()

                max_session = max(n for n, _, _ in spec['sessions'])
                if (course.total_sessions or 0) < max_session:
                    course.total_sessions = max_session
                added = 0
                for session_num, title, filename in spec['sessions']:
                    if filename in existing_filenames:
                        continue
                    if session_num in sessions_with_other_material:
                        continue
                    fpath = os.path.join(materials_dir, filename)
                    if not os.path.exists(fpath):
                        app.logger.warning(
                            'Course curriculum material seed: %s missing on disk for course %s (%r)',
                            filename, course.id, course.title)
                        continue
                    db.session.add(Material(
                        course_id=course.id, session=session_num, title=title,
                        description='Session slides', filename=filename,
                        file_type='html', file_size=human_size(fpath),
                        is_published=True, order_index=session_num,
                    ))
                    added += 1
                # Per-session extras (e.g. practice data zips), listed after the
                # session's deck. Same add-if-missing rule as the decks.
                for session_num, title, filename, description in extras:
                    if filename in existing_filenames:
                        continue
                    fpath = os.path.join(materials_dir, filename)
                    if not os.path.exists(fpath):
                        app.logger.warning(
                            'Course curriculum material seed: extra %s missing on disk for course %s (%r)',
                            filename, course.id, course.title)
                        continue
                    db.session.add(Material(
                        course_id=course.id, session=session_num, title=title,
                        description=description, filename=filename,
                        file_type=filename.rsplit('.', 1)[-1].lower(),
                        file_size=human_size(fpath),
                        is_published=True, order_index=session_num + 1,
                    ))
                    added += 1
                db.session.commit()
                if added:
                    app.logger.info('Course curriculum material seed: added %d material(s) to course %s (%r)',
                                    added, course.id, course.title)
            except Exception as exc:
                db.session.rollback()
                app.logger.warning('Course curriculum material seed: course %s (%r) failed: %s',
                                   course.id, course.title, exc)


# ─────────────────────────────────────────────
# Init DB & run
# ─────────────────────────────────────────────
membership.init_app(app, student_required, admin_required, _csv_safe)
membership_rewards.init_app(app, student_required, admin_required)

with app.app_context():
    try:
        db.create_all()
    except Exception:
        # Both gunicorn workers start together, so on the first boot with new
        # tables one can lose the race to create them. They exist by now.
        time.sleep(1)
        db.create_all()
    try:
        membership.ensure_defaults()
        membership_rewards.ensure_defaults()
    except Exception:      # Member Club must never stop the LMS from starting
        db.session.rollback()
        app.logger.exception('Member Club setup failed')
    # Safe column migrations (SQLite doesn't support ALTER TABLE ADD IF NOT EXISTS)
    from sqlalchemy import text, inspect as sa_inspect
    try:
        insp = sa_inspect(db.engine)
        existing = {c['name'] for c in insp.get_columns('enrollments')}
        with db.engine.connect() as conn:
            if 'receipt_file' not in existing:
                conn.execute(text('ALTER TABLE enrollments ADD COLUMN receipt_file VARCHAR(300)'))
                conn.commit()
            if 'class_timing' not in existing:
                conn.execute(text('ALTER TABLE enrollments ADD COLUMN class_timing VARCHAR(300)'))
                conn.commit()
            if 'class_format' not in existing:
                conn.execute(text('ALTER TABLE enrollments ADD COLUMN class_format VARCHAR(20)'))
                conn.commit()
            if 'cohort_id' not in existing:
                conn.execute(text('ALTER TABLE enrollments ADD COLUMN cohort_id INTEGER'))
                conn.commit()
            if 'week_override' not in existing:
                conn.execute(text('ALTER TABLE enrollments ADD COLUMN week_override INTEGER'))
                conn.commit()
            if 'teacher_id' not in existing:
                conn.execute(text('ALTER TABLE enrollments ADD COLUMN teacher_id INTEGER'))
                conn.commit()
    except Exception:
        pass
    try:
        insp2 = sa_inspect(db.engine)
        course_cols = {c['name'] for c in insp2.get_columns('courses')}
        with db.engine.connect() as conn:
            if 'start_date' not in course_cols:
                conn.execute(text('ALTER TABLE courses ADD COLUMN start_date DATE'))
                conn.commit()
    except Exception:
        pass
    try:
        insp3 = sa_inspect(db.engine)
        course_cols2 = {c['name'] for c in insp3.get_columns('courses')}
        with db.engine.connect() as conn:
            if 'programme' not in course_cols2:
                conn.execute(text('ALTER TABLE courses ADD COLUMN programme VARCHAR(100)'))
                conn.commit()
    except Exception:
        pass
    # Safe migrations for new user columns
    try:
        insp4 = sa_inspect(db.engine)
        user_cols = {c['name'] for c in insp4.get_columns('users')}
        with db.engine.connect() as conn:
            if 'language_pref' not in user_cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN language_pref VARCHAR(5) DEFAULT 'en'"))
                conn.commit()
            if 'is_active' not in user_cols:
                _bool_true = 'TRUE' if db.engine.dialect.name == 'postgresql' else '1'
                conn.execute(text(f'ALTER TABLE users ADD COLUMN is_active BOOLEAN DEFAULT {_bool_true}'))
                conn.commit()
            if 'last_login' not in user_cols:
                conn.execute(text('ALTER TABLE users ADD COLUMN last_login TIMESTAMP'))
                conn.commit()
            if 'temp_password' not in user_cols:
                conn.execute(text('ALTER TABLE users ADD COLUMN temp_password VARCHAR(100)'))
                conn.commit()
            if 'bill_company_name' not in user_cols:
                conn.execute(text('ALTER TABLE users ADD COLUMN bill_company_name VARCHAR(200)'))
                conn.commit()
            if 'bill_business_reg_number' not in user_cols:
                conn.execute(text('ALTER TABLE users ADD COLUMN bill_business_reg_number VARCHAR(100)'))
                conn.commit()
            if 'bill_sst_number' not in user_cols:
                conn.execute(text('ALTER TABLE users ADD COLUMN bill_sst_number VARCHAR(100)'))
                conn.commit()
            if 'bill_company_address' not in user_cols:
                conn.execute(text('ALTER TABLE users ADD COLUMN bill_company_address TEXT'))
                conn.commit()
    except Exception:
        pass
    # A3 — Course language + seat_cap columns
    try:
        insp_c = sa_inspect(db.engine)
        course_cols3 = {c['name'] for c in insp_c.get_columns('courses')}
        with db.engine.connect() as conn:
            if 'language' not in course_cols3:
                conn.execute(text("ALTER TABLE courses ADD COLUMN language VARCHAR(5) DEFAULT 'en'"))
                conn.commit()
            if 'seat_cap' not in course_cols3:
                conn.execute(text('ALTER TABLE courses ADD COLUMN seat_cap INTEGER'))
                conn.commit()
    except Exception:
        pass

    # A5 — Material is_published, publish_at, order_index
    try:
        insp_m = sa_inspect(db.engine)
        mat_cols = {c['name'] for c in insp_m.get_columns('materials')}
        with db.engine.connect() as conn:
            if 'is_published' not in mat_cols:
                _bool_true = 'TRUE' if db.engine.dialect.name == 'postgresql' else '1'
                conn.execute(text(f'ALTER TABLE materials ADD COLUMN is_published BOOLEAN DEFAULT {_bool_true}'))
                conn.commit()
            if 'publish_at' not in mat_cols:
                conn.execute(text('ALTER TABLE materials ADD COLUMN publish_at TIMESTAMP'))
                conn.commit()
            if 'order_index' not in mat_cols:
                conn.execute(text('ALTER TABLE materials ADD COLUMN order_index INTEGER DEFAULT 0'))
                conn.commit()
    except Exception:
        pass

    # Registration: preferred location (from the form.codencode.my portal)
    try:
        reg_cols = {c['name'] for c in sa_inspect(db.engine).get_columns('registrations')}
        with db.engine.connect() as conn:
            if 'location' not in reg_cols:
                conn.execute(text('ALTER TABLE registrations ADD COLUMN location VARCHAR(100)'))
                conn.commit()
            if 'source' not in reg_cols:
                conn.execute(text('ALTER TABLE registrations ADD COLUMN source VARCHAR(20)'))
                conn.commit()
            if 'status' not in reg_cols:
                conn.execute(text("ALTER TABLE registrations ADD COLUMN status VARCHAR(20) DEFAULT 'new'"))
                conn.commit()
            if 'user_id' not in reg_cols:
                conn.execute(text('ALTER TABLE registrations ADD COLUMN user_id INTEGER'))
                conn.commit()
            if 'finance_invoice_number' not in reg_cols:
                conn.execute(text('ALTER TABLE registrations ADD COLUMN finance_invoice_number VARCHAR(40)'))
                conn.commit()
            if 'finance_note' not in reg_cols:
                conn.execute(text('ALTER TABLE registrations ADD COLUMN finance_note VARCHAR(300)'))
                conn.commit()
        corp_cols = {c['name'] for c in sa_inspect(db.engine).get_columns('corporate_enquiries')}
        with db.engine.connect() as conn:
            if 'finance_quote_number' not in corp_cols:
                conn.execute(text('ALTER TABLE corporate_enquiries ADD COLUMN finance_quote_number VARCHAR(40)'))
                conn.commit()
            for col, ddl in (('ssm', 'VARCHAR(40)'), ('mycoid', 'VARCHAR(40)'), ('contact_role', 'VARCHAR(80)'),
                             ('mode', 'VARCHAR(40)'), ('preferred_dates', 'VARCHAR(100)'),
                             ('start_time', 'VARCHAR(10)'), ('end_time', 'VARCHAR(10)'), ('participants', 'TEXT')):
                if col not in corp_cols:
                    conn.execute(text(f'ALTER TABLE corporate_enquiries ADD COLUMN {col} {ddl}'))
                    conn.commit()
            if 'finance_note' not in corp_cols:
                conn.execute(text('ALTER TABLE corporate_enquiries ADD COLUMN finance_note VARCHAR(300)'))
                conn.commit()
    except Exception:
        pass

    try:
        insp_rec = sa_inspect(db.engine)
        rec_cols = {c['name'] for c in insp_rec.get_columns('recordings')}
        with db.engine.connect() as conn:
            if 'recording_url' not in rec_cols:
                conn.execute(text('ALTER TABLE recordings ADD COLUMN recording_url VARCHAR(1000)'))
                conn.commit()
            if 'source_type' not in rec_cols:
                conn.execute(text("ALTER TABLE recordings ADD COLUMN source_type VARCHAR(20) DEFAULT 'upload'"))
                conn.commit()
            if 'cohort_id' not in rec_cols:
                conn.execute(text('ALTER TABLE recordings ADD COLUMN cohort_id INTEGER'))
                conn.commit()
    except Exception:
        pass

    # Cohort: schedule, notes, end_date, teacher assignment columns
    try:
        insp_coh = sa_inspect(db.engine)
        coh_cols = {c['name'] for c in insp_coh.get_columns('cohorts')}
        with db.engine.connect() as conn:
            if 'schedule' not in coh_cols:
                conn.execute(text('ALTER TABLE cohorts ADD COLUMN schedule TEXT'))
                conn.commit()
            if 'notes' not in coh_cols:
                conn.execute(text('ALTER TABLE cohorts ADD COLUMN notes TEXT'))
                conn.commit()
            if 'end_date' not in coh_cols:
                conn.execute(text('ALTER TABLE cohorts ADD COLUMN end_date DATE'))
                conn.commit()
            if 'teacher_id' not in coh_cols:
                conn.execute(text('ALTER TABLE cohorts ADD COLUMN teacher_id INTEGER'))
                conn.commit()
            if 'zoom_link' not in coh_cols:
                conn.execute(text('ALTER TABLE cohorts ADD COLUMN zoom_link VARCHAR(500)'))
                conn.commit()
            if 'zoom_meeting_id' not in coh_cols:
                conn.execute(text('ALTER TABLE cohorts ADD COLUMN zoom_meeting_id VARCHAR(50)'))
                conn.commit()
    except Exception:
        pass

    # Timetable: cohort scoping and editable timing columns
    try:
        insp_tt = sa_inspect(db.engine)
        tt_cols = {c['name'] for c in insp_tt.get_columns('timetable_sessions')}
        with db.engine.connect() as conn:
            for col, ddl in [
                ('cohort_id',  'INTEGER'),
                ('day_name',   'VARCHAR(20)'),
                ('time_start', 'VARCHAR(5)'),
                ('time_end',   'VARCHAR(5)'),
                ('day_offset', 'INTEGER'),
            ]:
                if col not in tt_cols:
                    conn.execute(text(f'ALTER TABLE timetable_sessions ADD COLUMN {col} {ddl}'))
                    conn.commit()
    except Exception:
        pass

    # Payment amount, method, paid_at columns (receipt + QR feature)
    try:
        insp_pay = sa_inspect(db.engine)
        pay_cols = {c['name'] for c in insp_pay.get_columns('enrollments')}
        with db.engine.connect() as conn:
            if 'payment_amount' not in pay_cols:
                conn.execute(text('ALTER TABLE enrollments ADD COLUMN payment_amount REAL'))
                conn.commit()
            if 'payment_discount_amount' not in pay_cols:
                conn.execute(text('ALTER TABLE enrollments ADD COLUMN payment_discount_amount REAL'))
                conn.commit()
            if 'payment_discount_reason' not in pay_cols:
                conn.execute(text('ALTER TABLE enrollments ADD COLUMN payment_discount_reason VARCHAR(200)'))
                conn.commit()
            if 'payment_method' not in pay_cols:
                conn.execute(text('ALTER TABLE enrollments ADD COLUMN payment_method VARCHAR(50)'))
                conn.commit()
            if 'paid_at' not in pay_cols:
                conn.execute(text('ALTER TABLE enrollments ADD COLUMN paid_at TIMESTAMP'))
                conn.commit()
            if 'document_number' not in pay_cols:
                conn.execute(text('ALTER TABLE enrollments ADD COLUMN document_number INTEGER'))
                conn.commit()
    except Exception:
        pass

    # ── "week" → "session" terminology rename ──────────────────────────────────
    # Renames columns in place (data preserved) rather than add+backfill+drop,
    # since this is a straight 1:1 rename with no data reshaping needed.
    # RENAME COLUMN is supported by both Postgres and modern SQLite (3.25+).
    _week_to_session_renames = [
        ('courses',           'weeks',        'total_sessions'),
        ('courses',           'current_week', 'current_session'),
        ('cohorts',           'current_week', 'current_session'),
        ('materials',         'week',         'session'),
        ('assignments',       'week',         'session'),
        ('attendance',        'week',         'session'),
        ('quizzes',           'week',         'session'),
        ('discussion_posts',  'week',         'session'),
    ]
    for table, old_col, new_col in _week_to_session_renames:
        try:
            insp_r = sa_inspect(db.engine)
            cols = {c['name'] for c in insp_r.get_columns(table)}
            if old_col in cols and new_col not in cols:
                with db.engine.connect() as conn:
                    conn.execute(text(f'ALTER TABLE {table} RENAME COLUMN {old_col} TO {new_col}'))
                    conn.commit()
        except Exception:
            pass

    # ── Teacher profile columns migration ────────────────────────────────────────
    try:
        insp_tp = sa_inspect(db.engine)
        u_cols  = {c['name'] for c in insp_tp.get_columns('users')}
        with db.engine.connect() as conn:
            for col, ddl in [
                ('title',           'VARCHAR(120)'),
                ('bio',             'TEXT'),
                ('education',       'TEXT'),
                ('experience',      'TEXT'),
                ('specializations', 'VARCHAR(300)'),
                ('website',         'VARCHAR(300)'),
                ('linkedin',        'VARCHAR(300)'),
                ('avatar_filename',  'VARCHAR(300)'),
            ]:
                if col not in u_cols:
                    conn.execute(text(f'ALTER TABLE users ADD COLUMN {col} {ddl}'))
                    conn.commit()
    except Exception:
        pass

    # ── teacher_id on courses ─────────────────────────────────────────────────
    try:
        insp_tc = sa_inspect(db.engine)
        c_cols  = {c['name'] for c in insp_tc.get_columns('courses')}
        if 'teacher_id' not in c_cols:
            with db.engine.connect() as conn:
                conn.execute(text('ALTER TABLE courses ADD COLUMN teacher_id INTEGER'))
                conn.commit()
    except Exception:
        pass

    # ── HRDC details on courses ───────────────────────────────────────────────
    try:
        insp_hrdc = sa_inspect(db.engine)
        hrdc_cols = {c['name'] for c in insp_hrdc.get_columns('courses')}
        hrdc_bool = 'BOOLEAN DEFAULT FALSE' if db.engine.dialect.name == 'postgresql' else 'BOOLEAN DEFAULT 0'
        with db.engine.connect() as conn:
            for col, ddl in [
                ('hrdc_claimable',    hrdc_bool),
                ('hrdc_scheme',       'VARCHAR(40)'),
                ('hrdc_course_code',  'VARCHAR(40)'),
                ('hrdc_cost_per_pax', 'VARCHAR(40)'),
            ]:
                if col not in hrdc_cols:
                    conn.execute(text(f'ALTER TABLE courses ADD COLUMN {col} {ddl}'))
                    conn.commit()
    except Exception:
        pass

    # Workshop feature columns. Existing deployed databases may already have
    # early workshop tables, and create_all() will not add missing columns.
    try:
        insp_ws = sa_inspect(db.engine)
        timestamp_ddl = 'TIMESTAMP' if db.engine.dialect.name == 'postgresql' else 'DATETIME'
        bool_default_ddl = 'BOOLEAN DEFAULT FALSE' if db.engine.dialect.name == 'postgresql' else 'BOOLEAN DEFAULT 0'
        with db.engine.connect() as conn:
            if insp_ws.has_table('workshops'):
                workshop_cols = {c['name'] for c in insp_ws.get_columns('workshops')}
                for col, ddl in [
                    ('description',    'TEXT'),
                    ('duration_hours', 'FLOAT DEFAULT 4'),
                    ('price_per_pax',  'FLOAT'),
                    ('created_at',     timestamp_ddl),
                ]:
                    if col not in workshop_cols:
                        conn.execute(text(f'ALTER TABLE workshops ADD COLUMN {col} {ddl}'))
                        conn.commit()
                if db.engine.dialect.name == 'postgresql':
                    for col in ['workshop_date', 'start_time', 'end_time']:
                        if col in workshop_cols:
                            conn.execute(text(f'ALTER TABLE workshops ALTER COLUMN {col} DROP NOT NULL'))
                            conn.commit()

            if insp_ws.has_table('workshop_runs'):
                run_cols = {c['name'] for c in insp_ws.get_columns('workshop_runs')}
                for col, ddl in [
                    ('end_datetime',      timestamp_ddl),
                    ('venue',             'VARCHAR(300)'),
                    ('capacity',          'INTEGER'),
                    ('price_per_pax',     'FLOAT'),
                    ('teacher_id',        'INTEGER'),
                    ('google_review_url', 'VARCHAR(500)'),
                    ('feedback_token',    'VARCHAR(32)'),
                    ('created_at',        timestamp_ddl),
                ]:
                    if col not in run_cols:
                        conn.execute(text(f'ALTER TABLE workshop_runs ADD COLUMN {col} {ddl}'))
                        conn.commit()

            if insp_ws.has_table('workshop_attendees'):
                attendee_cols = {c['name'] for c in insp_ws.get_columns('workshop_attendees')}
                for col, ddl in [
                    ('attended',        bool_default_ddl),
                    ('payment_status',  "VARCHAR(20) DEFAULT 'pending'"),
                    ('payment_amount',  'FLOAT'),
                    ('payment_method',  'VARCHAR(50)'),
                    ('paid_at',         timestamp_ddl),
                    ('document_number', 'INTEGER'),
                    ('registered_at',   timestamp_ddl),
                ]:
                    if col not in attendee_cols:
                        conn.execute(text(f'ALTER TABLE workshop_attendees ADD COLUMN {col} {ddl}'))
                        conn.commit()

            if insp_ws.has_table('workshop_feedback'):
                feedback_cols = {c['name'] for c in insp_ws.get_columns('workshop_feedback')}
                for col, ddl in [
                    ('attendee_id',     'INTEGER'),
                    ('event_rating',    'INTEGER'),
                    ('teacher_rating',  'INTEGER'),
                    ('comment',         'TEXT'),
                    ('submitted_at',    timestamp_ddl),
                ]:
                    if col not in feedback_cols:
                        conn.execute(text(f'ALTER TABLE workshop_feedback ADD COLUMN {col} {ddl}'))
                        conn.commit()
    except Exception:
        app.logger.exception('Workshop schema migration failed')

    try:
        repair_workshop_attendee_logins()
    except Exception:
        db.session.rollback()
        app.logger.exception('Workshop attendee login repair failed')

    # Learn UI: new columns on existing tables (lesson_slides / material_progress
    # are created by create_all() above). SQLite has no ADD COLUMN IF NOT EXISTS.
    try:
        insp = sa_inspect(db.engine)
        _bool_false = 'FALSE' if db.engine.dialect.name == 'postgresql' else '0'
        learn_cols = {
            'courses':   [('icon', 'VARCHAR(40)'), ('tagline', 'VARCHAR(300)')],
            'materials': [('icon', 'VARCHAR(40)'), ('duration_label', 'VARCHAR(20)'),
                          ('keypoints', 'TEXT')],
            'quizzes':   [('is_required', f'BOOLEAN DEFAULT {_bool_false}'),
                          ('gates_material_id', 'INTEGER')],
            'certificates': [('certificate_date', 'DATE')],
        }
        with db.engine.connect() as conn:
            for table, cols in learn_cols.items():
                existing = {c['name'] for c in insp.get_columns(table)}
                for col, ddl in cols:
                    if col not in existing:
                        conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {col} {ddl}'))
                        conn.commit()
    except Exception:
        app.logger.exception('Learn UI schema migration failed')

    # Existing installs may have courses from before teacher assignment existed.
    # When there is only one teacher, make that teacher the owner so their portal
    # does not come up empty after the migration.
    try:
        teachers = User.query.filter_by(role='teacher').all()
        if len(teachers) == 1:
            Course.query.filter(Course.teacher_id.is_(None)).update(
                {Course.teacher_id: teachers[0].id},
                synchronize_session=False
            )
            db.session.commit()
    except Exception:
        db.session.rollback()

    # gunicorn starts 2 workers and each runs this block at the same moment,
    # so both could see a deck/quiz as missing and both add it (that's how
    # Python Intermediate got every session deck twice). Run the seeders
    # one worker at a time; the second then finds everything in place.
    with _startup_seed_lock():
        seed_demo()
        seed_predefined_workshops()
        seed_python_fundamentals_quizzes()
        seed_python_homework()
        _sync_bundled_materials()
        enforce_python_fundamentals_curriculum_materials()
        enforce_python_intermediate_curriculum_materials()
        enforce_cybersecurity_curriculum_materials()
        seed_course_curriculum_materials()
        seed_embed_curriculum_materials()
        seed_ml_quizzes()
        seed_ml_homework_and_assignment()
        _dedupe_quizzes_by_title()
        _dedupe_assignments_by_title()
    _start_scheduler()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(debug=True, host='0.0.0.0', port=port)
