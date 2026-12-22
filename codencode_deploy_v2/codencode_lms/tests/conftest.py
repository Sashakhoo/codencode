"""Shared set-up: a throwaway SQLite database, never the one in DATABASE_URL."""
import os
import sys
import tempfile
from datetime import date, datetime, timedelta

os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 'test.db')
for k in ('BREVO_API_KEY', 'FINANCE_URL', 'FINANCE_SYNC_SECRET'):
    os.environ[k] = ''
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from flask import g
from flask.testing import FlaskClient

import membership as mc
from app import app
from models import (db, User, Course, Enrollment, Attendance, Certificate, Membership, MembershipCard,
                    MembershipAuditLog, MembershipSetting, LessonReconciliation, Redemption, RewardRule,
                    RewardTransaction, Referral, ReferralCode, MemberOffer, PortfolioProject, ParentLink, Intake, IntakeSignup,
                    Submission, QuizAttempt, WorkshopAttendee, WorkshopRun)


class FreshClient(FlaskClient):
    """Flask-Login caches the user on the app context, which these tests keep
    open. Clear it so each request is judged by its own cookie only."""
    def open(self, *a, **kw):
        g.pop('_login_user', None)
        return super().open(*a, **kw)


app.test_client_class = FreshClient
PW = 'test-password'
_n = iter(range(1, 10000))


def make_user(name=None, role='student', course=None, **kw):
    i = next(_n)
    u = User(name=name or f'Student {i}', email=kw.pop('email', f'u{i}@test.local'), role=role,
             phone=kw.pop('phone', f'+60 12-{i:07d}'), **kw)
    u.set_password(PW)
    db.session.add(u)
    db.session.flush()
    if course:
        db.session.add(Enrollment(student_id=u.id, course_id=course.id, payment_status='paid',
                                  enrolled_at=datetime.utcnow() - timedelta(days=100 - i % 90)))
    db.session.commit()
    return u


def login(user):
    c = app.test_client()
    assert c.post('/api/auth/login', json={'email': user.email, 'password': PW}).status_code == 200
    return c


@pytest.fixture(autouse=True)
def ctx():
    mc._hits.clear()
    with app.app_context():
        for model in (WorkshopAttendee, WorkshopRun, IntakeSignup, Intake, ParentLink, PortfolioProject, Submission, QuizAttempt, Redemption, RewardTransaction, Referral, ReferralCode, MemberOffer, MembershipCard, Membership, MembershipAuditLog, LessonReconciliation,
                      Attendance, Certificate, Enrollment):
            model.query.delete()
        RewardRule.query.update({'points': 0, 'credit_sen': 0, 'expires_days': 0, 'is_active': False})
        db.session.merge(MembershipSetting(key='last_member_number', value='0'))
        for k in mc.BOOL_SETTINGS:
            db.session.merge(MembershipSetting(key=k, value='0'))
        db.session.merge(MembershipSetting(key='enabled', value='1'))
        db.session.commit()
        yield
        db.session.rollback()


@pytest.fixture
def course(ctx):
    c = Course(title=f'Course {next(_n)}', total_sessions=14, current_session=7, paid_hours=1)
    db.session.add(c)
    db.session.commit()
    return c


@pytest.fixture
def admin(ctx):
    return login(make_user('Admin', role='admin'))


def issue(admin, *users, **kw):
    r = admin.post('/api/admin/membership/issue', json={'student_ids': [u.id for u in users], **kw})
    assert r.status_code == 200, r.json
    return r.json


def token_of(user):
    db.session.expire_all()
    return Membership.query.filter_by(user_id=user.id).one().active_card.token


def mark(user, course, **sessions):
    for s, st in sessions.items():
        db.session.add(Attendance(student_id=user.id, course_id=course.id, session=int(s[1:]), status=st))
    db.session.commit()
