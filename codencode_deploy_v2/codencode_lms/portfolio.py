"""
Member Club phase 3: student portfolios
=======================================
A member picks work from their courses, describes it and adds a screenshot. A
teacher or admin approves it before it counts as part of the portfolio.

Nothing here is public. A project is visible to the student who made it, the
teachers who teach that student in that course, and admins. Any change by the
student sends the project back for approval.
"""

import io
import os
import uuid
from datetime import datetime

from flask import current_app, jsonify, request, send_from_directory
from flask_login import current_user, login_required
from PIL import Image, ImageOps
from sqlalchemy.orm import joinedload

import membership as mc
from models import (db, to_myt, Assignment, Certificate, Course, Enrollment, Membership,
                    Notification, PortfolioProject, Submission)

MAX_PROJECTS = 30
MAX_TITLE, MAX_DESCRIPTION, MAX_NOTE = 120, 1500, 500
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
_IMAGE_SIDE = 1600


class Invalid(ValueError):
    """The message is shown to the user."""


# ── Images ────────────────────────────────────
def _folder():
    return os.path.join(current_app.config['UPLOAD_FOLDER'], 'portfolio')


def _save_image(file):
    """Store a fresh JPEG, never the uploaded file: this drops photo metadata
    such as the location, and anything that is not really a picture."""
    raw = file.read(MAX_IMAGE_BYTES + 1)
    if len(raw) > MAX_IMAGE_BYTES:
        raise Invalid('The picture must be smaller than 8 MB')
    try:
        with Image.open(io.BytesIO(raw), formats=('JPEG', 'PNG', 'WEBP')) as img:
            if img.width * img.height > MAX_IMAGE_PIXELS:
                raise Invalid('The picture is too large. Try a smaller one.')
            img = ImageOps.exif_transpose(img).convert('RGBA')
            img.thumbnail((_IMAGE_SIDE, _IMAGE_SIDE))
            flat = Image.new('RGB', img.size, 'white')
            flat.paste(img, mask=img.getchannel('A'))
    except Invalid:
        raise
    except Exception:       # Pillow raises many types for damaged files
        raise Invalid('Use a JPG, PNG or WebP picture')
    os.makedirs(_folder(), exist_ok=True)
    name = f'{uuid.uuid4().hex}.jpg'
    flat.save(os.path.join(_folder(), name), 'JPEG', quality=85)
    return name


def _remove_image(name):
    if not name:
        return
    try:
        os.remove(os.path.join(_folder(), os.path.basename(name)))
    except FileNotFoundError:
        pass
    except OSError:
        current_app.logger.warning('Could not remove a portfolio picture')


def delete_for_user(user_id):
    """Called before a student account is deleted. Does not commit. Returns the
    pictures to remove afterwards, as (folder, filename)."""
    files = {('portfolio', p.image) for p in PortfolioProject.query.filter_by(user_id=user_id) if p.image}
    PortfolioProject.query.filter_by(user_id=user_id).delete(synchronize_session=False)
    return files


# ── Data ──────────────────────────────────────
def _project_dict(p):
    # A submission can be deleted with its assignment. The project stays.
    work = p.submission if p.submission and p.submission.student_id == p.user_id else None
    return {
        'id': p.id, 'title': p.title, 'description': p.description or '', 'status': p.status,
        'note': p.review_note or '', 'version': p.version,
        'course': p.course.title if p.course else '',
        'work': work.assignment.title if work else '',
        'image': f'/api/portfolio/{p.id}/image?v={p.version}' if p.image else '',
        'updated': to_myt(p.updated_at).strftime('%Y-%m-%d'),
    }


def _load(query):
    return query.options(joinedload(PortfolioProject.user), joinedload(PortfolioProject.course),
                         joinedload(PortfolioProject.submission).joinedload(Submission.assignment))


def _sources(user_id):
    """What a project can be about: work handed in, or a course in general."""
    subs = (Submission.query.join(Assignment).options(joinedload(Submission.assignment))
            .filter(Submission.student_id == user_id).order_by(Submission.submitted_at.desc()).all())
    courses = (Course.query.join(Enrollment, Enrollment.course_id == Course.id)
               .filter(Enrollment.student_id == user_id).distinct().order_by(Course.title).all())
    names = {c.id: c.title for c in courses}
    return {
        'work': [{'value': f'work:{s.id}', 'title': s.assignment.title, 'course': names[s.assignment.course_id]}
                 for s in subs if s.assignment.course_id in names],
        'courses': [{'value': f'course:{c.id}', 'title': c.title} for c in courses],
    }


def _apply_source(p, value):
    """Only the student's own submissions, and courses they are enrolled in."""
    kind, _, raw = (value or '').partition(':')
    if not raw.isascii() or not raw.isdigit() or len(raw) > 9 or kind not in ('work', 'course'):
        raise Invalid('Choose what this project is from')
    sub = None
    if kind == 'work':
        sub = Submission.query.filter_by(id=int(raw), student_id=current_user.id).first()
        course_id = sub.assignment.course_id if sub else None
    else:
        course_id = int(raw)
    if not course_id or not Enrollment.query.filter_by(student_id=current_user.id, course_id=course_id).first():
        raise Invalid('Choose what this project is from')
    p.submission_id, p.course_id = sub.id if sub else None, course_id


def _apply_text(p, form):
    title = ' '.join((form.get('title') or '').split())
    description = (form.get('description') or '').strip()
    if not title or len(title) > MAX_TITLE:
        raise Invalid(f'Enter a title of up to {MAX_TITLE} characters')
    if len(description) > MAX_DESCRIPTION:
        raise Invalid(f'Keep the description under {MAX_DESCRIPTION} characters')
    p.title, p.description = title, description


def is_open():
    s = mc.get_settings()
    return s['enabled'] and s['portfolio_open']


def send_image(p):
    """The caller has checked that this person may see the project."""
    resp = send_from_directory(_folder(), p.image, mimetype='image/jpeg')
    resp.headers['Cache-Control'] = 'private, no-store'     # shared classroom computers
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    return resp


def init_app(app, student_required, teacher_required, can_manage_course, student_scope, manageable_course_ids):

    def open_member():
        return Membership.query.filter_by(user_id=current_user.id, status='active').first() if is_open() else None

    def mine(pid):
        return PortfolioProject.query.filter_by(id=pid, user_id=current_user.id).first() if open_member() else None

    def may_review(p):
        """Admins see all. A teacher needs to teach this student in this course."""
        if current_user.role == 'admin':
            return True
        if current_user.role != 'teacher' or not p.course_id or not can_manage_course(p.course_id):
            return False
        scope = student_scope(p.course_id)
        return scope is None or p.user_id in scope

    def save(p, is_new):
        """Shared by add and edit. The new picture is removed if saving fails,
        the old one only once the change is stored."""
        old, new = p.image, None
        try:
            _apply_text(p, request.form)
            if is_new or request.form.get('source'):
                _apply_source(p, request.form.get('source'))
            file = request.files.get('image')
            if file and file.filename:
                new = p.image = _save_image(file)
            elif not old:
                raise Invalid('Add a picture of your project')
            p.status, p.review_note, p.reviewed_by, p.reviewed_at = 'pending', None, None, None
            p.updated_at = datetime.utcnow()
            if is_new:
                db.session.add(p)
            else:
                p.version += 1
            db.session.commit()
        except Exception as exc:
            db.session.rollback()
            _remove_image(new)
            if isinstance(exc, Invalid):
                return mc._bad(str(exc))
            raise
        if new:
            _remove_image(old)
        return jsonify({'project': _project_dict(p)}), 201 if is_new else 200

    # ── Student ──
    @app.route('/api/membership/portfolio')
    @student_required
    def api_portfolio():
        """Always the signed-in student. There is no ID to tamper with."""
        out = {'open': bool(open_member())}
        if out['open']:
            uid = current_user.id
            rows = _load(PortfolioProject.query.filter_by(user_id=uid)).order_by(PortfolioProject.id.desc())
            certs = Certificate.query.options(joinedload(Certificate.course)).filter_by(student_id=uid)
            out.update(projects=[_project_dict(p) for p in rows], sources=_sources(uid), max=MAX_PROJECTS,
                       certificates=[c.course.title for c in certs if c.is_released and c.course])
        resp = jsonify(out)
        resp.headers['Cache-Control'] = 'no-store'
        return resp

    @app.route('/api/membership/portfolio', methods=['POST'])
    @student_required
    def api_portfolio_add():
        if not open_member():
            return mc._bad('Portfolios are not open', 404)
        if PortfolioProject.query.filter_by(user_id=current_user.id).count() >= MAX_PROJECTS:
            return mc._bad(f'You can have up to {MAX_PROJECTS} projects. Delete one first.')
        return save(PortfolioProject(user_id=current_user.id, version=1), True)

    @app.route('/api/membership/portfolio/<int:pid>', methods=['POST', 'DELETE'])
    @student_required
    def api_portfolio_change(pid):
        p = mine(pid)
        if not p:
            return mc._bad('Project not found', 404)
        if request.method == 'POST':
            return save(p, False)
        image = p.image
        db.session.delete(p)
        db.session.commit()
        _remove_image(image)
        return jsonify({'ok': True})

    # ── Everyone who may see the project ──
    @app.route('/api/portfolio/<int:pid>/image')
    @login_required
    def api_portfolio_image(pid):
        p = mine(pid) if current_user.role == 'student' else db.session.get(PortfolioProject, pid)
        if not p or not p.image or (current_user.role != 'student' and not may_review(p)):
            return mc._bad('Picture not found', 404)
        return send_image(p)

    # ── Teachers and admins ──
    @app.route('/api/portfolio/review')
    @teacher_required
    def api_portfolio_review():
        query = _load(PortfolioProject.query)
        if current_user.role != 'admin':
            query = query.filter(PortfolioProject.course_id.in_(manageable_course_ids()))
        rows = [p for p in query.order_by(PortfolioProject.updated_at.desc()) if may_review(p)]
        resp = jsonify({'open': is_open(), 'projects': [
            {**_project_dict(p), 'student': p.user.name, 'student_id': p.user_id,
             'reviewed_by': p.reviewed_by or ''} for p in rows]})
        resp.headers['Cache-Control'] = 'no-store'
        return resp

    @app.route('/api/portfolio/<int:pid>/decide', methods=['POST'])
    @teacher_required
    def api_portfolio_decide(pid):
        data = request.get_json(silent=True) or {}
        p = PortfolioProject.query.filter_by(id=pid).with_for_update().first()
        if not p or not may_review(p):
            db.session.rollback()
            return mc._bad('Project not found', 404)
        approve, note = data.get('approve'), str(data.get('note') or '').strip()
        problem = None
        if type(approve) is not bool:
            problem = ('approve must be true or false', 400)
        elif not approve and not note:
            problem = ('Tell the student what to change', 400)
        elif len(note) > MAX_NOTE:
            problem = (f'Keep the note under {MAX_NOTE} characters', 400)
        elif data.get('version') != p.version:
            # Never approve something the reviewer has not seen.
            problem = ('The student just changed this project. Refresh to see it.', 409)
        if problem:
            db.session.rollback()
            return mc._bad(*problem)
        p.status = 'approved' if approve else 'changes'
        p.review_note, p.reviewed_by, p.reviewed_at = note or None, current_user.name, datetime.utcnow()
        # Fixed text only: the LMS shows notifications as HTML.
        db.session.add(Notification(user_id=p.user_id, link='/membership/portfolio', message=(
            'Your portfolio project was approved.' if approve
            else 'Your teacher asked for changes to a portfolio project.')))
        m = Membership.query.filter_by(user_id=p.user_id).first()
        mc._audit('portfolio_approved' if approve else 'portfolio_returned', m.member_id if m else None,
                  p.course.title if p.course else '')
        db.session.commit()
        return jsonify({'ok': True})
