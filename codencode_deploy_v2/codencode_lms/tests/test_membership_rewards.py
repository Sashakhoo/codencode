"""Member Club phase 2: points, credit, referrals, offers and vouchers."""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from conftest import issue, login, make_user

import membership_rewards as mr
from app import app
from models import (db, Certificate, Enrollment, MembershipAuditLog, Membership, Redemption, Referral,
                    Registration, RewardRule, RewardTransaction, User)

A = '/api/admin/membership/'


@pytest.fixture
def opened(admin):
    admin.put(A + 'settings', json={'rewards_open': True, 'referrals_open': True, 'privileges_open': True})
    return admin


@pytest.fixture
def member(opened, course):
    u = make_user(course=course)
    issue(opened, u)
    return u


def rule(admin, code, points=100, **kw):
    r = admin.put(A + f'rules/{code}', json={'points': points, 'expires_days': 0, 'is_active': True, **kw})
    assert r.status_code == 200, r.json


def give(admin, u, amount, currency='points', kind='adjust', detail='Test'):
    return admin.post(A + f'students/{u.id}/ledger',
                      json={'currency': currency, 'kind': kind, 'amount': amount, 'detail': detail})


def offer(admin, **kw):
    r = admin.post(A + 'offers', json={'title': 'Free workshop', 'category': 'workshop', 'description': 'D',
                                       'terms': 'T', 'how_to_use': 'H', 'points_cost': 100, 'is_published': True, **kw})
    assert r.status_code == 201, r.json
    return r.json['id']


def mine(u):
    return login(u).get('/api/membership/rewards').json


def claim(u, oid):
    return login(u).post(f'/api/membership/offers/{oid}/claim', json={})


def sign_up(code, **kw):
    n = Registration.query.count()
    data = {'full_name': 'New Student', 'email': f'new{n}@test.local', 'whatsapp': f'01399{n:05d}',
            'course': 'Python Fundamentals', 'source': 'portal', 'ref': code, **kw}
    r = app.test_client().post('/register', json=data)
    assert r.status_code == 200
    return db.session.get(Registration, r.json['id'])


def enrol(admin, reg, course, paid=True):
    r = admin.post(f'/api/admin/registrations/{reg.id}/approve',
                   json={'course_id': course.id, 'payment_status': 'paid' if paid else 'pending', 'send_email': False})
    assert r.status_code == 200, r.json
    db.session.expire_all()


# ── Balance arithmetic ──
def lot(i, amount, day, expires=None):
    return SimpleNamespace(id=i, amount=amount, decided_at=datetime(2026, 1, day, 4), expires_on=expires)


def test_spending_uses_the_soonest_to_expire_first():
    rows = [lot(1, 100, 1), lot(2, 100, 2, date(2026, 1, 20)), lot(3, -60, 3)]
    assert mr.compute_balance(rows, date(2026, 1, 10)) == (140, {'on': '2026-01-20', 'amount': 40})
    assert mr.compute_balance(rows, date(2026, 1, 20))[0] == 140      # last day still counts
    assert mr.compute_balance(rows, date(2026, 1, 21)) == (100, None)


def test_expired_points_cannot_cover_later_spending():
    rows = [lot(1, 50, 1, date(2026, 1, 5)), lot(2, 100, 6), lot(3, -30, 7)]
    assert mr.compute_balance(rows, date(2026, 1, 8))[0] == 70


# ── Closed by default ──
def test_everything_starts_closed_and_off(admin, course):
    u = make_user(course=course)
    issue(admin, u)
    assert mine(u) == {'open': {'rewards': False, 'referrals': False, 'privileges': False}}
    assert all(not r['is_active'] and not r['points'] for r in admin.get(A + 'rewards').json['rules'])
    oid = offer(admin, points_cost=0)
    assert claim(u, oid).status_code == 404


def test_drafts_and_incomplete_offers_stay_hidden(opened, member):
    oid = offer(opened, points_cost=0, is_published=False)
    assert mine(member)['offers'] == [] and claim(member, oid).status_code == 404
    bad = {'title': 'X', 'category': 'discount', 'points_cost': 0, 'is_published': True}
    assert opened.post(A + 'offers', json=bad).status_code == 400


# ── Points ──
def test_points_need_approval_and_skip_history(opened, course):
    old = make_user(course=course)
    issue(opened, old)
    rule(opened, 'enrolment')
    new = make_user(course=course)
    Enrollment.query.filter_by(student_id=new.id).update({'enrolled_at': datetime.utcnow() + timedelta(minutes=1)})
    db.session.commit()
    issue(opened, new)
    for _ in range(3):                      # looking again never proposes twice
        pending = opened.get(A + 'rewards').json['points']
    assert [p['student_id'] for p in pending] == [new.id]
    assert mine(new)['points'] == {'balance': 0, 'pending': 100, 'next_expiry': None}
    ids = {'ids': [pending[0]['id']], 'approve': True}
    assert opened.post(A + 'points/decide', json=ids).json == {'done': 1, 'skipped': 0}
    assert opened.post(A + 'points/decide', json=ids).json == {'done': 0, 'skipped': 1}
    assert mine(new)['points']['balance'] == 100 and opened.get(A + 'rewards').json['points'] == []


def test_unpaid_enrolment_is_not_approved(opened, member, course):
    rule(opened, 'enrolment')
    e = Enrollment.query.filter_by(student_id=member.id).one()
    e.enrolled_at = datetime.utcnow() + timedelta(minutes=1)
    db.session.commit()
    tid = opened.get(A + 'rewards').json['points'][0]['id']
    e.payment_status = 'cancelled'
    db.session.commit()
    assert opened.post(A + 'points/decide', json={'ids': [tid], 'approve': True}).json['skipped'] == 1


def test_completion_waits_for_a_released_certificate(opened, member, course):
    rule(opened, 'completion')
    c = Certificate(student_id=member.id, course_id=course.id, cert_number='CC-R-1',
                    issued_at=datetime.utcnow() + timedelta(minutes=1), certificate_date=date.today() + timedelta(days=5))
    db.session.add(c)
    db.session.commit()
    assert opened.get(A + 'rewards').json['points'] == []
    c.certificate_date = date.today() - timedelta(days=1)
    db.session.commit()
    assert [p['kind'] for p in opened.get(A + 'rewards').json['points']] == ['completion']


def test_manual_awards_and_limits(opened, member):
    assert give(opened, member, 50, kind='event', detail='AI Camp').status_code == 200
    assert give(opened, member, 50, kind='event', detail=' ai  camp ').status_code == 409
    assert give(opened, member, -60).status_code == 409                       # never below zero
    for bad in (dict(amount=0), dict(amount=1.5), dict(amount=True), dict(amount='5'), dict(amount=5, detail=' '),
                dict(amount=5, currency='cash'), dict(amount=5, currency='credit', kind='event'),
                dict(amount=5, currency='credit', kind='use'), dict(amount=-5, kind='event')):
        assert give(opened, member, **bad).status_code == 400, bad
    assert mine(member)['points']['balance'] == 50


def test_points_and_credit_never_mix(opened, member):
    give(opened, member, 5000, currency='credit')
    assert (mine(member)['points']['balance'], mine(member)['credit']['balance']) == (0, 5000)
    assert claim(member, offer(opened)).json['state'] == 'points'
    assert give(opened, member, -5001, currency='credit', kind='use', detail='Course').status_code == 409
    assert give(opened, member, -2000, currency='credit', kind='use', detail='Course').status_code == 200
    assert mine(member)['credit']['balance'] == 3000


# ── Claims and vouchers ──
def test_claim_to_used_voucher(opened, member):
    give(opened, member, 150)
    oid = offer(opened)
    assert claim(member, oid).status_code == 201
    assert mine(member)['points']['balance'] == 50 and claim(member, oid).json['state'] == 'points'
    rid = Redemption.query.one().id
    assert mine(member)['redemptions'][0]['voucher'] is None
    act = lambda a: opened.post(A + f'claims/{rid}', json={'action': a})
    assert act('use').status_code == 409
    code = act('approve').json['voucher']
    assert act('approve').status_code == 409 and mine(member)['redemptions'][0]['voucher'] == code
    typed = code.lower().replace('-', ' ')
    assert opened.get(A + 'voucher', query_string={'code': typed}).json['name'] == member.name
    assert act('use').status_code == 200 and act('use').status_code == 409 and act('reject').status_code == 409
    assert login(member).post(f'/api/membership/redemptions/{rid}/cancel', json={}).status_code == 409


@pytest.mark.parametrize('how', ['member', 'admin', 'voucher'])
def test_points_come_back_once(opened, member, how):
    give(opened, member, 100)
    claim(member, offer(opened))
    rid = Redemption.query.one().id
    if how == 'voucher':
        opened.post(A + f'claims/{rid}', json={'action': 'approve'})
    for expected in (200, 409):
        r = (login(member).post(f'/api/membership/redemptions/{rid}/cancel', json={}) if how == 'member'
             else opened.post(A + f'claims/{rid}', json={'action': 'reject'}))
        assert r.status_code == expected
    assert mine(member)['points']['balance'] == 100


def test_expired_voucher_is_refused(opened, member):
    claim(member, offer(opened, points_cost=0))
    r = Redemption.query.one()
    opened.post(A + f'claims/{r.id}', json={'action': 'approve'})
    Redemption.query.update({'expires_on': date.today() - timedelta(days=2)})
    db.session.commit()
    assert mine(member)['redemptions'][0]['status'] == 'expired'
    assert opened.post(A + f'claims/{r.id}', json={'action': 'use'}).status_code == 409


def test_offer_rules(opened, member, course):
    other = make_user(course=course)
    issue(opened, other)
    state = lambda **kw: claim(member, offer(opened, points_cost=0, **kw)).json.get('state', 'ok')
    day = lambda n: (date.today() + timedelta(days=n)).isoformat()
    assert state(tiers=['premium', 'elite']) == 'tier' and state(founding_only=True) == 'founding'
    assert state(starts_on=day(3)) == 'not_started' and state(claimable=False) == 'info'
    assert claim(member, offer(opened, points_cost=0, ends_on=day(-2))).status_code == 404
    last = offer(opened, points_cost=0, quantity=1)
    assert claim(other, last).status_code == 201 and claim(member, last).json['state'] == 'sold_out'
    once = offer(opened, points_cost=0, per_member=1, per_year=True)
    assert claim(member, once).status_code == 201 and claim(member, once).json['state'] == 'limit'
    Redemption.query.filter_by(offer_id=once).update({'created_at': datetime.utcnow() - timedelta(days=370)})
    db.session.commit()
    assert claim(member, once).status_code == 201          # a new year


# ── Referrals ──
def code_of(u):
    return mine(u)['referral']['link'].split('ref=')[1]


def test_referral_from_link_to_reward(opened, member, course):
    rule(opened, 'referral', points=200, credit_sen=5000)
    reg = sign_up(code_of(member).lower())
    ref = Referral.query.one()
    ok = lambda: opened.post(A + f'referrals/{ref.id}', json={'approve': True})
    assert ok().json['check'] == 'waiting'
    enrol(opened, reg, course, paid=False)
    assert ok().json['check'] == 'unpaid'
    Enrollment.query.filter_by(student_id=reg.user_id).update({'payment_status': 'paid'})
    db.session.commit()
    assert ok().status_code == 200 and ok().status_code == 409
    me = mine(member)
    assert (me['points']['balance'], me['credit']['balance']) == (200, 5000)
    assert me['referral']['list'][0]['status'] == 'approved' and 'New Student' not in str(me)


def test_bad_referrals(opened, member, course):
    rule(opened, 'referral')
    code = code_of(member)
    sign_up(code, email=member.email.upper())
    sign_up('NOSUCH1')
    sign_up('')
    sign_up({'a': 1})
    assert Referral.query.count() == 0                     # own link and unknown codes
    existing = make_user()
    existing.created_at = datetime.utcnow() - timedelta(days=30)
    db.session.commit()
    reg = sign_up(code, email=existing.email)
    enrol(opened, reg, course)
    ref = Referral.query.one()
    assert opened.post(A + f'referrals/{ref.id}', json={'approve': True, 'confirm_flagged': True}).json['check'] == 'existing'
    reg = sign_up(code, whatsapp=member.phone)
    enrol(opened, reg, course)
    ref = Referral.query.order_by(Referral.id.desc()).first()
    assert opened.post(A + f'referrals/{ref.id}', json={'approve': True}).json['check'] == 'same_phone'
    assert opened.post(A + f'referrals/{ref.id}', json={'approve': True, 'confirm_flagged': True}).status_code == 200


def test_same_new_student_is_rewarded_once(opened, member, course):
    rule(opened, 'referral')
    code = code_of(member)
    a, b = sign_up(code, email='twice@test.local'), sign_up(code, email='twice@test.local')
    enrol(opened, a, course)
    b.user_id, b.status = a.user_id, 'enrolled'
    db.session.commit()
    first, second = Referral.query.order_by(Referral.id).all()
    assert opened.post(A + f'referrals/{first.id}', json={'approve': True}).status_code == 200
    assert opened.post(A + f'referrals/{second.id}', json={'approve': True}).json['check'] == 'duplicate'


def test_links_stop_when_closed_or_suspended(opened, member):
    code = code_of(member)
    opened.put(A + 'settings', json={'referrals_open': False})
    sign_up(code)
    opened.put(A + 'settings', json={'referrals_open': True})
    opened.put(A + str(Membership.query.one().id), json={'status': 'suspended'})
    sign_up(code)
    assert Referral.query.count() == 0


# ── Access ──
def test_access(opened, member, course):
    other = make_user(course=course)
    issue(opened, other)
    claim(member, offer(opened, points_cost=0))
    rid = Redemption.query.one().id
    assert login(other).post(f'/api/membership/redemptions/{rid}/cancel', json={}).status_code == 404
    assert mine(other)['redemptions'] == []
    calls = [('get', 'rewards'), ('put', 'rules/event'), ('post', 'offers'), ('put', 'offers/1'),
             ('post', 'points/decide'), ('get', f'students/{member.id}/ledger'), ('post', f'students/{member.id}/ledger'),
             ('post', 'referrals/1'), ('post', f'claims/{rid}'), ('get', 'voucher?code=x')]
    s, t, anon = login(member), login(make_user(role='teacher')), app.test_client()
    for method, url in calls:
        for client, codes in ((s, {403}), (t, {403}), (anon, {302, 401})):
            assert getattr(client, method)(A + url, **({} if method == 'get' else {'json': {}})).status_code in codes, url
    opened.put(A + str(Membership.query.filter_by(user_id=member.id).one().id), json={'status': 'suspended'})
    assert 'points' not in mine(member)
    assert opened.post(A + f'claims/{rid}', json={'action': 'approve'}).status_code == 409


def test_deleting_a_student_cleans_up(opened, member):
    give(opened, member, 100)
    claim(member, offer(opened))
    sign_up(code_of(member))
    uid = member.id
    assert opened.delete(f'/api/admin/students/{uid}').status_code == 200
    assert not User.query.filter_by(id=uid).first()
    assert RewardTransaction.query.count() == Redemption.query.count() == Referral.query.count() == 0


def test_decisions_are_audited(opened, member):
    rule(opened, 'event', points=5)
    give(opened, member, 5, kind='event')
    claim(member, offer(opened, points_cost=0))
    opened.post(A + f'claims/{Redemption.query.one().id}', json={'action': 'approve'})
    actions = {a.action for a in MembershipAuditLog.query}
    assert {'rule_changed', 'balance_changed', 'offer_added', 'claim_approved'} <= actions
