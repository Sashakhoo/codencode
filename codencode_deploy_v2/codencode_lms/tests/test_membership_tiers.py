"""Points per paid course hour, lifetime points and automatic tiers."""
from datetime import date, datetime, timedelta

import pytest

import membership_rewards as mr
from conftest import issue, make_user
from models import db, Certificate, Course, Enrollment, Membership, MembershipAuditLog
from test_membership_rewards import A, claim, give, member, mine, offer, opened, rule  # noqa: F401 (fixtures)

LATER = timedelta(minutes=1)


def new_course(hours):
    c = Course(title=f'{hours} hours', paid_hours=hours)
    db.session.add(c)
    db.session.commit()
    return c


def enrol(u, c, **kw):
    e = Enrollment(student_id=u.id, course_id=c.id, enrolled_at=datetime.utcnow() + LATER,
                   **{'payment_status': 'paid', **kw})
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


def test_enrolment_and_bonuses_do_not_count_towards_a_tier(rates, member):
    enrol(member, new_course(100))
    assert decide(rates)['done'] == 1
    give(rates, member, 9000, kind='achievement', detail='Showcase')
    assert mine(member)['points']['balance'] == 12000
    assert mine(member)['tier']['lifetime'] == 0 and tier(member) == 'classic'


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
    from conftest import login
    assert login(member).put(A + 'courses/1/hours', json={'hours': 5}).status_code in (302, 401, 403)
