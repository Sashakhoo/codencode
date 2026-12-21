"""
Member Club phase 3: analytics for admins
=========================================
Counted from the live records each time the page opens. Nothing is stored.
"""

from collections import Counter
from datetime import datetime, timedelta

from flask import jsonify
from sqlalchemy import func
from sqlalchemy.orm import joinedload

import membership as mc
import priority
from membership_rewards import _today
from models import db, to_myt, Attendance, Membership, PortfolioProject, Redemption, Referral

QUIET_DAYS = 30
RATE_DAYS = 90
MONTHS = 12
MAX_QUIET = 100


def _by_status(model):
    return dict(db.session.query(model.status, func.count()).group_by(model.status).all())


def _last_months(today):
    y, m, out = today.year, today.month, []
    for _ in range(MONTHS):
        out.append(f'{y}-{m:02d}')
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out[::-1]


def build():
    now = datetime.utcnow()
    members = Membership.query.options(joinedload(Membership.user), joinedload(Membership.tier)).all()
    active = [m for m in members if m.status == 'active' and m.user.is_active is not False]
    ids = {m.user_id for m in active}

    marks, last_class = Counter(), {}
    for a in Attendance.query.filter(Attendance.recorded_at >= now - timedelta(days=RATE_DAYS)):
        if a.student_id not in ids:
            continue
        marks[a.status] += 1
        if a.status in ('present', 'late'):
            last_class[a.student_id] = max(a.recorded_at, last_class.get(a.student_id, a.recorded_at))

    since = now - timedelta(days=QUIET_DAYS)
    logged_in = {m.user_id for m in active if m.user.last_login and m.user.last_login >= since}
    seen = logged_in | {uid for uid, on in last_class.items() if on >= since}
    # A new member gets the same number of days before counting as quiet.
    quiet = sorted((m for m in active if m.user_id not in seen and m.joined_on < _today() - timedelta(days=QUIET_DAYS)),
                   key=lambda m: (m.user.last_login or datetime.min, m.member_number))

    joined = Counter(m.joined_on.strftime('%Y-%m') for m in members)
    tiers = Counter(m.tier.code for m in active)
    signups = Counter(s.by_member for s in priority.live_signups())
    makers = {uid for (uid,) in db.session.query(PortfolioProject.user_id).distinct()} & ids
    return {
        'members': {'active': len(active), 'inactive': len(members) - len(active),
                    'founding': sum(1 for m in active if m.is_founding)},
        'logged_in': len(logged_in), 'quiet_days': QUIET_DAYS,
        'attendance': {'days': RATE_DAYS, 'attended': marks['present'] + marks['late'], 'marked': sum(marks.values())},
        'joined': [{'month': k, 'n': joined[k]} for k in _last_months(_today())],
        'tiers': [{'name': name, 'n': tiers[code]} for code, name in mc.TIERS],
        'referrals': _by_status(Referral), 'claims': _by_status(Redemption),
        'projects': _by_status(PortfolioProject), 'makers': len(makers),
        'signups': {'members': signups[True], 'public': signups[False]},
        'quiet_total': len(quiet),
        'quiet': [{'name': m.user.name, 'member_id': m.member_id, 'phone': m.user.phone or '',
                   'last_login': to_myt(m.user.last_login).strftime('%Y-%m-%d') if m.user.last_login else ''}
                  for m in quiet[:MAX_QUIET]],
    }


def init_app(app, admin_required):

    @app.route('/api/admin/membership/analytics')
    @admin_required
    def api_admin_membership_analytics():
        return jsonify(build())
