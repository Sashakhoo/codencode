"""Parent links, priority registration and analytics."""
from datetime import date, datetime, timedelta

import standards
from app import app
from conftest import issue, login, make_user, mark
from models import (db, Assignment, Certificate, Course, Intake, IntakeSignup, Membership, MembershipSetting, ParentLink,
                    PortfolioProject, Quiz, QuizAttempt, Registration, Submission)
from test_portfolio import add, uploads  # noqa: F401 (fixture)

COURSE = standards.COURSES[0]['name']


def turn_on(*keys):
    for k in keys:
        db.session.merge(MembershipSetting(key=k, value='1'))
    db.session.commit()


# ── Parent links ──────────────────────────────
def make_link(admin, user, label='Mum'):
    r = admin.post('/api/admin/membership/parents', json={'student_id': user.id, 'label': label})
    assert r.status_code == 201, r.json
    return r.json['url'].partition('#')[2]


def as_parent(token, path='record'):
    return app.test_client().get(f'/api/parent/{path}', headers={'X-Parent-Token': token})


def test_parent_sees_one_childs_records_only(admin, course):
    turn_on('parent_access', 'portfolio_open')
    kid, other = make_user('Aina', course=course), make_user('Other Child', course=course)
    issue(admin, kid, other)
    mark(kid, course, s1='present', s2='absent')
    work = Assignment(course_id=course.id, session=1, title='Homework', due_date=datetime.utcnow(), max_points=20)
    quiz = Quiz(course_id=course.id, session=1, title='Quiz one')
    db.session.add_all([work, quiz])
    db.session.flush()
    db.session.add_all([
        Submission(assignment_id=work.id, student_id=kid.id, filename='a.py', score=18, feedback='Good work'),
        Submission(assignment_id=work.id, student_id=other.id, filename='b.py', score=3, feedback='Private'),
        QuizAttempt(quiz_id=quiz.id, student_id=kid.id, score=40, submitted_at=datetime(2026, 1, 1)),
        QuizAttempt(quiz_id=quiz.id, student_id=kid.id, score=90, passed=True, submitted_at=datetime(2026, 1, 2)),
        QuizAttempt(quiz_id=quiz.id, student_id=kid.id, score=99),      # still in progress
        Certificate(student_id=kid.id, course_id=course.id, cert_number='CC-OUT'),
        Certificate(student_id=kid.id, course_id=make_course().id, cert_number='CC-HELD',
                    certificate_date=date.today() + timedelta(days=30))])
    db.session.commit()
    c = login(kid)
    for title in ('Approved one', 'Pending one'):
        assert add(c, course, title=title).status_code == 201
    good = PortfolioProject.query.filter_by(title='Approved one').one()
    good.status = 'approved'
    db.session.commit()
    held = PortfolioProject.query.filter_by(title='Pending one').one()

    token = make_link(admin, kid)
    r = as_parent(token)
    d = r.json
    assert r.headers['Cache-Control'] == 'no-store'
    assert (d['name'], d['courses'][0]['completed'], d['courses'][0]['missed']) == ('Aina', 1, 1)
    assert [(w['score'], w['max'], w['feedback']) for w in d['work']] == [(18, 20, 'Good work')]
    assert [(q['score'], q['passed']) for q in d['quizzes']] == [(90, True)]
    assert [x['number'] for x in d['certificates']] == ['CC-OUT']
    assert [p['title'] for p in d['projects']] == ['Approved one']
    for secret in (kid.email, kid.phone, 'Other Child', 'Private', 'CC-HELD', 'Pending one', 'zoom'):
        assert secret not in r.text
    assert as_parent(token, f'projects/{good.id}/image').status_code == 200
    assert as_parent(token, f'projects/{held.id}/image').status_code == 404
    assert as_parent(make_link(admin, other), f'projects/{good.id}/image').status_code == 404


def make_course():
    c = Course(title='Second course', total_sessions=4)
    db.session.add(c)
    db.session.flush()
    return c


def test_parent_link_is_secret_and_can_be_stopped(admin, course):
    kid = make_user(course=course)
    token = make_link(admin, kid)
    assert as_parent(token).status_code == 404              # off until switched on
    turn_on('parent_access')
    assert as_parent(token).status_code == 200
    link = ParentLink.query.one()
    assert token not in link.token_hash and link.last_used_at
    assert token not in admin.get('/api/admin/membership/parents').text

    # The link opens the parent page only, and only admins can make one.
    anon = app.test_client()
    assert anon.get('/api/membership/me', headers={'X-Parent-Token': token}).status_code == 302      # to the login page
    assert token not in anon.get('/parent').text
    for c in (login(kid), login(make_user(role='teacher'))):
        assert c.post('/api/admin/membership/parents', json={'student_id': kid.id, 'label': 'x'}).status_code == 403
        assert c.get('/api/admin/membership/parents').status_code == 403

    kid.is_active = False
    db.session.commit()
    assert as_parent(token).status_code == 404
    kid.is_active = True
    db.session.commit()
    assert admin.delete(f'/api/admin/membership/parents/{link.id}').status_code == 200
    assert as_parent(token).status_code == 404


def test_parent_link_input_and_guessing_limits(admin, course):
    turn_on('parent_access')
    kid, teacher = make_user(course=course), make_user(role='teacher')
    for body in ({}, {'student_id': kid.id}, {'student_id': kid.id, 'label': 'x' * 81},
                 {'student_id': teacher.id, 'label': 'x'}, {'student_id': str(kid.id), 'label': 'x'}):
        assert admin.post('/api/admin/membership/parents', json=body).status_code == 400, body
    for _ in range(5):
        token = make_link(admin, kid)
    assert admin.post('/api/admin/membership/parents', json={'student_id': kid.id, 'label': 'x'}).status_code == 400
    codes = [as_parent('g' * 43).status_code for _ in range(70)]
    assert codes[0] == 404 and codes[-1] == 429
    assert as_parent(token).status_code == 200              # a real link still works


# ── Priority registration ─────────────────────
def intake(admin, member=-1, public=5, start=20, status=201, **kw):
    today = datetime.utcnow().date()
    body = {'course': COURSE, 'details': 'Sat 10am', 'seats': None, 'tiers': ['classic', 'premium', 'elite'],
            'is_published': True, **{k: (today + timedelta(days=n)).isoformat() for k, n in
                                     (('member_from', member), ('public_from', public), ('starts_on', start))}, **kw}
    r = admin.post('/api/admin/membership/intakes', json=body)
    assert r.status_code == status, r.json
    return r.json.get('id')


def book(client, iid):
    return client.post(f'/api/membership/intakes/{iid}/register')


def public_signup(value, email='new@test.local'):
    return app.test_client().post('/register', json={'full_name': 'Someone New', 'whatsapp': '012-3456789',
                                                     'email': email, 'course': value, 'source': 'portal'})


def test_members_register_before_the_public(admin, course):
    turn_on('priority_open')
    s = make_user(course=course)
    issue(admin, s)
    c, iid = login(s), intake(admin)
    assert app.test_client().get('/api/public/intakes').json == []
    assert public_signup(f'intake:{iid}').json['code'] == 'intake'
    assert c.get('/api/membership/intakes').json['intakes'][0]['state'] == 'open'
    assert book(c, iid).status_code == 201
    reg = Registration.query.filter_by(email=s.email).one()
    assert (reg.source, reg.course, reg.full_name) == ('member', COURSE, s.name) and 'Sat 10am' in reg.timing
    assert book(c, iid).json['state'] == 'registered'
    assert Registration.query.filter_by(email=s.email).count() == 1

    later = intake(admin, public=0)
    assert [i['id'] for i in app.test_client().get('/api/public/intakes').json] == [later]
    assert public_signup(f'intake:{later}').status_code == 200
    assert Registration.query.filter_by(email='new@test.local').one().course == COURSE
    row = next(i for i in admin.get('/api/admin/membership/intakes').json['intakes'] if i['id'] == later)
    assert (row['members'], row['public']) == (0, 1)


def test_tiers_dates_and_places(admin, course):
    turn_on('priority_open')
    a, b = make_user(course=course), make_user(course=course)
    issue(admin, a, b)
    ca, cb = login(a), login(b)
    assert book(ca, intake(admin, tiers=['elite'])).json['state'] == 'tier'
    assert book(ca, intake(admin, public=0, tiers=['elite'])).status_code == 201     # open to everyone by now
    assert book(ca, intake(admin, member=2)).json['state'] == 'not_started'
    assert book(ca, intake(admin, is_published=False)).status_code == 404
    one = intake(admin, public=0, seats=1)
    assert book(ca, one).status_code == 201
    assert book(cb, one).json['state'] == 'full'
    assert public_signup(f'intake:{one}').status_code == 409
    signup = IntakeSignup.query.filter_by(intake_id=one).one()
    db.session.get(Registration, signup.registration_id).status = 'cancelled'
    db.session.commit()
    assert book(cb, one).status_code == 201                 # cancelling freed the place


def test_priority_needs_an_active_member_and_valid_input(admin, course):
    s = make_user(course=course)
    iid = intake(admin)
    c = login(s)
    turn_on('priority_open')
    assert c.get('/api/membership/intakes').json == {'open': False}
    assert book(c, iid).status_code == 404
    issue(admin, s)
    assert book(c, iid).status_code == 201
    for bad in ({'course': 'Nope'}, {'seats': 0}, {'seats': '5'}, {'tiers': []}, {'tiers': ['gold']}, {'tiers': 'classic'},
                {'starts_on': 'soon'}, {'public_from': '2020-01-01'}, {'is_published': 'yes'}, {'details': 'x' * 121}):
        intake(admin, status=400, **bad)
    for value in ('intake:', 'intake:abc', 'intake:999999', 'intake:²'):
        assert public_signup(value).status_code == 409, value
    assert login(make_user(role='teacher')).get('/api/admin/membership/intakes').status_code == 403
    assert public_signup(COURSE).status_code == 200         # an ordinary sign-up is unchanged


# ── Analytics ─────────────────────────────────
def test_analytics_counts(admin, course):
    busy, silent, new = (make_user(course=course) for _ in range(3))
    issue(admin, busy, silent, new)
    old = date.today() - timedelta(days=90)
    for u in (busy, silent):
        Membership.query.filter_by(user_id=u.id).one().joined_on = old
    db.session.commit()
    mark(busy, course, s1='present', s2='late', s3='absent')
    d = admin.get('/api/admin/membership/analytics').json
    assert d['members']['active'] == 3 and sum(t['n'] for t in d['tiers']) == 3
    assert d['attendance'] == {'days': 90, 'attended': 2, 'marked': 3}
    assert [q['name'] for q in d['quiet']] == [silent.name] and d['quiet_total'] == 1
    assert len(d['joined']) == 12 and sum(j['n'] for j in d['joined']) == 3
    assert login(busy).get('/api/admin/membership/analytics').status_code == 403
