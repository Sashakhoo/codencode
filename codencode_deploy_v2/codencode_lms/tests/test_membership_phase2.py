"""The ten rewards, session seats, tier discounts, stacking, and what parents see."""
import json
from datetime import datetime, timedelta

import pytest

import membership_rewards as mr
from app import app
from conftest import issue, login, make_user
from models import (db, Course, Enrollment, Membership, MembershipAuditLog, MembershipSetting, MembershipTier,
                    MemberOffer, Redemption, Registration, RewardTransaction, Workshop, WorkshopAttendee, WorkshopRun)
from test_membership_rewards import A, claim, give, member, mine, offer, opened, rule  # noqa: F401 (fixtures)
from test_phase3 import as_parent, make_link, turn_on


def set_tier(u, code):
    Membership.query.filter_by(user_id=u.id).one().tier_id = MembershipTier.query.filter_by(code=code).one().id
    db.session.commit()


def session(offer_id=None, seats=0, days=7, capacity=None):
    w = Workshop(title='AI evening')
    db.session.add(w)
    db.session.flush()
    run = WorkshopRun(workshop_id=w.id, start_datetime=mr._now() + timedelta(days=days), venue='JB',
                      capacity=capacity, redeem_offer_id=offer_id, redeem_seats=seats)
    db.session.add(run)
    db.session.commit()
    return run


def claims_action(admin, rid, action):
    return admin.post(A + f'claims/{rid}', json={'action': action})


def last_claim(u):
    db.session.expire_all()
    return Redemption.query.filter_by(user_id=u.id).order_by(Redemption.id.desc()).first()


def voucher(admin, u, sen=5000, cost=100):
    """A course voucher, claimed and approved."""
    give(admin, u, cost)
    oid = offer(admin, title=f'RM{sen // 100} course voucher', category='voucher', points_cost=cost, voucher_sen=sen)
    assert claim(u, oid).status_code == 201
    r = last_claim(u)
    assert claims_action(admin, r.id, 'approve').status_code == 200
    return r.id


def checkout(admin, u, amount=1000, title=None, **benefits):
    """Approve a new sign-up of an existing member with these benefits."""
    c = Course(title=title or f'Next course {Course.query.count()}', paid_hours=10)
    reg = Registration(full_name=u.name, whatsapp=u.phone, email=u.email, course=c.title, status='new')
    db.session.add_all([c, reg])
    db.session.commit()
    r = admin.post(f'/api/admin/registrations/{reg.id}/approve', json={
        'course_id': c.id, 'payment_status': 'paid', 'amount': amount, 'benefits': benefits})
    db.session.expire_all()
    return r, Enrollment.query.filter_by(student_id=u.id, course_id=c.id).first()


# ── The rewards ──
def test_ten_rewards_start_as_drafts_and_are_added_once(member):
    MembershipSetting.query.filter_by(key='rewards_seeded').delete()
    db.session.commit()
    mr.seed_rewards()
    mr.seed_rewards()
    rows = MemberOffer.query.order_by(MemberOffer.id).all()
    assert [(o.points_cost, o.tiers) for o in rows] == [
        (500, ''), (800, ''), (1000, ''), (1500, ''), (2500, ''), (3000, ''), (4000, 'premium,elite'), (4000, 'elite'),
        (5000, ''), (5000, 'premium,elite')]
    assert rows[-1].title == 'Selected short course' and [o.voucher_sen for o in rows if o.voucher_sen] == [5000, 10000]
    assert [o.title for o in rows if o.needs_session] == ['AI Discovery masterclass', 'Practical group workshop',
                                                          'Selected short course']
    assert not any(o.is_published for o in rows) and mine(member)['offers'] == []
    for o in rows:
        tr = json.loads(o.translations)
        for lang in ('zh', 'bm'):
            assert all(tr[lang][k] and tr[lang][k] != getattr(o, k) for k, _ in mr.TEXT_FIELDS), (o.title, lang)


def test_reward_form_saves_everything(opened, member):
    oid = offer(opened, voucher_sen=5000, tr={'zh': {'title': '优惠券', 'terms': ' '}, 'bm': 'x', 'fr': {'title': 'Non'}})
    assert mine(member)['offers'][0]['tr'] == {'zh': {'title': '优惠券'}, 'bm': {}}
    row = next(o for o in opened.get(A + 'rewards').json['offers'] if o['id'] == oid)
    assert row['voucher_sen'] == 5000 and row['seats_left'] == 0
    for bad in ({'voucher_sen': -1}, {'voucher_sen': '5'}, {'voucher_sen': 100, 'needs_session': True}):
        r = opened.post(A + 'offers', json={'title': 'X', 'category': 'voucher', 'points_cost': 1, **bad})
        assert r.status_code == 400, bad


# ── Session seats ──
def test_no_open_seats_no_redemption(opened, member):
    give(opened, member, 1000)
    oid = offer(opened, needs_session=True)
    session()                                              # scheduled, but no seats opened
    session(oid, seats=3, days=-1)                         # already over
    full = session(oid, seats=3, capacity=1)
    db.session.add(WorkshopAttendee(run_id=full.id, client_id=make_user().id))
    db.session.commit()
    assert mine(member)['offers'][0]['state'] == 'no_seats' and mine(member)['offers'][0]['sessions'] == []
    assert claim(member, oid).status_code == 409 and mine(member)['points']['balance'] == 1000


def test_seat_is_held_booked_and_given_back(opened, member, course):
    give(opened, member, 1000)
    oid, wrong = offer(opened, needs_session=True), offer(opened, title='Other', needs_session=True)
    run, other = session(oid, seats=1), session(wrong, seats=1)
    go = lambda u, rid: login(u).post(f'/api/membership/offers/{oid}/claim', json={'run_id': rid})
    for bad in (None, 'x', 10 ** 6, other.id):
        assert go(member, bad).status_code == 409, bad
    assert go(member, run.id).status_code == 201
    friend = make_user(course=course)
    issue(opened, friend)
    assert mr.course_benefits(friend.id)
    give(opened, friend, 1000)
    assert go(friend, run.id).status_code == 409 and mr.balance(friend.id, 'points')[0] == 1000      # one seat only

    r = last_claim(member)
    assert claims_action(opened, r.id, 'approve').status_code == 200
    seat = WorkshopAttendee.query.filter_by(run_id=run.id, client_id=member.id).one()
    assert (seat.payment_amount, seat.payment_method, seat.payment_status) == (0, 'Points', 'paid')
    assert last_claim(member).expires_on == run.start_datetime.date()
    assert mine(member)['redemptions'][0]['session']['title'] == 'AI evening'
    # The seat can't disappear without the points going back.
    assert opened.delete(f'/api/admin/workshop-runs/{run.id}/attendees/{seat.id}').status_code == 409
    assert opened.delete(f'/api/admin/workshop-runs/{run.id}').status_code == 409
    assert opened.delete(f'/api/admin/workshops/{run.workshop_id}').status_code == 409
    assert claims_action(opened, r.id, 'reject').status_code == 200
    assert WorkshopAttendee.query.filter_by(run_id=run.id).count() == 0 and mine(member)['points']['balance'] == 1000
    assert go(friend, run.id).status_code == 201


def test_seat_claim_cannot_be_approved_after_the_session(opened, member):
    give(opened, member, 1000)
    oid = offer(opened, needs_session=True)
    run = session(oid, seats=2)
    assert login(member).post(f'/api/membership/offers/{oid}/claim', json={'run_id': run.id}).status_code == 201
    run.start_datetime = mr._now() - timedelta(hours=1)
    db.session.commit()
    assert claims_action(opened, last_claim(member).id, 'approve').status_code == 409


def test_admin_opens_seats_when_scheduling(opened):
    oid, plain = offer(opened, needs_session=True), offer(opened, title='Plain')
    w = Workshop(title='W', price_per_pax=100)
    db.session.add(w)
    db.session.commit()
    body = {'start_datetime': '2030-01-01T10:00', 'redeem_offer_id': oid, 'redeem_seats': 4}
    made = opened.post(f'/api/admin/workshops/{w.id}/runs', json=body)
    assert made.status_code == 201 and made.json['run']['redeem_seats'] == 4
    url = f"/api/admin/workshop-runs/{made.json['run']['id']}"
    for bad in ({'redeem_seats': -1}, {'redeem_seats': '4'}, {'redeem_seats': 2, 'redeem_offer_id': plain},
                {'redeem_seats': 2, 'redeem_offer_id': None}):
        assert opened.put(url, json=bad).status_code == 400, bad
    assert opened.put(url, json={'venue': 'KL'}).json['run']['redeem_seats'] == 4       # untouched
    assert next(o for o in opened.get(A + 'rewards').json['offers'] if o['id'] == oid)['seats_left'] == 4
    assert [o['id'] for o in opened.get(A + 'seat-rewards').json] == [oid]
    # A seat paid with points is not counted as income.
    db.session.add_all([WorkshopAttendee(run_id=made.json['run']['id'], client_id=make_user().id, payment_status='paid',
                                         payment_amount=a) for a in (0, 100, None)])
    db.session.commit()
    assert opened.get(url).json['revenue'] == 200


# ── Course price ──
@pytest.mark.parametrize('code, pays', [('premium', 950), ('elite', 900)])
def test_tier_discount_replaces_the_lower_one(opened, member, code, pays):
    set_tier(member, code)
    r, e = checkout(opened, member, tier_discount=True)
    assert r.status_code == 200 and r.json['price']['total'] == pays == e.payment_amount
    assert e.payment_discount_amount == 1000 - pays and code.capitalize() in e.payment_discount_reason
    assert MembershipAuditLog.query.filter_by(action='discount_used').count() == 1


def test_tier_discount_then_one_voucher(opened, member):
    set_tier(member, 'elite')
    first, second = voucher(opened, member), voucher(opened, member, sen=10000)
    shown = opened.get(A + f'students/{member.id}/benefits').json
    assert (shown['tier'], shown['percent'], [v['sen'] for v in shown['vouchers']]) == ('Elite', 10, [5000, 10000])
    r, e = checkout(opened, member, tier_discount=True, voucher_ids=[first, second])
    assert r.status_code == 409 and e is None                                  # two vouchers
    r, e = checkout(opened, member, tier_discount=True, voucher_ids=[first])
    assert r.json['price']['total'] == 850 == e.payment_amount                 # 10% first, then RM50
    assert db.session.get(Redemption, first).status == 'used' and db.session.get(Redemption, second).status == 'approved'
    r, e = checkout(opened, member, voucher_ids=[first])
    assert r.status_code == 409 and e is None                                  # already used


def test_referral_credit_is_used_alone(opened, member):
    set_tier(member, 'elite')
    v = voucher(opened, member)
    give(opened, member, 5000, currency='credit')
    for mix in ({'tier_discount': True}, {'voucher_ids': [v]}, {'tier_discount': True, 'voucher_ids': [v]}):
        r, e = checkout(opened, member, credit_sen=5000, **mix)
        assert r.status_code == 409 and e is None, mix
    assert mr.balance(member.id, 'credit')[0] == 5000 and db.session.get(Redemption, v).status == 'approved'
    assert checkout(opened, member, credit_sen=5001)[0].status_code == 409
    r, e = checkout(opened, member, credit_sen=5000)
    assert e.payment_amount == 950 and mr.balance(member.id, 'credit')[0] == 0


def test_price_checks(opened, member, course):
    v = voucher(opened, member)
    assert checkout(opened, member, tier_discount=True)[0].status_code == 409        # Classic has none
    assert checkout(opened, member, amount=None, voucher_ids=[v])[0].status_code == 409
    assert checkout(opened, make_user(), voucher_ids=[v])[0].status_code == 409      # not a member
    friend = make_user(course=course)
    issue(opened, friend)
    assert mr.course_benefits(friend.id)
    assert checkout(opened, friend, voucher_ids=[v])[0].status_code == 409           # someone else's
    row = db.session.get(Redemption, v)
    row.expires_on = mr._today() - timedelta(days=1)
    db.session.commit()
    assert checkout(opened, member, voucher_ids=[v])[0].status_code == 409           # after 90 days
    r, e = checkout(opened, member)                                                  # nothing chosen
    assert r.json['price'] is None and (e.payment_amount, e.payment_discount_amount) == (1000, None)
    assert login(member).get(A + f'students/{member.id}/benefits').status_code in (302, 401, 403)


def test_voucher_lasts_90_days(opened, member):
    assert db.session.get(Redemption, voucher(opened, member)).expires_on == mr._today() + timedelta(days=90)


def test_fully_covered_course_earns_nothing(opened, member):
    rule(opened, 'enrolment', points=30)
    r, e = checkout(opened, member, amount=50, voucher_ids=[voucher(opened, member)])
    assert e.payment_amount == 0 and opened.get(A + 'rewards').json['points'] == []
    checkout(opened, member, amount=50)
    assert [p['amount'] for p in opened.get(A + 'rewards').json['points']] == [300]


def test_discount_can_be_changed_in_settings(opened, member):
    try:
        put = lambda **kw: opened.put(A + 'tiers', json={'premium': 2800, 'elite': 5600, **kw}).status_code
        for bad in (-1, 101, 7.5, '7', None):
            assert put(premium_discount=bad) == 400, bad
        assert put(premium_discount=7) == 200
        set_tier(member, 'premium')
        assert mine(member)['tier']['discount'] == 7
        assert checkout(opened, member, tier_discount=True)[1].payment_amount == 930
        assert put() == 200 and mine(member)['tier']['discount'] == 7                # left alone
    finally:
        MembershipSetting.query.filter(MembershipSetting.key.like('tier_%:%')).delete()
        db.session.commit()


# ── Parents ──
def test_parent_sees_points_rewards_and_payments(opened, member):
    turn_on('parent_access')
    rule(opened, 'event', points=50)
    give(opened, member, 50, kind='event', detail='Open day')
    vid = voucher(opened, member)
    code = db.session.get(Redemption, vid).voucher_code
    offer(opened, title='Hidden draft', is_published=False)
    e = Enrollment.query.filter_by(student_id=member.id).one()
    e.payment_amount, e.payment_remarks, member.ic_number = 1128, 'private note', '010203-01-0405'
    db.session.commit()
    r = as_parent(make_link(opened, member))
    d = r.json
    assert (d['email'], d['phone']) == (member.email, member.phone)
    assert [(p['status'], p['amount']) for p in d['payments']] == [('paid', 1128)]
    assert d['club']['points'] == 50 and d['club']['tier']['name'] == 'Classic'
    assert [o['title'] for o in d['club']['offers']] == ['RM50 course voucher']
    assert [(x['title'], x['status']) for x in d['club']['redemptions']] == [('RM50 course voucher', 'approved')]
    assert {h['kind'] for h in d['club']['history']} == {'event', 'adjust', 'redeem'}
    for secret in (code, 'private note', '010203', 'Hidden draft'):
        assert secret not in r.text, secret
    opened.put(A + 'settings', json={'rewards_open': False})
    assert as_parent(make_link(opened, member)).json['club'] is None
