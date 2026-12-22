"""
Member Club phase 2: points, course credit, referrals, rewards and privileges
=============================================================================
Two balances, never mixed: points (spent on rewards) and course credit in sen
(used by an admin against a course fee). Neither can be withdrawn as cash.
A third record, lifetime points, can't be spent and only decides the tier. Paid
enrolments and completed courses add to it; bonuses don't.

Nothing is earned, offered or shown until an admin sets it up and opens it.
"""

import json
import re
import secrets
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from flask import jsonify, request
from flask_login import current_user
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

import membership as mc
from membership import _audit, _bad, _digits, _norm
from models import (db, to_myt, User, Course, Enrollment, Certificate, Membership, MembershipSetting, MembershipTier,
                    RewardRule, RewardTransaction, ReferralCode, Referral, MemberOffer, Redemption,
                    WorkshopAttendee, WorkshopRun)
from seeds.rewards import REWARDS

# enrolment and completion are found automatically; event and achievement are
# awarded by an admin; referral is paid when an admin approves one.
RULES = ('enrolment', 'completion', 'referral', 'event', 'achievement')
AUTO, MANUAL = ('enrolment', 'completion'), ('event', 'achievement')
CATEGORIES = ('course', 'workshop', 'discount', 'voucher', 'priority', 'activity', 'partner')
MAX_AMOUNT = 1_000_000
BY_POINTS = 'Points'      # payment method of a session seat booked with points
TEXT_FIELDS = (('title', 120), ('description', 2000), ('terms', 4000), ('how_to_use', 2000))
_ALPHABET = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ'      # no 0/O or 1/I


def _code(n):
    return ''.join(secrets.choice(_ALPHABET) for _ in range(n))


def _today():
    return to_myt(datetime.utcnow()).date()


def _day(dt):
    return to_myt(dt).strftime('%Y-%m-%d') if dt else None


def _is_int(v, low, high):
    return type(v) is int and low <= v <= high


def ensure_defaults():
    for code in RULES:
        if db.session.get(RewardRule, code) is None:
            db.session.add(RewardRule(code=code))
            mc._commit_ignoring_duplicate()


def seed_rewards():
    """Add the first rewards once, as drafts. The marker is saved with them, so
    two workers starting together can't add them twice."""
    if db.session.get(MembershipSetting, 'rewards_seeded'):
        return
    db.session.add(MembershipSetting(key='rewards_seeded', value='1'))
    for r in REWARDS:
        db.session.add(MemberOffer(**{**r, 'translations': json.dumps(r['translations'], ensure_ascii=False)}))
    mc._commit_ignoring_duplicate()


def delete_for_user(user_id):
    """Called before a student account is deleted."""
    Redemption.query.filter_by(user_id=user_id).delete()
    RewardTransaction.query.filter_by(user_id=user_id).delete()
    Referral.query.filter_by(referrer_id=user_id).delete()
    ReferralCode.query.filter_by(user_id=user_id).delete()
    db.session.flush()


def _locked(model, **key):
    """Read a row fresh and hold it until commit, so two clicks can't both act."""
    return model.query.filter_by(**key).populate_existing().with_for_update().first()


# ── Balances ──────────────────────────────────
def compute_balance(rows, today=None):
    """(balance, next expiry) from one member's approved rows in one currency.
    Spending uses up whatever expires soonest, so expiry needs no extra rows."""
    today = today or _today()
    lots = []            # [left, expires_on]
    for r in sorted(rows, key=lambda r: (r.decided_at, r.id)):
        if r.amount > 0:
            lots.append([r.amount, r.expires_on or date.max])
            continue
        need, on = -r.amount, to_myt(r.decided_at).date()
        for lot in sorted((l for l in lots if l[1] >= on), key=lambda l: l[1]):
            take = min(need, lot[0])
            lot[0] -= take
            need -= take
    live = [l for l in lots if l[0] and l[1] >= today]
    soon = min((l[1] for l in live if l[1] != date.max), default=None)
    return sum(l[0] for l in live), soon and {
        'on': soon.isoformat(), 'amount': sum(l[0] for l in live if l[1] == soon)}


def balance(user_id, currency):
    return compute_balance(RewardTransaction.query.filter_by(
        user_id=user_id, currency=currency, status='approved').all())


def promote(m):
    """Move a member up to the tier their lifetime points reach. Never down:
    a tier an admin gave by hand stays until an admin changes it."""
    codes, life, reach = [c for c, _ in mc.TIERS], balance(m.user_id, 'tier')[0], mc.get_tier_points()
    reached = max((c for c in codes if reach[c] <= life), key=codes.index)
    if codes.index(reached) > codes.index(m.tier.code):
        tier = MembershipTier.query.filter_by(code=reached).one()
        _audit('tier_changed', m.member_id, f'{m.tier.name} to {tier.name}, {life} lifetime points')
        m.tier = tier


def _tier_progress(m):
    codes = [c for c, _ in mc.TIERS]
    after = codes[codes.index(m.tier.code) + 1:]
    return {'lifetime': balance(m.user_id, 'tier')[0],
            'per_hour': sum(r.points for r in RewardRule.query if r.code in AUTO and r.is_active),
            'name': m.tier.name, 'discount': mc.get_tier_discounts()[m.tier.code],
            'next': {'name': dict(mc.TIERS)[after[0]], 'at': mc.get_tier_points()[after[0]]} if after else None}


def _all_balances():
    rows = defaultdict(list)
    for r in RewardTransaction.query.filter_by(status='approved'):
        rows[(r.user_id, r.currency)].append(r)
    out = defaultdict(lambda: {'points': 0, 'credit': 0, 'tier': 0})
    for (uid, currency), rs in rows.items():
        out[uid][currency] = compute_balance(rs)[0]
    return out


def _approved(user_id, currency, amount, kind, detail, source_key=None, expires_days=0):
    now = datetime.utcnow()
    row = RewardTransaction(
        user_id=user_id, currency=currency, amount=amount, kind=kind, detail=detail[:200], source_key=source_key,
        status='approved', created_by=current_user.id, created_at=now, decided_by=current_user.id, decided_at=now,
        expires_on=_today() + timedelta(days=expires_days) if expires_days and amount > 0 else None)
    db.session.add(row)
    return row


def hour_points(rate, hours):
    return int(Decimal(str(hours or 0)) * rate + Decimal('0.5'))      # half a point rounds up


def _is_paid(e):
    """Free and fully discounted places don't earn paid-training points."""
    return e.payment_status == 'paid' and e.payment_amount != 0


def _earnings():
    """(key, user id, rule, points, course, when, is new) for every paid
    enrolment and released certificate of an active member that isn't in the
    ledger yet. New means since the rule was switched on. key is unique in the
    ledger, so nothing can be rewarded twice."""
    active = {m.user_id for m in Membership.query.filter_by(status='active')}
    paid = [e for e in Enrollment.query.options(joinedload(Enrollment.course)) if _is_paid(e)]
    paid_ids = {(e.student_id, e.course_id) for e in paid}
    known = {k for (k,) in db.session.query(RewardTransaction.source_key).filter(RewardTransaction.kind.in_(AUTO))}
    for rule in RewardRule.query.filter(RewardRule.code.in_(AUTO), RewardRule.is_active.is_(True), RewardRule.points > 0):
        if rule.code == 'enrolment':
            rows = [(e.student_id, e.course, e.enrolled_at) for e in paid]
        else:
            rows = [(c.student_id, c.course, c.issued_at) for c in Certificate.query.options(
                joinedload(Certificate.course)) if c.is_released and (c.student_id, c.course_id) in paid_ids]
        for uid, course, when in rows:
            key = course and f'{rule.code}:{uid}:{course.id}'
            if key and uid in active and key not in known:
                known.add(key)
                yield key, uid, rule.code, hour_points(rule.points, course.paid_hours), course, when, \
                    bool(when and when >= rule.active_since)


def _propose(key, uid, code, points, course):
    db.session.add(RewardTransaction(user_id=uid, currency='points', amount=points, kind=code,
                                     detail=course.title[:200], source_key=key))
    mc._commit_ignoring_duplicate()


def sync_pending():
    """Propose points for everything new. A course whose hours aren't set waits
    until they are. Older activity waits for an admin: see past_earnings()."""
    for key, uid, code, points, course, _, new in list(_earnings()):
        if new and points:
            _propose(key, uid, code, points, course)


def past_earnings():
    return [e for e in _earnings() if not e[-1]]


def _still_earned(row):
    """The enrolment, unless it was cancelled or unpaid, or the course's hours
    were cleared, since the points were proposed."""
    e = Enrollment.query.filter_by(student_id=row.user_id, course_id=int(row.source_key.split(':')[2])).first()
    return e if e and _is_paid(e) and e.course.paid_hours else None


# ── Referrals ─────────────────────────────────
def referral_code(user_id):
    row = db.session.get(ReferralCode, user_id)
    while row is None:
        db.session.add(ReferralCode(user_id=user_id, code=_code(7)))
        mc._commit_ignoring_duplicate()      # lost a race or, very rarely, a repeated code
        row = db.session.get(ReferralCode, user_id)
    return row.code


def record_referral(reg, code):
    """Called after a public sign-up is saved. Silent about unknown codes, so
    the form can't be used to test them, and never allowed to fail a sign-up."""
    try:
        code = re.sub(r'\W', '', str(code or '')).upper()[:12]
        settings = mc.get_settings()
        if not code or not settings['enabled'] or not settings['referrals_open']:
            return
        row = ReferralCode.query.filter_by(code=code).first()
        m = row and Membership.query.filter_by(user_id=row.user_id, status='active').first()
        if not m or m.user.email.lower() == reg.email.lower():      # own link
            return
        db.session.add(Referral(referrer_id=m.user_id, registration_id=reg.id))
        db.session.commit()
    except Exception:
        db.session.rollback()


def referral_check(r):
    """What stands between this referral and its reward."""
    reg = r.registration
    user = db.session.get(User, reg.user_id) if reg.user_id else None
    if reg.status == 'cancelled':
        return 'cancelled'
    if reg.status != 'enrolled' or not user:
        return 'waiting'
    if user.id == r.referrer_id or user.email.lower() == r.referrer.email.lower():
        return 'self'
    if user.created_at and user.created_at < reg.submitted_at:
        return 'existing'                   # already had an account: not a new student
    if Referral.query.filter(Referral.referred_user_id == user.id, Referral.id != r.id).first():
        return 'duplicate'
    if not Enrollment.query.filter_by(student_id=user.id, payment_status='paid').first():
        return 'unpaid'
    if _digits(reg.whatsapp) and _digits(reg.whatsapp) == _digits(r.referrer.phone):
        return 'same_phone'                 # maybe family: a person decides
    return 'ready'


# ── Offers ────────────────────────────────────
def _open_claims(offer_id=None, user_id=None):
    q = Redemption.query.filter(Redemption.status.in_(('requested', 'approved', 'used')))
    if offer_id:
        q = q.filter_by(offer_id=offer_id)
    if user_id:
        q = q.filter_by(user_id=user_id)
    return q.all()


def _now():
    return to_myt(datetime.utcnow())      # session times are typed in and kept in Malaysian time


def open_seats(offer_ids):
    """{offer id: [(run, seats left)]} for sessions still to come. A seat is
    held from the moment it is claimed."""
    out = defaultdict(list)
    runs = WorkshopRun.query.filter(WorkshopRun.redeem_offer_id.in_(offer_ids), WorkshopRun.redeem_seats > 0,
                                    WorkshopRun.start_datetime > _now()).order_by(WorkshopRun.start_datetime).all()
    if not runs:
        return out
    held = defaultdict(list)
    for c in _open_claims():
        if c.run_id:
            held[c.run_id].append(c.status)
    for run in runs:
        left = run.redeem_seats - len(held[run.id])
        if run.capacity:      # approved claims are already attendees
            left = min(left, run.capacity - len(run.attendees) - held[run.id].count('requested'))
        if left > 0:
            out[run.redeem_offer_id].append((run, left))
    return out


def seats_for(user_id, seats):
    """Leave out sessions this member already has a place in."""
    going = {a.run_id for a in WorkshopAttendee.query.filter_by(client_id=user_id)}
    going |= {c.run_id for c in _open_claims(user_id=user_id) if c.run_id}
    return [(run, left) for run, left in seats if run.id not in going]


def _run_dict(run):
    return {'id': run.id, 'title': run.workshop.title if run.workshop else '', 'venue': run.venue or '',
            'start': run.start_datetime.isoformat()}


def booked(run_ids):
    """How many places in these sessions were booked with points."""
    return Redemption.query.filter(Redemption.run_id.in_(run_ids), Redemption.status.in_(('requested', 'approved'))).count()


def set_seats(run, data):
    """Read the redemption fields of the session form. Returns an error or None."""
    if 'redeem_seats' not in data:
        return None
    seats, oid = data.get('redeem_seats') or 0, data.get('redeem_offer_id') or None
    if not _is_int(seats, 0, 10000):
        return 'Seats must be a whole number, 0 or more'
    if seats:
        o = db.session.get(MemberOffer, oid) if type(oid) is int else None
        if not o or not o.needs_session:
            return 'Choose which reward these seats are for'
    if oid != run.redeem_offer_id and run.id and booked([run.id]):
        return 'Members have already booked seats here, so the reward can’t be changed'
    run.redeem_seats, run.redeem_offer_id = seats, oid if seats else run.redeem_offer_id
    return None


# ── Course price ──────────────────────────────
def _vouchers(user_id):
    return Redemption.query.filter(Redemption.user_id == user_id, Redemption.status == 'approved',
                                   Redemption.voucher_sen > 0, Redemption.expires_on >= _today())


def course_benefits(user_id):
    """What an active member could use on a course, or None."""
    m = Membership.query.filter_by(user_id=user_id, status='active').first()
    if not m or not mc.is_enabled():
        return None
    return {'tier': m.tier.name, 'percent': mc.get_tier_discounts()[m.tier.code],
            'credit_sen': balance(user_id, 'credit')[0],
            'vouchers': [{'id': r.id, 'title': r.title, 'sen': r.voucher_sen, 'code': r.voucher_code,
                          'expires_on': r.expires_on.isoformat()} for r in _vouchers(user_id).order_by(Redemption.expires_on)]}


def use_on_course(user_id, fee_sen, use, course_title):
    """Work out what a member pays and mark what they used, without committing.
    The tier discount comes off first, then one voucher. Referral credit is
    used on its own. Raises ValueError with a message for the admin."""
    ids, credit = use.get('voucher_ids') or [], use.get('credit_sen') or 0
    tier = use.get('tier_discount') is True
    if not isinstance(ids, list) or not all(type(i) is int for i in ids) or not _is_int(credit, 0, MAX_AMOUNT):
        raise ValueError('Choose the discounts again')
    if not tier and not ids and not credit:
        return None
    if len(set(ids)) > 1:
        raise ValueError('Only one voucher can be used on a course')
    if credit and (tier or ids):
        raise ValueError('Referral credit can’t be combined with the tier discount or a voucher. Use it on another course.')
    m = _locked(Membership, user_id=user_id, status='active') if user_id and mc.is_enabled() else None
    if not m:
        raise ValueError('Only active members can use these discounts')
    if fee_sen is None:
        raise ValueError('Enter the course fee first')
    left, notes = fee_sen, []
    if tier:
        percent = mc.get_tier_discounts()[m.tier.code]
        if not percent:
            raise ValueError(f'{m.tier.name} members have no tier discount')
        left -= int(Decimal(fee_sen) * percent / 100 + Decimal('0.5'))
        notes.append(f'{m.tier.name} {percent}%')
    if ids:
        r = _vouchers(user_id).filter(Redemption.id == ids[0]).populate_existing().with_for_update().first()
        if not r:
            raise ValueError('This voucher was already used or has expired')
        left = max(0, left - r.voucher_sen)
        r.status, r.used_at = 'used', datetime.utcnow()
        notes.append(f'{r.title} {r.voucher_code}')
        _audit('voucher_used', m.member_id, f'{r.title}: {course_title}')
    if credit:
        if credit > balance(user_id, 'credit')[0] or credit > fee_sen:
            raise ValueError('That is more credit than this member can use here')
        left -= credit
        _approved(user_id, 'credit', -credit, 'use', course_title)
        notes.append(f'Referral credit RM{credit / 100:.2f}')
        _audit('balance_changed', m.member_id, f'-RM {credit / 100:.2f} credit, use: {course_title}')
    if tier:
        _audit('discount_used', m.member_id, f'{notes[0]}: {course_title}')
    return {'total_sen': left, 'off_sen': fee_sen - left, 'note': ', '.join(notes)[:200]}


def offer_state(o, m, claims, points, seats=()):
    """'available', 'info', or the reason this member can't claim it now."""
    today = _today()
    if o.tiers and m.tier.code not in o.tiers.split(','):
        return 'tier'
    if o.founding_only and not m.is_founding:
        return 'founding'
    if o.starts_on and today < o.starts_on:
        return 'not_started'
    if not o.claimable:
        return 'info'
    if o.quantity is not None and len(claims) >= o.quantity:
        return 'sold_out'
    mine = [c for c in claims if c.user_id == m.user_id
            and (not o.per_year or to_myt(c.created_at).year == today.year)]
    if o.per_member is not None and len(mine) >= o.per_member:
        return 'limit'
    if o.needs_session and not seats:
        return 'no_seats'
    return 'points' if points < o.points_cost else 'available'


def _offer_dict(o, names):
    return {'id': o.id, 'title': o.title, 'category': o.category, 'description': o.description, 'terms': o.terms,
            'how_to_use': o.how_to_use, 'tr': json.loads(o.translations or '{}'),
            'voucher_sen': o.voucher_sen or 0, 'needs_session': bool(o.needs_session), 'points_cost': o.points_cost, 'claimable': o.claimable,
            'tiers': o.tiers.split(',') if o.tiers else [], 'founding_only': o.founding_only,
            'tier_names': [names[t] for t in o.tiers.split(',')] if o.tiers else [],
            'starts_on': o.starts_on and o.starts_on.isoformat(), 'ends_on': o.ends_on and o.ends_on.isoformat()}


def _redemption_dict(r):
    status, run = r.status, db.session.get(WorkshopRun, r.run_id) if r.run_id else None
    if status == 'approved' and r.expires_on < _today():
        status = 'used' if r.run_id else 'expired'      # the session has taken place
    tr = json.loads(r.offer.translations or '{}')
    if r.title != r.offer.title:                        # renamed since
        tr = {lang: {k: v for k, v in t.items() if k != 'title'} for lang, t in tr.items()}
    return {'session': _run_dict(run) if run else None, 'tr': tr,
            'id': r.id, 'title': r.title, 'points': r.points, 'status': status, 'on': _day(r.created_at),
            'voucher': r.voucher_code if r.status in ('approved', 'used') else None,
            'expires_on': r.expires_on and r.expires_on.isoformat(),
            'how_to_use': r.offer.how_to_use}


def _give_back(r, status):
    """Close a claim and return its points with their original expiry."""
    r.status, r.decided_at = status, datetime.utcnow()
    if r.transaction:
        r.transaction.status = 'voided'
    if r.run_id:
        WorkshopAttendee.query.filter_by(run_id=r.run_id, client_id=r.user_id, payment_method=BY_POINTS).delete()


def _entry_dict(t):
    return {'id': t.id, 'currency': t.currency, 'amount': t.amount, 'status': t.status, 'kind': t.kind,
            'detail': t.detail, 'on': _day(t.decided_at or t.created_at),
            'expires_on': t.expires_on and t.expires_on.isoformat()}


def _tier_names():
    return {t.code: t.name for t in MembershipTier.query}


def _parse_offer(data):
    """Validated column values, or an error message."""
    text = {k: str(data.get(k) or '').strip()[:n] for k, n in TEXT_FIELDS}
    if not text['title']:
        return None, 'Enter a title'
    if data.get('category') not in CATEGORIES:
        return None, 'Choose a category'
    cost = data.get('points_cost', 0)
    if not _is_int(cost, 0, MAX_AMOUNT):
        return None, 'Points must be a whole number, 0 or more'
    limits = {}
    for k in ('quantity', 'per_member'):
        limits[k] = data.get(k)
        if limits[k] is not None and not _is_int(limits[k], 1, MAX_AMOUNT):
            return None, 'Limits must be whole numbers, 1 or more'
    if not _is_int(data.get('voucher_days', 90), 1, 3650):
        return None, 'Voucher days must be from 1 to 3650'
    tiers = data.get('tiers') or []
    if not isinstance(tiers, list) or any(t not in dict(mc.TIERS) for t in tiers):
        return None, 'Unknown tier'
    dates = {}
    for k in ('starts_on', 'ends_on'):
        try:
            dates[k] = date.fromisoformat(data[k]) if data.get(k) else None
        except (ValueError, TypeError):
            return None, 'Dates must be YYYY-MM-DD'
    if dates['starts_on'] and dates['ends_on'] and dates['ends_on'] < dates['starts_on']:
        return None, 'The end date is before the start date'
    voucher, session = data.get('voucher_sen') or 0, data.get('needs_session') is True
    if not _is_int(voucher, 0, MAX_AMOUNT):
        return None, 'The voucher value must be 0 or more'
    if voucher and session:
        return None, 'A reward is either a course voucher or a session seat, not both'
    given = data.get('tr') if isinstance(data.get('tr'), dict) else {}
    tr = {}
    for lang in ('zh', 'bm'):
        words = given.get(lang) if isinstance(given.get(lang), dict) else {}
        tr[lang] = {k: str(words.get(k) or '').strip()[:n] for k, n in TEXT_FIELDS}
        tr[lang] = {k: v for k, v in tr[lang].items() if v}
    published = data.get('is_published') is True
    if published and not (text['description'] and text['terms'] and text['how_to_use']):
        return None, 'Add a description, terms and how to use it before publishing'
    return {**text, **limits, **dates, 'voucher_sen': voucher, 'needs_session': session,
            'translations': json.dumps(tr, ensure_ascii=False), 'category': data['category'], 'points_cost': cost,
            'claimable': cost > 0 or data.get('claimable') is not False,
            'tiers': ','.join(t for t, _ in mc.TIERS if t in tiers) if len(set(tiers)) < len(mc.TIERS) else '',
            'founding_only': data.get('founding_only') is True, 'per_year': data.get('per_year') is True,
            'voucher_days': data.get('voucher_days', 90), 'is_published': published}, None


def parent_summary(user_id):
    """Read-only points and rewards for the parent page. Voucher codes are left
    out: the page needs no login, and a code can be spent."""
    m = Membership.query.filter_by(user_id=user_id, status='active').first() if mc.is_enabled() else None
    if not m or not mc.get_settings()['rewards_open']:
        return None
    points, soon = balance(user_id, 'points')
    rows = RewardTransaction.query.filter_by(user_id=user_id).filter(RewardTransaction.currency != 'tier') \
        .order_by(RewardTransaction.id.desc()).limit(50)
    names = _tier_names()
    return {
        'tier': _tier_progress(m), 'points': points, 'next_expiry': soon, 'credit_sen': balance(user_id, 'credit')[0],
        'history': [{k: d[k] for k in ('currency', 'amount', 'status', 'kind', 'detail', 'on')} for d in map(_entry_dict, rows)],
        'offers': [{'title': o.title, 'tr': json.loads(o.translations or '{}'), 'points': o.points_cost,
                    'tier_names': [names[t] for t in o.tiers.split(',')] if o.tiers else []}
                   for o in MemberOffer.query.filter(MemberOffer.is_published.is_(True), MemberOffer.points_cost > 0)
                   .order_by(MemberOffer.points_cost, MemberOffer.id) if not o.ends_on or o.ends_on >= _today()],
        'redemptions': [{k: d[k] for k in ('title', 'tr', 'points', 'status', 'on', 'expires_on', 'session')}
                        for d in map(_redemption_dict, Redemption.query.filter_by(user_id=user_id)
                                     .order_by(Redemption.id.desc()).limit(50))]}


# ── Routes ────────────────────────────────────
def init_app(app, student_required, admin_required):

    def active_member():
        return Membership.query.filter_by(user_id=current_user.id, status='active').first() if mc.is_enabled() else None

    # ── Student ──
    @app.route('/api/membership/rewards')
    @student_required
    def api_membership_rewards():
        m, settings = active_member(), mc.get_settings()
        out = {'open': {k: bool(m) and settings[f'{k}_open'] for k in ('rewards', 'referrals', 'privileges')}}
        resp = jsonify(out)
        if m and any(out['open'].values()):
            if out['open']['rewards']:
                sync_pending()
                out['tier'] = _tier_progress(m)
            uid = current_user.id
            (points, soon), (credit, credit_soon) = balance(uid, 'points'), balance(uid, 'credit')
            entries = RewardTransaction.query.filter_by(user_id=uid).order_by(RewardTransaction.id.desc()).all()
            names, claims = _tier_names(), defaultdict(list)
            for c in _open_claims():
                claims[c.offer_id].append(c)
            offers, listed = [], MemberOffer.query.filter_by(is_published=True).order_by(MemberOffer.points_cost, MemberOffer.id).all()
            open_runs = open_seats([o.id for o in listed if o.needs_session])
            for o in listed:
                if (o.ends_on and o.ends_on < _today()) or not out['open']['rewards' if o.points_cost else 'privileges']:
                    continue
                seats = seats_for(uid, open_runs[o.id]) if o.needs_session else []
                offers.append({**_offer_dict(o, names), 'state': offer_state(o, m, claims[o.id], points, seats),
                               'sessions': [{**_run_dict(run), 'left': left} for run, left in seats]})
            out.update(
                points={'balance': points, 'next_expiry': soon,
                        'pending': sum(t.amount for t in entries if t.currency == 'points' and t.status == 'pending')},
                credit={'balance': credit, 'next_expiry': credit_soon},
                history=[_entry_dict(t) for t in entries[:100]], offers=offers,
                redemptions=[_redemption_dict(r) for r in Redemption.query.filter_by(user_id=uid)
                             .order_by(Redemption.id.desc()).limit(100)])
            if out['open']['referrals']:
                rule = db.session.get(RewardRule, 'referral')
                refs = Referral.query.filter_by(referrer_id=uid).order_by(Referral.id.desc()).all()
                # Dates and status only: a member isn't told who signed up.
                out['referral'] = {
                    'link': f'{mc._public_base()}/portal?ref={referral_code(uid)}',
                    'reward': {'points': rule.points, 'credit_sen': rule.credit_sen} if rule.is_active else None,
                    'list': [{'on': _day(r.created_at), 'status': r.status} for r in refs]}
            resp = jsonify(out)
        resp.headers['Cache-Control'] = 'no-store'
        return resp

    @app.route('/api/membership/offers/<int:oid>/claim', methods=['POST'])
    @student_required
    def api_membership_claim(oid):
        # Lock the member, then the offer: claims queue up, so neither the
        # balance nor the last voucher can be spent twice.
        m = _locked(Membership, user_id=current_user.id, status='active') if mc.is_enabled() else None
        o = m and _locked(MemberOffer, id=oid, is_published=True)
        if not o or not mc.get_settings()['rewards_open' if o.points_cost else 'privileges_open'] \
                or (o.ends_on and o.ends_on < _today()):
            db.session.rollback()
            return _bad('This offer is no longer available', 404)
        # Seats of one session are only given out under its offer's lock.
        seats = seats_for(m.user_id, open_seats([o.id])[o.id]) if o.needs_session else []
        state = offer_state(o, m, _open_claims(oid), balance(m.user_id, 'points')[0], seats)
        run_id = (request.get_json(silent=True) or {}).get('run_id') if o.needs_session else None
        if state == 'available' and o.needs_session and run_id not in [run.id for run, _ in seats]:
            state = 'no_seats'
        if state != 'available':
            db.session.rollback()
            return jsonify({'error': 'You can’t claim this offer right now', 'state': state}), 409
        r = Redemption(user_id=m.user_id, offer_id=o.id, title=o.title, points=o.points_cost,
                       voucher_sen=o.voucher_sen or 0, run_id=run_id)
        if o.points_cost:
            r.transaction = _approved(m.user_id, 'points', -o.points_cost, 'redeem', o.title)
        db.session.add(r)
        db.session.commit()
        return jsonify({'ok': True}), 201

    @app.route('/api/membership/redemptions/<int:rid>/cancel', methods=['POST'])
    @student_required
    def api_membership_cancel_claim(rid):
        r = _locked(Redemption, id=rid, user_id=current_user.id)
        if not r:
            return _bad('Not found', 404)
        if r.status != 'requested':
            db.session.rollback()
            return _bad('This request has already been handled', 409)
        _give_back(r, 'cancelled')
        db.session.commit()
        return jsonify({'ok': True})

    # ── Admin ──
    @app.route('/api/admin/membership/rewards')
    @admin_required
    def api_admin_rewards():
        sync_pending()
        members = {m.user_id: m for m in Membership.query.options(joinedload(Membership.user))}
        who = lambda uid: {'student_id': uid, 'name': members[uid].user.name if uid in members else '',
                           'member_id': members[uid].member_id if uid in members else ''}
        names, used = _tier_names(), defaultdict(int)
        for c in _open_claims():
            used[c.offer_id] += 1
        rules = {r.code: r.to_dict() for r in RewardRule.query}
        seat_offers = MemberOffer.query.filter_by(needs_session=True).all()
        open_runs = open_seats([o.id for o in seat_offers])
        refs = Referral.query.options(joinedload(Referral.registration), joinedload(Referral.referrer)) \
            .filter_by(status='pending').order_by(Referral.id).all()
        return jsonify({
            'rules': [rules[c] for c in RULES if c in rules],
            'balances': _all_balances(),
            'courses': [{'id': c.id, 'title': c.title, 'hours': c.paid_hours} for c in Course.query.order_by(Course.title)],
            'past': [{'key': key, **who(uid), 'kind': code, 'amount': points, 'detail': course.title, 'on': _day(when)}
                     for key, uid, code, points, course, when, _ in past_earnings()],
            'offers': [{**_offer_dict(o, names), 'is_published': o.is_published, 'quantity': o.quantity,
                        'per_member': o.per_member, 'per_year': o.per_year, 'voucher_days': o.voucher_days,
                        'claimed': used[o.id], 'seats_left': sum(left for _, left in open_runs[o.id])} for o in MemberOffer.query.order_by(MemberOffer.id)],
            'points': [{**_entry_dict(t), **who(t.user_id)} for t in RewardTransaction.query
                       .filter_by(status='pending').order_by(RewardTransaction.id)],
            'claims': [{**_redemption_dict(r), **who(r.user_id)} for r in Redemption.query
                       .options(joinedload(Redemption.offer))
                       .filter(Redemption.status.in_(('requested', 'approved'))).order_by(Redemption.id)],
            'referrals': [{'id': r.id, 'on': _day(r.created_at), 'new_student': r.registration.full_name,
                           'course': r.registration.course or '', 'check': referral_check(r),
                           **who(r.referrer_id)} for r in refs],
        })

    @app.route('/api/admin/membership/rules/<code>', methods=['PUT'])
    @admin_required
    def api_admin_reward_rule(code):
        rule, data = db.session.get(RewardRule, code), request.get_json()
        if not rule:
            return _bad('Unknown rule', 404)
        points, credit, days = data.get('points'), data.get('credit_sen', 0), data.get('expires_days')
        if not _is_int(points, 0, MAX_AMOUNT) or not _is_int(credit, 0, MAX_AMOUNT) or not _is_int(days, 0, 3650):
            return _bad('Enter whole numbers, 0 or more')
        if credit and code != 'referral':
            return _bad('Only referrals can earn course credit')
        on = data.get('is_active') is True
        if on and not points and not credit:
            return _bad('Enter a reward before turning this on')
        if on and not rule.is_active:
            rule.active_since = datetime.utcnow()      # nothing earlier is rewarded
        rule.points, rule.credit_sen, rule.expires_days, rule.is_active = points, credit, days, on
        _audit('rule_changed', None, f'{code}: {"on" if on else "off"}, {points} points'
               + (f', RM {credit / 100:.2f} credit' if credit else '')
               + (f', expires after {days} days' if days else ''))
        db.session.commit()
        return jsonify({'ok': True})

    @app.route('/api/admin/membership/courses/<int:cid>/hours', methods=['PUT'])
    @admin_required
    def api_admin_course_hours(cid):
        course, hours = db.get_or_404(Course, cid), request.get_json().get('hours')
        if hours is not None and (type(hours) not in (int, float) or not 0 < hours <= 1000 or round(hours, 2) != hours):
            return _bad('Enter the hours as a number above 0, or leave it blank')
        course.paid_hours = hours
        # Entries still waiting follow the corrected hours. Approved ones don't change.
        rates = {r.code: r.points for r in RewardRule.query}
        for t in RewardTransaction.query.filter(RewardTransaction.status == 'pending', RewardTransaction.kind.in_(AUTO),
                                                RewardTransaction.source_key.like(f'%:{cid}')):
            t.amount = hour_points(rates[t.kind], hours) or t.amount
        _audit('hours_changed', None, f'{course.title}: {f"{hours:g} hours" if hours else "not set"}')
        db.session.commit()
        return jsonify({'ok': True})

    @app.route('/api/admin/membership/offers', methods=['POST'])
    @app.route('/api/admin/membership/offers/<int:oid>', methods=['PUT'])
    @admin_required
    def api_admin_offer(oid=None):
        values, error = _parse_offer(request.get_json())
        if error:
            return _bad(error)
        o = db.get_or_404(MemberOffer, oid) if oid else MemberOffer()
        for k, v in values.items():
            setattr(o, k, v)
        db.session.add(o)
        _audit('offer_changed' if oid else 'offer_added', None,
               f'{o.title} ({"published" if o.is_published else "draft"}, {o.points_cost} points)')
        db.session.commit()
        return jsonify({'ok': True, 'id': o.id}), 200 if oid else 201

    @app.route('/api/admin/membership/points/decide', methods=['POST'])
    @admin_required
    def api_admin_points_decide():
        data = request.get_json()
        ids, approve = data.get('ids'), data.get('approve')
        if not isinstance(ids, list) or not 0 < len(ids) <= 500 or not all(type(i) is int for i in ids) \
                or type(approve) is not bool:
            return _bad('Select at least one entry')
        rules = {r.code: r for r in RewardRule.query}
        done, skipped = 0, 0
        for tid in sorted(set(ids)):
            t = _locked(RewardTransaction, id=tid, status='pending')
            m = t and _locked(Membership, user_id=t.user_id)      # so two approvals can't both miss a new tier
            if not m or (approve and (m.status != 'active' or not _still_earned(t))):
                skipped += 1
                continue
            t.status = 'approved' if approve else 'rejected'
            t.decided_by, t.decided_at = current_user.id, datetime.utcnow()
            if approve and rules[t.kind].expires_days:
                t.expires_on = _today() + timedelta(days=rules[t.kind].expires_days)
            _audit('points_approved' if approve else 'points_rejected', m.member_id,
                   f'{t.amount} points, {t.kind}: {t.detail}')
            if approve:
                _approved(t.user_id, 'tier', t.amount, t.kind, t.detail, f'tier:{t.source_key}')
                promote(m)
            done += 1
        db.session.commit()
        return jsonify({'done': done, 'skipped': skipped})

    @app.route('/api/admin/membership/points/past', methods=['POST'])
    @admin_required
    def api_admin_points_past():
        """Move past courses the admin picked into Requests, where each still needs approval."""
        keys = request.get_json().get('keys')
        if not isinstance(keys, list) or not keys or not all(isinstance(k, str) for k in keys):
            return _bad('Select at least one entry')
        picked = [e for e in past_earnings() if e[0] in set(keys) and e[3]]
        for key, uid, code, points, course, *_ in picked:
            _propose(key, uid, code, points, course)
        _audit('past_added', None, f'{len(picked)} past entries sent to Requests')
        db.session.commit()
        return jsonify({'done': len(picked)})

    @app.route('/api/admin/membership/tiers', methods=['PUT'])
    @admin_required
    def api_admin_tier_points():
        data, before = request.get_json(), mc.get_tier_points()
        premium, elite = data.get('premium'), data.get('elite')
        if not _is_int(premium, 1, MAX_AMOUNT) or not _is_int(elite, 1, MAX_AMOUNT) or elite <= premium:
            return _bad('Enter whole numbers, with Elite higher than Premium')
        new_off = {c: data[f'{c}_discount'] for c in ('premium', 'elite') if f'{c}_discount' in data}
        if not all(_is_int(p, 0, 100) for p in new_off.values()):
            return _bad('A discount must be a whole number from 0 to 100')
        for code, points in (('premium', premium), ('elite', elite)):
            if points != before[code]:
                db.session.merge(MembershipSetting(key=f'tier_points:{code}', value=str(points)))
                _audit('tier_points_changed', None, f'{dict(mc.TIERS)[code]}: {before[code]} to {points} lifetime points')
        db.session.flush()
        off = mc.get_tier_discounts()
        for code, percent in new_off.items():
            if percent != off[code]:
                db.session.merge(MembershipSetting(key=f'tier_discount:{code}', value=str(percent)))
                _audit('tier_discount_changed', None, f'{dict(mc.TIERS)[code]}: {off[code]}% to {percent}%')
        for m in Membership.query.filter_by(status='active').order_by(Membership.id).with_for_update().all():
            promote(m)
        db.session.commit()
        return jsonify({'ok': True})

    @app.route('/api/admin/membership/students/<int:uid>/ledger', methods=['GET', 'POST'])
    @admin_required
    def api_admin_ledger(uid):
        m = _locked(Membership, user_id=uid)
        if not m:
            return _bad('Not a member', 404)
        if request.method == 'POST':
            data = request.get_json()
            currency, kind, amount = data.get('currency'), data.get('kind'), data.get('amount')
            detail = str(data.get('detail') or '').strip()[:150]
            if currency not in ('points', 'credit', 'tier') or kind not in MANUAL + ('adjust', 'use') \
                    or (kind in MANUAL and currency != 'points') or (kind == 'use' and currency != 'credit'):
                return _bad('Choose what to change')
            if not _is_int(amount, -MAX_AMOUNT, MAX_AMOUNT) or not amount \
                    or (kind in MANUAL and amount < 0) or (kind == 'use' and amount > 0):
                return _bad('Enter a whole number')
            if not detail:
                return _bad('Enter a reason')
            if m.status != 'active' and amount > 0:
                return _bad('This membership is suspended')
            if amount < 0 and balance(uid, currency)[0] + amount < 0:
                return _bad('That is more than the member’s balance', 409)
            rule = db.session.get(RewardRule, kind) if kind in MANUAL else None
            _approved(uid, currency, amount, kind, detail,
                      source_key=f'{kind}:{uid}:{_norm(detail)}' if rule else None,
                      expires_days=rule.expires_days if rule else 0)
            if currency == 'tier':
                promote(m)
            shown = f'{amount:+d} {"lifetime " if currency == "tier" else ""}points' if currency != 'credit' else f'{"+" if amount > 0 else "-"}RM {abs(amount) / 100:.2f} credit'
            _audit('balance_changed', m.member_id, f'{shown}, {kind}: {detail}')
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                return _bad('This member was already rewarded for that', 409)
        rows = RewardTransaction.query.filter_by(user_id=uid).order_by(RewardTransaction.id.desc()).limit(100)
        return jsonify({'name': m.user.name, 'points': balance(uid, 'points')[0], 'credit': balance(uid, 'credit')[0],
                        'tier': balance(uid, 'tier')[0], 'history': [_entry_dict(t) for t in rows]})

    @app.route('/api/admin/membership/referrals/<int:rid>', methods=['POST'])
    @admin_required
    def api_admin_referral(rid):
        data = request.get_json()
        r = _locked(Referral, id=rid, status='pending')
        if not r:
            return _bad('This referral has already been handled', 409)
        m = Membership.query.filter_by(user_id=r.referrer_id).first()
        r.decided_by, r.decided_at = current_user.id, datetime.utcnow()
        if data.get('approve') is not True:
            r.status = 'rejected'
            _audit('referral_rejected', m and m.member_id, f'Referral {r.id}')
            db.session.commit()
            return jsonify({'ok': True})
        check, rule = referral_check(r), db.session.get(RewardRule, 'referral')
        error = None
        if not m or m.status != 'active':
            error = 'The referring member is not active'
        elif not rule.is_active:
            error = 'Set the referral reward and turn it on first'
        elif check != 'ready' and not (check == 'same_phone' and data.get('confirm_flagged') is True):
            error = 'This referral can’t be approved yet'
        if error:
            db.session.rollback()
            return jsonify({'error': error, 'check': check}), 409
        r.status, r.referred_user_id = 'approved', r.registration.user_id
        for currency, amount in (('points', rule.points), ('credit', rule.credit_sen)):
            if amount:
                _approved(r.referrer_id, currency, amount, 'referral', '', f'referral:{r.id}:{currency}',
                          rule.expires_days)
        _audit('referral_approved', m.member_id, f'Referral {r.id}: {rule.points} points, RM {rule.credit_sen / 100:.2f} credit'
               + (', same phone confirmed' if check == 'same_phone' else ''))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return _bad('This new student was already rewarded', 409)
        return jsonify({'ok': True})

    @app.route('/api/admin/membership/claims/<int:rid>', methods=['POST'])
    @admin_required
    def api_admin_claim(rid):
        action = request.get_json().get('action')
        r = _locked(Redemption, id=rid)
        if not r:
            return _bad('Not found', 404)
        m = Membership.query.filter_by(user_id=r.user_id).first()
        allowed = {'approve': ('requested',), 'reject': ('requested', 'approved'), 'use': ('approved',)}
        if action not in allowed:
            return _bad('Unknown action')
        error = None
        if r.status not in allowed[action]:
            error = 'This request has already been handled'
        elif action != 'reject' and (not m or m.status != 'active'):
            error = 'This membership is not active'
        elif action == 'use' and r.expires_on < _today():
            error = 'This voucher has expired'
        run = _locked(WorkshopRun, id=r.run_id) if action == 'approve' and r.run_id and not error else None
        if action == 'approve' and r.run_id and not error:
            if not run or run.start_datetime <= _now():
                error = 'This session has already started or was removed. Reject the claim to return the points.'
            elif WorkshopAttendee.query.filter_by(run_id=run.id, client_id=r.user_id).first():
                error = 'This member already has a place in that session. Reject the claim to return the points.'
            elif run.capacity and len(run.attendees) >= run.capacity:
                error = 'That session is full. Reject the claim to return the points.'
        if error:
            db.session.rollback()
            return _bad(error, 409)
        if action == 'approve':
            r.status, r.decided_at = 'approved', datetime.utcnow()
            r.voucher_code = f'CC-{_code(4)}-{_code(4)}'
            r.expires_on = _today() + timedelta(days=r.offer.voucher_days)
            if run:
                r.expires_on = run.start_datetime.date()
                db.session.add(WorkshopAttendee(run_id=run.id, client_id=r.user_id, payment_status='paid',
                                                payment_amount=0, payment_method=BY_POINTS, paid_at=datetime.utcnow()))
        elif action == 'use':
            r.status, r.used_at = 'used', datetime.utcnow()
        else:
            _give_back(r, 'rejected')
        _audit({'approve': 'claim_approved', 'use': 'voucher_used', 'reject': 'claim_rejected'}[action],
               m and m.member_id, r.title)
        db.session.commit()
        return jsonify(_redemption_dict(r))

    @app.route('/api/admin/membership/seat-rewards')
    @admin_required
    def api_admin_seat_rewards():
        return jsonify([{'id': o.id, 'title': o.title, 'is_published': o.is_published}
                        for o in MemberOffer.query.filter_by(needs_session=True).order_by(MemberOffer.id)])

    @app.route('/api/admin/membership/students/<int:uid>/benefits')
    @admin_required
    def api_admin_course_benefits(uid):
        return jsonify(course_benefits(uid))

    @app.route('/api/admin/membership/voucher')
    @admin_required
    def api_admin_voucher():
        code = re.sub(r'[^0-9A-Z]', '', request.args.get('code', '').upper())
        code = f'{code[:2]}-{code[2:6]}-{code[6:]}'
        r = Redemption.query.filter_by(voucher_code=code).first()
        if not r:
            return _bad('No voucher has that code', 404)
        m = Membership.query.filter_by(user_id=r.user_id).first()
        return jsonify({**_redemption_dict(r),
                        'name': r.user.name, 'member_id': m.member_id if m else ''})
