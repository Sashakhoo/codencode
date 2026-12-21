"""Sign-up to member: one course list, clean contact details, card on approval."""
import pytest

import membership as mc
import standards
from app import app
from conftest import issue, login, make_user
from models import db, Course, Enrollment, Membership, MembershipSetting, ParentLink, Registration, User


@pytest.mark.parametrize('raw,want', [
    ('012-345 6789', '+60123456789'), ('+60 12-345 6789', '+60123456789'), ('60123456789', '+60123456789'),
    ('+60 012-3456789', '+60123456789'), ('12 345 6789', '+60123456789'), ('011-1234 5678', '+601112345678'),
    ('07-123 4567', '+6071234567'), ('+65 9123 4567', '+6591234567'), ('0065 9123 4567', '+6591234567'),
    ('0123', None), ('', None), (None, None), ('abc', None), ('9123 4567', None), ('+60 1', None)])
def test_phone(raw, want):
    assert standards.normalize_phone(raw) == want


@pytest.mark.parametrize('raw,want', [
    ('LIM BAN SOON', 'Lim Ban Soon'), ('  nur   sya ', 'Nur Sya'), ('Nur Sya Sya', 'Nur Sya Sya'),
    ('AHMAD BIN ALI', 'Ahmad bin Ali'), ('RAVI A/L KUMAR', 'Ravi a/l Kumar'), ("o'brien-tan", "O'Brien-Tan"),
    ('TJ', 'TJ'), ('林万顺', '林万顺'), ('McDonald Lee', 'McDonald Lee'), ('', ''), (None, '')])
def test_name(raw, want):
    assert standards.tidy_name(raw) == want
    assert standards.tidy_name(want) == want


def test_prices():
    for title, fee in (('Python Fundamentals', 1128), ('Machine Learning', 1388), ('AI Agents & Vibe Coding', 1128),
                       ('Python + Machine Learning Bundle', 2500), ('Cybersecurity', 1128), ('AI for Marketing', None)):
        assert standards.standard_fee(title)[0] == fee, title
    assert standards.standard_fee('Python Fundamentals', '5v1')[0] == 250


def test_portal_and_old_link(admin):
    c = app.test_client()
    page = c.get('/portal').get_data(as_text=True)
    assert '__COURSES__' not in page
    for course in standards.COURSES:
        assert course['name'] in page
    assert '宽中夜校：AI 职场' in page
    assert c.get('/', headers={'Host': 'form.codencode.my'}).get_data(as_text=True) == page
    assert c.get('/register?ref=A1').headers['Location'].endswith('/portal?form=register&ref=A1')
    assert admin.get('/api/admin/standard-fee?title=Machine+Learning').json['fee'] == 1388
    assert c.get('/api/admin/standard-fee').status_code != 200


@pytest.fixture
def auto(ctx):
    db.session.merge(MembershipSetting(key='auto_issue', value='1'))
    db.session.commit()


def sign_up(**kw):
    n = Registration.query.count()
    r = app.test_client().post('/register', json={
        'full_name': f'NEW PERSON {"ABCDEFGHIJKLMNOPQRSTUVWXYZ"[n % 26] * 4}', 'email': f'std{n}@test.local',
        'whatsapp': f'017-{n:07d}', 'course': 'Machine Learning', 'source': 'portal', **kw})
    return db.session.get(Registration, r.json['id']) if r.status_code == 200 else r


def approve(admin, reg, course, **kw):
    r = admin.post(f'/api/admin/registrations/{reg.id}/approve', json={'course_id': course.id, 'send_welcome': False, **kw})
    assert r.status_code == 200, r.json
    db.session.expire_all()
    return r.json


def test_sign_up_is_cleaned_and_bad_phone_refused(ctx):
    reg = sign_up(full_name='TAN AH KOW', whatsapp='012 345 6789')
    assert (reg.full_name, reg.whatsapp) == ('Tan Ah Kow', '+60123456789')
    bad = sign_up(whatsapp='0123')
    assert bad.status_code == 400 and bad.json['code'] == 'phone'


def test_approval_issues_a_classic_card_once(admin, course, auto):
    reg = sign_up()
    out = approve(admin, reg, course)
    assert out['card'] == {'member_id': 'CCA0001', 'issued': True, 'held': None}
    assert Membership.query.filter_by(user_id=out['student_id']).one().tier.code == 'classic'
    # A second course for the same person adds to the same account and card.
    from models import Course
    other = Course(title='Second course', total_sessions=4)
    db.session.add(other)
    db.session.commit()
    again = approve(admin, sign_up(email=reg.email), other)
    assert again['student_id'] == out['student_id']
    assert again['card'] == {'member_id': 'CCA0001', 'issued': False, 'held': None}


def test_cards_held_for_a_person(admin, course, auto):
    u = make_user('Same Name', course=course, phone='+60171112222')
    assert approve(admin, sign_up(full_name='SAME NAME'), course)['card']['held'] == 'duplicate'
    assert approve(admin, sign_up(whatsapp=u.phone), course)['card']['held'] == 'review'
    old = sign_up()
    old.whatsapp = '0123'                # saved before phones were checked
    db.session.commit()
    assert approve(admin, old, course)['card']['held'] == 'missing'
    admin.put('/api/admin/membership/settings', json={'require_paid': True})
    assert approve(admin, sign_up(), course, payment_status='pending')['card']['held'] == 'not_paid'
    assert Membership.query.count() == 0


def test_card_failure_or_switch_off_keeps_the_enrolment(admin, course, auto, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError('no')
    with monkeypatch.context() as m:
        m.setattr(mc, 'issue_memberships', boom)
        out = approve(admin, sign_up(), course)
    assert out['card']['held'] == 'error'
    assert Enrollment.query.filter_by(student_id=out['student_id']).count() == 1
    admin.put('/api/admin/membership/settings', json={'auto_issue': False})
    assert approve(admin, sign_up(), course)['card'] is None


def test_admin_student_phone_rules(admin):
    add = lambda **kw: admin.post('/api/admin/students', json={'name': 'ONE MORE', 'email': 'om@test.local', **kw})
    assert add().status_code == add(phone='123').status_code == 400
    r = add(phone='012-345 6789')
    assert r.status_code == 201 and r.json['student']['name'] == 'One More' and r.json['student']['phone'] == '+60123456789'
    u = make_user(phone='old 12')
    put = lambda **kw: admin.put(f'/api/admin/students/{u.id}', json=kw)
    assert put(name='X Y', phone='old 12').status_code == 200      # untouched old number
    assert put(phone='99').status_code == 400
    assert put(phone='+65 9123 4567').status_code == 200
    db.session.expire_all()
    assert db.session.get(User, u.id).phone == '+6591234567'


def test_tidy_previews_then_saves_only_what_was_picked(admin, course):
    a = make_user('LEE MEI MEI', phone='018-222 3333')
    b = make_user('GOH AH BENG', phone='')
    url = '/api/admin/students/tidy'
    d = admin.get(url).json
    mine = [c for c in d['changes'] if c['student_id'] in (a.id, b.id)]
    assert {(c['field'], c['to']) for c in mine} == {
        ('name', 'Lee Mei Mei'), ('phone', '+60182223333'), ('name', 'Goh Ah Beng')}
    assert any(x['student_id'] == b.id and x['problem'] == 'No phone number' for x in d['attention'])
    db.session.expire_all()
    assert db.session.get(User, a.id).name == 'LEE MEI MEI'        # preview saved nothing
    picks = [c for c in mine if c['student_id'] == a.id]
    b.name = 'Goh Changed'
    db.session.commit()
    stale = [c for c in mine if c['student_id'] == b.id]
    r = admin.post(url, json={'changes': picks + stale + [{'student_id': a.id, 'field': 'role', 'from': 'student', 'to': 'admin'}]}).json
    assert r['applied'] == 2 and r['skipped'] == 2
    db.session.expire_all()
    a = db.session.get(User, a.id)
    assert (a.name, a.phone, a.role) == ('Lee Mei Mei', '+60182223333', 'student')
    assert db.session.get(User, b.id).name == 'Goh Changed'
    student = login(make_user())
    assert student.get(url).status_code == 403 == student.post(url, json={}).status_code


def test_foon_yew_tick_box(ctx):
    assert all(c.get('zh') for c in standards.COURSES)
    assert sign_up(foon_yew='1').course == 'Foon Yew Evening School: Machine Learning'
    assert sign_up().course == 'Machine Learning'
    full = standards.COURSES[-1]['name']                     # already says Foon Yew
    assert full.startswith(standards.FOON_YEW) and sign_up(course=full, foon_yew='1').course == full
    assert standards.standard_fee('Foon Yew Evening School: Machine Learning')[0] == 1388


def test_foon_yew_students_get_no_card_by_default(admin, course, auto):
    def approve(reg, to=course):
        return admin.post(f'/api/admin/registrations/{reg.id}/approve',
                          json={'course_id': to.id, 'send_welcome': False}).json

    def row(uid):
        return next(c for c in admin.get('/api/admin/membership').json['candidates'] if c['student_id'] == uid)

    db.session.merge(MembershipSetting(key='enabled', value='1'))
    db.session.commit()
    r = approve(sign_up(foon_yew='1'))                       # ticked the box
    assert r['card'] == {'member_id': None, 'issued': False, 'held': 'foon_yew'}
    assert approve(sign_up())['card']['issued'] is True      # everyone else still gets one
    assert row(r['student_id'])['reasons'] == ['foon_yew']
    # Put in the class by an admin, without the tick box, and with no phone number.
    u = make_user(course=course, phone='')
    admin.post(f'/api/admin/courses/{course.id}/move-class', json={'student_ids': [u.id], 'new_name': 'Foon Yew Evening School'})
    assert row(u.id)['reasons'] == ['foon_yew', 'phone']
    issue = lambda uid, **kw: admin.post('/api/admin/membership/issue', json={'student_ids': [uid], 'tier': 'classic', **kw}).json
    assert issue(u.id, confirm_flagged=True)['issued'] == []
    # An admin can still choose to issue one, and another course makes them eligible.
    assert issue(r['student_id'])['issued'] == []
    assert len(issue(r['student_id'], confirm_flagged=True)['issued']) == 1
    other = Course(title='Other')
    db.session.add(other)
    db.session.flush()
    db.session.add(Enrollment(student_id=u.id, course_id=other.id, payment_status='paid'))
    db.session.commit()
    assert row(u.id)['verdict'] == 'missing'


def test_parent_signs_up_a_child(admin, course, monkeypatch):
    mum = {'parent': '1', 'parent_name': 'MDM TAN', 'parent_email': 'Mum@Test.local', 'parent_phone': '012-345 6789'}
    sent = []
    monkeypatch.setattr('app.send_email', lambda to, subject, body: sent.append((to, body)) or True)

    def approve(reg, **kw):
        sent.clear()
        return admin.post(f'/api/admin/registrations/{reg.id}/approve',
                          json={'course_id': course.id, 'send_welcome': False, **kw}).json['parent_link']

    reg = sign_up(**mum)
    assert (reg.parent_name, reg.parent_email, reg.parent_phone) == ('Mdm Tan', 'mum@test.local', '+60123456789')
    assert 'mum@test.local' not in [to for to, _ in sent]                 # nothing to the parent until approved
    for bad in ({'parent_name': ''}, {'parent_email': 'x'}, {'parent_phone': '12'}):
        assert sign_up(**{**mum, **bad}).status_code == 400, bad
    assert sign_up(parent_email='mum@test.local').parent_email is None    # box not ticked

    assert approve(reg, send_parent_link=True) == {'status': 'off'} and ParentLink.query.count() == 0
    db.session.merge(MembershipSetting(key='parent_access', value='1'))
    db.session.commit()
    assert approve(sign_up(**mum)) is None and ParentLink.query.count() == 0      # admin unticked it
    reg = sign_up(**{**mum, 'parent_name': 'Tan & Co'})
    assert approve(reg, send_parent_link=True) == {'status': 'sent'}
    (to, body), link = sent[-1], ParentLink.query.one()
    assert to == 'mum@test.local' and 'Tan &amp; Co' in body and link.student_id == reg.user_id
    token = body.split('/parent#')[1].split('"')[0]
    child = app.test_client().get('/api/parent/record', headers={'X-Parent-Token': token}).json
    assert child['name'] == db.session.get(User, reg.user_id).name

    monkeypatch.setattr('app.send_email', lambda *a: False)
    r = approve(sign_up(**mum), send_parent_link=True)
    assert r['status'] == 'not_emailed' and '/parent#' in r['url']
