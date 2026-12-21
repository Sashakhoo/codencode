"""Points per paid course hour, lifetime points and automatic tiers."""
from datetime import date, datetime, timedelta

import pytest

import membership_rewards as mr
from conftest import issue, login, make_user
from models import db, Certificate, Course, Enrollment, Membership, MembershipAuditLog, MembershipSetting
from test_membership_rewards import A, claim, give, member, mine, offer, opened, rule  # noqa: F401 (fixtures)

LATER = timedelta(minutes=1)


def new_course(hours):
    c = Course(title=f'{hours} hours', paid_hours=hours)
    db.session.add(c)
    db.session.commit()
    return c


def enrol(u, c, **kw):
    e = Enrollment(student_id=u.id, course_id=c.id,
                   **{'enrolled_at': datetime.utcnow() + LATER, 'payment_status': 'paid', **kw})
    db.session.add(e)
    db.session.commit()
    return e


def finish(u, c):
    db.session.add(Certificate(student_id=u.id, course_id=c.id, cert_number=f'T-{u.id}-{c.id}',
                               issued_at=datetime.utcnow() + LATER, certificate_date=date.today() - timedelta(days=1)))
    db.session.commit()


def waiting(admin):
    return admin.get(A + 'rewards').json['points']


def decide(admin, approve=True):
    return admin.post(A + 'points/decide', json={'ids': [p['id'] for p in waiting(admin)], 'approve': approve}).json


def tier(u):
    db.session.expire_all()
    return Membership.query.filter_by(user_id=u.id).one().tier.code


@pytest.fixture
def rates(opened):
    rule(opened, 'enrolment', points=30)
    rule(opened, 'completion', points=70)
    return opened


def study(admin, u, hours=14):
    c = new_course(hours)
    enrol(u, c)
    finish(u, c)
    decide(admin)
    return c


@pytest.mark.parametrize('hours, enrolment, completion', [
    (4, 120, 280), (8, 240, 560), (14, 420, 980), (16, 480, 1120), (21, 630, 1470), (1.5, 45, 105), (1.25, 38, 88)])
def test_points_follow_course_hours(hours, enrolment, completion):
    assert (mr.hour_points(30, hours), mr.hour_points(70, hours)) == (enrolment, completion)


def test_programme_example(rates, member):
    """The worked example in the programme document."""
    seen = lambda: (mine(member)['points']['balance'], mine(member)['tier']['lifetime'], tier(member))
    study(rates, member)
    assert seen() == (1400, 1400, 'classic')
    assert mine(member)['tier']['next'] == {'name': 'Premium', 'at': 2800}
    study(rates, member)
    assert seen() == (2800, 2800, 'premium')
    assert claim(member, offer(rates, points_cost=2500)).status_code == 201
    assert seen() == (300, 2800, 'premium')
    study(rates, member)
    study(rates, member)
    assert seen() == (3100, 5600, 'elite') and mine(member)['tier']['next'] is None
    log = [a.detail for a in MembershipAuditLog.query.filter_by(action='tier_changed').order_by(MembershipAuditLog.id)]
    assert log == ['Classic to Premium, 2800 lifetime points', 'Premium to Elite, 5600 lifetime points']


def test_enrolment_counts_towards_a_tier_but_bonuses_do_not(rates, member):
    enrol(member, new_course(14))
    assert decide(rates)['done'] == 1
    assert (mine(member)['points']['balance'], mine(member)['tier']['lifetime']) == (420, 420)
    give(rates, member, 9000, kind='achievement', detail='Showcase')
    assert mine(member)['points']['balance'] == 9420
    assert mine(member)['tier']['lifetime'] == 420 and tier(member) == 'classic'


@pytest.mark.parametrize('kw', [{'payment_method': 'HRD Corp'}, {'payment_method': 'Company', 'payment_amount': 1500}])
def test_company_and_hrd_places_earn(rates, member, kw):
    c = new_course(14)
    enrol(member, c, **kw)
    finish(member, c)
    assert decide(rates)['done'] == 2 and mine(member)['tier']['lifetime'] == 1400


@pytest.fixture
def normal_levels():
    yield
    MembershipSetting.query.filter(MembershipSetting.key.like('tier_points:%')).delete()
    db.session.commit()


def levels(admin, premium, elite):
    return admin.put(A + 'tiers', json={'premium': premium, 'elite': elite}).status_code


def test_tier_levels_can_be_changed(rates, member, normal_levels):
    study(rates, member)
    for bad in ((0, 5600), (2800, 2800), (5600, 2800), ('1400', 5600), (True, 5600), (None, None)):
        assert levels(rates, *bad) == 400, bad
    assert tier(member) == 'classic'
    assert levels(rates, 1400, 3000) == 200 and tier(member) == 'premium'      # already has enough points
    assert mine(member)['tier']['next'] == {'name': 'Elite', 'at': 3000}
    assert levels(rates, 9000, 9999) == 200 and tier(member) == 'premium'      # never down
    assert {t['code']: t['points'] for t in rates.get('/api/admin/membership').json['tiers']} == {
        'classic': 0, 'premium': 9000, 'elite': 9999}
    assert MembershipAuditLog.query.filter_by(action='tier_points_changed').count() == 4


def test_points_per_hour_can_be_changed(opened, member):
    assert mine(member)['tier']['per_hour'] == 0
    rule(opened, 'enrolment', points=10)
    rule(opened, 'completion', points=40)
    study(opened, member, 10)
    assert mine(member)['tier']['per_hour'] == 50 and mine(member)['tier']['lifetime'] == 500


def test_manual_tier_change_needs_a_reason(rates, member):
    d = rates.get('/api/admin/membership').json
    elite = next(t['id'] for t in d['tiers'] if t['code'] == 'elite')
    url = f"/api/admin/membership/{d['members'][0]['id']}"
    for reason in ({}, {'reason': '  '}):
        assert rates.put(url, json={'tier_id': elite, **reason}).status_code == 400
    assert tier(member) == 'classic'
    assert rates.put(url, json={'tier_id': elite, 'reason': 'Helped at our event'}).status_code == 200
    log = MembershipAuditLog.query.filter_by(action='tier_changed').one()
    assert log.detail == 'Classic to Elite: Helped at our event' and log.actor_name and log.created_at


def test_past_courses_wait_for_the_owner(opened, member):
    old = datetime.utcnow() - timedelta(days=90)
    c, blank = new_course(14), new_course(None)
    enrol(member, c, enrolled_at=old)
    enrol(member, blank, enrolled_at=old)
    db.session.add(Certificate(student_id=member.id, course_id=c.id, cert_number='P-1', issued_at=old,
                               certificate_date=old.date()))
    db.session.commit()
    past = lambda: opened.get(A + 'rewards').json['past']
    send = lambda keys: opened.post(A + 'points/past', json={'keys': keys})
    assert past() == []                                   # no rates yet
    rule(opened, 'enrolment', points=30)
    rule(opened, 'completion', points=70)
    mine_only = [p for p in past() if int(p['key'].split(':')[2]) in (c.id, blank.id)]
    assert sorted(p['amount'] for p in mine_only) == [0, 420, 980]
    assert waiting(opened) == [] and mine(member)['tier']['lifetime'] == 0
    assert send([]).status_code == 400 and send('x').status_code == 400
    keys = [p['key'] for p in mine_only]
    assert send(keys + ['enrolment:999:999']).json == {'done': 2}          # no hours: not sent
    assert send(keys).json == {'done': 0} and len(waiting(opened)) == 2
    assert [p['amount'] for p in past() if p['key'] in keys] == [0]
    assert decide(opened)['done'] == 2 and mine(member)['tier']['lifetime'] == 1400
    assert login(member).post(A + 'points/past', json={'keys': keys}).status_code in (302, 401, 403)
    assert login(member).put(A + 'tiers', json={'premium': 1, 'elite': 2}).status_code in (302, 401, 403)


def test_rejected_completion_gives_nothing(rates, member):
    c = new_course(28)
    enrol(member, c)
    finish(member, c)
    decide(rates, approve=False)
    assert mine(member)['tier']['lifetime'] == 0 and tier(member) == 'classic' and waiting(rates) == []


@pytest.mark.parametrize('kw', [{'payment_status': 'pending'}, {'payment_status': 'cancelled'}, {'payment_amount': 0}])
def test_unpaid_and_free_courses_earn_nothing(rates, member, kw):
    c = new_course(14)
    enrol(member, c, **kw)
    finish(member, c)
    assert waiting(rates) == []


def test_refund_before_approval_blocks_completion(rates, member):
    c = new_course(28)
    e = enrol(member, c)
    finish(member, c)
    assert len(waiting(rates)) == 2
    e.payment_status = 'cancelled'
    db.session.commit()
    assert decide(rates) == {'done': 0, 'skipped': 2} and tier(member) == 'classic'


def test_hours_can_be_added_and_corrected(rates, member):
    c = new_course(None)
    enrol(member, c)
    finish(member, c)
    hours = lambda h: rates.put(A + f'courses/{c.id}/hours', json={'hours': h}).status_code
    assert waiting(rates) == []
    assert hours(140) == 200 and sorted(p['amount'] for p in waiting(rates)) == [4200, 9800]
    assert hours(14) == 200 and sorted(p['amount'] for p in waiting(rates)) == [420, 980]
    for bad in (0, -1, 1001, '14', True, 1.234):
        assert hours(bad) == 400, bad
    assert decide(rates)['done'] == 2
    assert hours(28) == 200 and mine(member)['tier']['lifetime'] == 1400      # approved points stay as they were
    assert next(x for x in rates.get(A + 'rewards').json['courses'] if x['id'] == c.id)['hours'] == 28


def test_tier_given_by_hand_is_never_lowered(rates, course):
    u = make_user(course=course)
    elite = next(t for t in rates.get('/api/admin/membership').json['tiers'] if t['code'] == 'elite')
    issue(rates, u, tier_id=elite['id'])
    study(rates, u, 28)
    assert tier(u) == 'elite' and mine(u)['tier']['lifetime'] == 2800


def test_lifetime_points_can_be_corrected(rates, member):
    assert give(rates, member, 2800, currency='tier').status_code == 200 and tier(member) == 'premium'
    assert mine(member)['points']['balance'] == 0
    assert give(rates, member, -2801, currency='tier').status_code == 409
    assert give(rates, member, 5, currency='tier', kind='event').status_code == 400
    assert give(rates, member, -2800, currency='tier').status_code == 200
    assert tier(member) == 'premium' and mine(member)['tier']['lifetime'] == 0      # an admin lowers it


def test_students_cannot_set_hours(member):
    assert login(member).put(A + 'courses/1/hours', json={'hours': 5}).status_code in (302, 401, 403)
