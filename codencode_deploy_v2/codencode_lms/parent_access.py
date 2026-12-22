"""
Member Club phase 3: parent access
==================================
An admin makes a private link for a parent. It opens a read-only page about one
child: contact details, payments, lessons, grades, points and rewards, released
certificates and approved portfolio projects.

- The link works like a password. Only its hash is stored, so it is shown once
  and replaced if lost. An admin can cancel it at any time.
- The secret sits after the # in the address, which browsers never send to a
  server. It stays out of access logs and WhatsApp link previews.
- A parent never gets an LMS session, so none of the other endpoints open up.
"""

import hashlib
import secrets
from datetime import datetime

from flask import jsonify, request, send_from_directory
from flask_login import current_user
from sqlalchemy.orm import joinedload

import membership as mc
import membership_rewards
import portfolio
from models import (db, to_myt, Assignment, Certificate, Enrollment, Membership, ParentLink, PortfolioProject,
                    Quiz, QuizAttempt, Submission, User)

MAX_LINKS = 5       # per student


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _day(dt):
    return to_myt(dt).strftime('%Y-%m-%d') if dt else ''


def delete_for_user(user_id):
    ParentLink.query.filter_by(student_id=user_id).delete(synchronize_session=False)


def _audit(action, student_id):
    m = Membership.query.filter_by(user_id=student_id).first()
    mc._audit(action, m.member_id if m else None, '' if m else f'Student #{student_id}')


def create_link(student, label):
    """Commits, and returns the address. It can't be read back later. Raises
    ValueError when the student already has the most links allowed."""
    if ParentLink.query.filter_by(student_id=student.id, revoked_at=None).count() >= MAX_LINKS:
        raise ValueError(f'This student already has {MAX_LINKS} links. Cancel one first.')
    token = secrets.token_urlsafe(32)
    db.session.add(ParentLink(student_id=student.id, label=label, token_hash=_hash(token), created_by=current_user.id))
    _audit('parent_link_added', student.id)
    db.session.commit()
    return f'{mc._public_base()}/parent#{token}'


def _grades(student_id):
    work = (Submission.query.options(joinedload(Submission.assignment).joinedload(Assignment.course))
            .filter_by(student_id=student_id).order_by(Submission.submitted_at.desc()))
    best = {}       # one row per quiz: the highest score, the latest if tied
    for a in (QuizAttempt.query.options(joinedload(QuizAttempt.quiz).joinedload(Quiz.course))
              .filter(QuizAttempt.student_id == student_id, QuizAttempt.submitted_at.isnot(None))
              .order_by(QuizAttempt.submitted_at)):
        if a.quiz and (a.quiz_id not in best or (a.score or 0) >= (best[a.quiz_id].score or 0)):
            best[a.quiz_id] = a
    return {
        'work': [{'title': s.assignment.title, 'course': s.assignment.course.title, 'on': _day(s.submitted_at),
                  'score': s.score, 'max': s.assignment.max_points, 'feedback': s.feedback or ''} for s in work],
        'quizzes': [{'title': a.quiz.title, 'course': a.quiz.course.title if a.quiz.course else '',
                     'on': _day(a.submitted_at), 'score': round(a.score or 0), 'passed': bool(a.passed)}
                    for a in sorted(best.values(), key=lambda a: a.submitted_at, reverse=True)],
    }


def _approved_projects(student_id):
    if not portfolio.is_open():
        return []
    return (PortfolioProject.query.options(joinedload(PortfolioProject.course))
            .filter_by(user_id=student_id, status='approved').order_by(PortfolioProject.id.desc()).all())


def init_app(app, admin_required, upcoming_classes):

    def student_for_link():
        """The student this request may read about, or None."""
        token, link = request.headers.get('X-Parent-Token', ''), None
        if 20 <= len(token) <= 100 and mc.get_settings()['parent_access']:
            link = (ParentLink.query.options(joinedload(ParentLink.student))
                    .filter_by(token_hash=_hash(token), revoked_at=None).first())
        if not link or link.student.role != 'student' or link.student.is_active is False:
            return None
        now = datetime.utcnow()
        if not link.last_used_at or (now - link.last_used_at).total_seconds() > 300:
            link.last_used_at = now
            db.session.commit()
        return link.student

    def refused():
        if mc._rate_limited():
            return mc._bad('Too many tries. Please wait a minute.', 429)
        return mc._bad('This link does not work', 404)

    def private(resp):
        resp.headers['Cache-Control'] = 'no-store'
        resp.headers['Referrer-Policy'] = 'no-referrer'
        resp.headers['X-Robots-Tag'] = 'noindex, nofollow'
        return resp

    @app.route('/parent')
    def serve_parent():
        # The same empty page for everyone. Its script asks for the records.
        return private(send_from_directory('templates', 'parent.html'))

    @app.route('/api/parent/record')
    def api_parent_record():
        s = student_for_link()
        if not s:
            return refused()
        certs = Certificate.query.options(joinedload(Certificate.course)).filter_by(student_id=s.id)
        paid = (Enrollment.query.options(joinedload(Enrollment.course)).filter_by(student_id=s.id)
                .order_by(Enrollment.id.desc()))
        # Never the IC number, payment remarks or voucher codes.
        return private(jsonify({
            'name': s.name, 'email': s.email, 'phone': s.phone or '',
            'payments': [{'course': e.course.title, 'status': e.payment_status or 'pending', 'amount': e.payment_amount,
                          'off': e.payment_discount_amount, 'on': _day(e.paid_at)} for e in paid if e.course],
            'club': membership_rewards.parent_summary(s.id),
            'courses': [{k: c[k] for k in ('title', 'total', 'completed', 'missed', 'remaining', 'recorded', 'recent')}
                        for c in mc.lesson_summary(s.id)],
            'upcoming': [{'title': u['title'], 'course': u['course_title'] or '', 'start': u['start_datetime']}
                         for u in upcoming_classes(s)[:5]],
            **_grades(s.id),
            'certificates': [{'course': c.course.title, 'number': c.cert_number or '', 'on': c.display_date.isoformat()}
                             for c in certs if c.is_released and c.course],
            'projects': [{'id': p.id, 'title': p.title, 'description': p.description or '',
                          'course': p.course.title if p.course else ''} for p in _approved_projects(s.id)],
        }))

    @app.route('/api/parent/projects/<int:pid>/image')
    def api_parent_image(pid):
        s = student_for_link()
        if not s:
            return refused()
        p = next((p for p in _approved_projects(s.id) if p.id == pid), None)
        if not p:
            return mc._bad('Picture not found', 404)
        return private(portfolio.send_image(p))

    # ── Admin ──
    @app.route('/api/admin/membership/parents')
    @admin_required
    def api_admin_parents():
        links = (ParentLink.query.options(joinedload(ParentLink.student)).filter_by(revoked_at=None)
                 .order_by(ParentLink.id.desc()))
        students = User.query.filter(User.role == 'student', User.is_active.isnot(False)).order_by(User.name)
        return jsonify({
            'links': [{'id': k.id, 'student': k.student.name, 'label': k.label, 'created': _day(k.created_at),
                       'last_used': _day(k.last_used_at)} for k in links],
            'students': [{'id': u.id, 'name': u.name, 'email': u.email} for u in students]})

    @app.route('/api/admin/membership/parents', methods=['POST'])
    @admin_required
    def api_admin_parent_add():
        data = request.get_json(silent=True) or {}
        label, sid = ' '.join(str(data.get('label') or '').split()), data.get('student_id')
        s = User.query.filter_by(id=sid, role='student').first() if type(sid) is int else None
        if not s or s.is_active is False:
            return mc._bad('Choose a student')
        if not label or len(label) > 80:
            return mc._bad('Enter who the link is for')
        try:
            url = create_link(s, label)
        except ValueError as exc:
            return mc._bad(str(exc))
        return private(jsonify({'url': url})), 201

    @app.route('/api/admin/membership/parents/<int:lid>', methods=['DELETE'])
    @admin_required
    def api_admin_parent_cancel(lid):
        link = ParentLink.query.filter_by(id=lid, revoked_at=None).first()
        if not link:
            return mc._bad('This link was already cancelled', 404)
        link.revoked_at = datetime.utcnow()
        _audit('parent_link_cancelled', link.student_id)
        db.session.commit()
        return jsonify({'ok': True})
