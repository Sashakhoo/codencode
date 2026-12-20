"""Member Club tests. Run from codencode_lms/:  python -m pytest tests -q

Uses a throwaway SQLite file and never reads DATABASE_URL from the environment."""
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
                    MembershipAuditLog, MembershipSetting, LessonReconciliation)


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
        for model in (MembershipCard, Membership, MembershipAuditLog, LessonReconciliation,
                      Attendance, Certificate, Enrollment):
            model.query.delete()
        db.session.merge(MembershipSetting(key='last_member_number', value='0'))
        for k in mc.BOOL_SETTINGS:
            db.session.merge(MembershipSetting(key=k, value='0'))
        db.session.merge(MembershipSetting(key='enabled', value='1'))
        db.session.commit()
        yield
        db.session.rollback()


@pytest.fixture
def course(ctx):
    c = Course(title=f'Course {next(_n)}', total_sessions=14, current_session=7)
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


# ── Issuing ──
def test_issue_is_idempotent_and_sequential(admin, course):
    a, b = make_user(course=course), make_user(course=course)
    first = issue(admin, a, b)
    assert sorted(i['member_id'] for i in first['issued']) == ['CCA0001', 'CCA0002']
    again = issue(admin, a, b)
    assert again['issued'] == [] and {s['verdict'] for s in again['skipped']} == {'member'}
    assert Membership.query.count() == 2 and MembershipCard.query.count() == 2


def test_issued_ids_match_the_preview(admin, course):
    users = [make_user(course=course) for _ in range(4)]
    proposed = {c['student_id']: c['proposed_id'] for c in admin.get('/api/admin/membership').json['candidates']}
    got = {i['student_id']: i['member_id'] for i in issue(admin, *reversed(users))['issued']}
    assert got == proposed


def test_numbers_are_not_reused_after_deletion(admin, course):
    a, b = make_user(course=course), make_user(course=course)
    issue(admin, a)
    uid = a.id
    assert admin.delete(f'/api/admin/students/{uid}').status_code == 200
    assert Membership.query.filter_by(user_id=uid).first() is None
    assert issue(admin, b)['issued'][0]['member_id'] == 'CCA0002'
    assert MembershipAuditLog.query.filter_by(action='member_deleted', member_id='CCA0001').count() == 1


def test_flagged_students_need_individual_confirmation(admin, course):
    d1, d2 = make_user('Same Name', course=course), make_user('same  name', course=course)
    s1, s2 = (make_user(course=course, phone=p) for p in ('+60 19-555 0000', '0195550000'))
    miss = make_user(course=course, phone='')
    v = {c['student_id']: c['verdict'] for c in admin.get('/api/admin/membership').json['candidates']}
    assert [v[u.id] for u in (d1, d2, s1, s2, miss)] == ['duplicate'] * 2 + ['review'] * 2 + ['missing']
    assert issue(admin, d1, d2, s1, s2, miss)['issued'] == []
    r = admin.post('/api/admin/membership/issue', json={'student_ids': [d1.id, s1.id], 'confirm_flagged': True})
    assert r.status_code == 400
    assert len(issue(admin, s1, confirm_flagged=True)['issued']) == 1
    assert issue(admin, miss, confirm_flagged=True)['issued'] == []


def test_paid_rule_and_unenrolled(admin, course):
    u, outsider = make_user(course=course), make_user()
    Enrollment.query.filter_by(student_id=u.id).update({'payment_status': 'pending'})
    db.session.commit()
    assert admin.put('/api/admin/membership/settings', json={'require_paid': True}).status_code == 200
    assert {s['verdict'] for s in issue(admin, u, outsider)['skipped']} == {'not_paid', 'not_enrolled'}


def test_tiers_and_founding_member(admin, course):
    tiers = {t['code']: t['id'] for t in admin.get('/api/admin/membership').json['tiers']}
    assert list(tiers) == ['classic', 'premium', 'elite']
    a, b = make_user(course=course), make_user(course=course)
    issue(admin, a)
    issue(admin, b, tier_id=tiers['premium'], founding=True)
    me = lambda u: login(u).get('/api/membership/me').json['member']
    assert (me(a)['tier_code'], me(a)['founding']) == ('classic', False)
    assert (me(b)['tier_code'], me(b)['founding']) == ('premium', True)
    mid, token = Membership.query.filter_by(user_id=b.id).one().id, token_of(b)
    url = f'/api/admin/membership/{mid}'
    for body in ({'tier_id': tiers['elite']}, {'status': 'suspended'}, {'status': 'active'}):
        assert admin.put(url, json=body).status_code == 200
    assert (me(b)['tier_code'], me(b)['founding']) == ('elite', True) and token_of(b) == token
    assert admin.put(url, json={'tier_id': 999}).status_code == 400
    assert admin.put(url, json={'founding': 'yes'}).status_code == 400
    for code in tiers:
        admin.put(url, json={'tier_id': tiers[code]})
        assert login(b).get('/api/membership/me/card.pdf').status_code == 200


# ── Access ──
def test_admin_routes_refuse_others(admin, course):
    student = make_user(course=course)
    mid = (issue(admin, student), Membership.query.one().id)[1]
    calls = [('get', '/api/admin/membership'), ('post', '/api/admin/membership/issue'),
             ('put', f'/api/admin/membership/{mid}'), ('post', f'/api/admin/membership/{mid}/qr'),
             ('put', '/api/admin/membership/settings'),
             ('get', f'/api/admin/membership/students/{student.id}/lessons'),
             ('post', f'/api/admin/membership/students/{student.id}/lessons'),
             ('get', '/api/admin/membership/export')]
    s, t, anon = login(student), login(make_user(role='teacher')), app.test_client()
    for method, url in calls:
        for client, codes in ((s, {403}), (t, {403}), (anon, {302, 401})):
            assert getattr(client, method)(url, **({} if method == 'get' else {'json': {}})).status_code in codes, url


def test_student_only_sees_own_membership(admin, course):
    a, b = make_user('Aaa One', course=course), make_user('Bbb Two', course=course)
    issue(admin, a, b)
    for u in (a, b):
        r = login(u).get(f'/api/membership/me?user_id={a.id}')
        assert r.json['name'] == u.name and 'no-store' in r.headers['Cache-Control']
    assert app.test_client().get('/api/membership/me').status_code in (302, 401)
    assert login(make_user()).get('/api/membership/me').json['member'] is None


def test_disabled_hides_everything(admin, course):
    u = make_user(course=course)
    issue(admin, u)
    admin.put('/api/admin/membership/settings', json={'enabled': False})
    assert login(u).get('/api/membership/me').json == {'enabled': False}
    assert login(u).get('/api/membership/me/card.pdf').status_code == 404
    assert app.test_client().get('/api/public/member-club').json == {'enabled': False}


# ── QR ──
def test_verify_page_shows_no_private_data(admin, course):
    u = make_user('Very Private Name', course=course)
    issue(admin, u)
    r = app.test_client().get(f'/membership/verify/{token_of(u)}')
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and 'data-state="valid"' in html
    for secret in (u.name, u.email, u.phone, course.title, 'CCA0001'):
        assert secret not in html
    assert r.headers['Referrer-Policy'] == 'no-referrer' and r.headers['Cache-Control'] == 'no-store'


def test_member_id_is_not_a_token(admin, course):
    issue(admin, make_user(course=course))
    for guess in ('CCA0001', '1', 'x' * 43, 'y' * 500):
        assert app.test_client().get(f'/membership/verify/{guess}').status_code == 404


def test_replaced_and_suspended_codes_are_refused(admin, course):
    u = make_user(course=course)
    issue(admin, u)
    mid, old = Membership.query.one().id, token_of(u)
    assert admin.post(f'/api/admin/membership/{mid}/qr', json={}).json['card_version'] == 2
    new = token_of(u)
    page = lambda t: app.test_client().get(f'/membership/verify/{t}').get_data(as_text=True)
    assert old != new and 'data-state="replaced"' in page(old) and 'data-state="valid"' in page(new)
    admin.put(f'/api/admin/membership/{mid}', json={'status': 'suspended', 'reason': 'Test'})
    assert 'data-state="inactive"' in page(new) and 'data-state="replaced"' in page(old)
    me = login(u).get('/api/membership/me').json
    assert me['member']['status'] == 'suspended' and 'qr' not in me['member'] and 'courses' not in me
    assert login(u).get('/api/membership/me/card.pdf').status_code == 404


def test_verify_is_rate_limited():
    c = app.test_client()
    codes = [c.get('/membership/verify/nope').status_code for _ in range(61)]
    assert codes[:60] == [404] * 60 and codes[60] == 429


def test_qr_never_points_at_the_form_host(admin, course):
    with app.test_request_context(base_url='https://form.codencode.my'):
        assert mc._public_base() == 'https://learn.codencode.my'
    with app.test_request_context(base_url='https://attacker.example'):
        assert mc._public_base() == 'https://learn.codencode.my'


@pytest.mark.parametrize('name', ['Alex Tan', '陈小明', 'A Very Long Name ' * 5])
def test_pdf_card(admin, course, name):
    from pypdf import PdfReader
    u = make_user(name, course=course)
    issue(admin, u)
    r = login(u).get('/api/membership/me/card.pdf')
    assert r.status_code == 200 and r.mimetype == 'application/pdf'
    import io
    assert 'CCA0001' in PdfReader(io.BytesIO(r.data)).pages[0].extract_text().replace(' ', '')


# ── Lessons ──
def lessons(user):
    return mc.lesson_summary(user.id)[0]


def test_lessons_ignore_schedule_position(course):
    """The course says session 7 is current; nobody attended anything."""
    s = lessons(make_user(course=course))
    assert (s['completed'], s['remaining'], s['recorded']) == (0, 14, False)


def test_lessons_count_attendance_only(admin, course):
    u = make_user(course=course)
    mark(u, course, s1='present', s2='late', s3='absent', s99='present')    # s4 was cancelled: never marked
    s = lessons(u)
    assert (s['completed'], s['missed'], s['remaining']) == (2, 1, 12)
    admin.put('/api/admin/membership/settings', json={'missed_uses_lesson': True})
    assert lessons(u)['remaining'] == 11


def test_marking_twice_does_not_deduct_twice(admin, course):
    u = make_user(course=course)
    for _ in range(3):
        assert admin.post(f'/api/admin/courses/{course.id}/attendance',
                          json={'student_id': u.id, 'session': 1, 'status': 'present'}).status_code == 200
    assert lessons(u)['completed'] == 1


def test_reconciliation_is_not_double_counted(admin, course):
    u = make_user(course=course)
    url = f'/api/admin/membership/students/{u.id}/lessons'
    body = {'course_id': course.id, 'through_session': 8, 'completed_count': 7, 'reason': 'Paper register'}
    assert admin.post(url, json=body).status_code == 200
    mark(u, course, s3='present', s9='present')      # s3 is already covered by the confirmation
    s = lessons(u)
    assert (s['completed'], s['missed'], s['remaining']) == (8, 1, 6)
    for bad in ({'completed_count': 9}, {'through_session': 15}, {'completed_count': -1}, {'reason': ' '},
                {'course_id': 999999}, {'completed_count': '7'}):
        assert admin.post(url, json={**body, **bad}).status_code == 400
    assert LessonReconciliation.query.count() == 1


# ── Admin extras, existing features ──
def test_changes_are_audited(admin, course):
    u = make_user(course=course)
    issue(admin, u)
    mid = Membership.query.one().id
    admin.put(f'/api/admin/membership/{mid}', json={'status': 'suspended', 'reason': 'Left'})
    admin.put(f'/api/admin/membership/{mid}', json={'status': 'suspended'})     # no change, no entry
    admin.put(f'/api/admin/membership/{mid}', json={'status': 'active'})
    actions = [a['action'] for a in admin.get('/api/admin/membership').json['audit']]
    assert actions == ['reactivated', 'suspended', 'issued']


def test_export_neutralises_formulas(admin, course):
    issue(admin, make_user('=HYPERLINK("x")', course=course))
    assert "'=HYPERLINK" in admin.get('/api/admin/membership/export').get_data(as_text=True)


def test_setup_is_repeatable():
    before = MembershipSetting.query.count()
    mc.ensure_defaults()
    mc.ensure_defaults()
    assert MembershipSetting.query.count() == before


def test_existing_pages_still_work(admin, course):
    u = make_user(course=course)
    anon, s = app.test_client(), login(u)
    for url in ('/', '/login', '/lms', '/portal', '/register', '/membership', '/membership/card',
                '/membership/rewards', '/membership/referrals', '/membership/portfolio',
                '/membership/events', '/membership/privileges'):
        assert anon.get(url).status_code == 200, url
    assert anon.get('/membership/other').status_code == 404
    for url in ('/api/auth/me', '/api/courses', f'/api/courses/{course.id}/dashboard',
                f'/api/courses/{course.id}/materials', f'/api/courses/{course.id}/timetable',
                '/api/sessions/timetable', '/api/certificates/me', '/api/notifications',
                f'/api/courses/{course.id}/discussions', f'/api/courses/{course.id}/quizzes'):
        assert s.get(url).status_code == 200, url
    for url in ('/admin', '/api/admin/students', '/api/admin/registrations', '/api/admin/certificates',
                f'/api/admin/courses/{course.id}/attendance'):
        assert admin.get(url).status_code == 200, url
    r = anon.post('/register', json={'full_name': 'New Person', 'email': 'new@test.local', 'whatsapp': '0123',
                                     'course': 'Python Fundamentals', 'location': 'Online', 'source': 'portal'})
    assert r.status_code in (200, 201), r.json
    assert anon.post('/api/public/course-feedback', json={'full_name': 'A', 'course': 'Python Fundamentals',
                                                          'rating': 5}).status_code in (200, 201)
    db.session.add(Certificate(student_id=u.id, course_id=course.id, cert_number='CC-TEST-1',
                               certificate_date=date.today() - timedelta(days=1)))
    db.session.commit()
    assert anon.get('/verify/CC-TEST-1').status_code == 200 and anon.get('/verify/NOPE').status_code == 404
