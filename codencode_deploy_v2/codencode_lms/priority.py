"""
Member Club phase 3: priority registration
==========================================
An admin lists an upcoming intake with two dates: when members can sign up and
when everyone can. Members use the LMS; the public uses the form portal. Every
sign-up becomes a normal registration, approved the usual way.
"""

from datetime import datetime

from flask import jsonify, request
from flask_login import current_user

import membership as mc
import standards
from membership_rewards import _is_int, _locked, _today
from models import db, Intake, IntakeSignup, Membership, Registration


class Closed(ValueError):
    """The message is shown to the person signing up."""


def live_signups():
    """Sign-ups that hold a place. Cancelling the registration frees it."""
    return IntakeSignup.query.join(Registration).filter(Registration.status != 'cancelled')


def _counts():
    out = {}
    for s in live_signups():
        n = out.setdefault(s.intake_id, {'members': 0, 'public': 0})
        n['members' if s.by_member else 'public'] += 1
    return out


def _is_public(i):
    return i.public_from <= _today()


def _over(i):
    return not i.is_published or i.starts_on < _today()


def _full(i, taken):
    return i.seats is not None and taken >= i.seats


def _state(i, m, taken, joined):
    """What a member sees: registered, tier, not_started, full or open."""
    if joined:
        return 'registered'
    if not _is_public(i):
        if i.tiers and m.tier.code not in i.tiers.split(','):
            return 'tier'
        if i.member_from > _today():
            return 'not_started'
    return 'full' if _full(i, taken) else 'open'


def delete_for_user(user_id):
    """The registration stays, so the place stays taken."""
    IntakeSignup.query.filter_by(user_id=user_id).update({'user_id': None}, synchronize_session=False)


def _reserve(i, reg, user_id=None):
    """The caller holds the lock on the intake, and commits."""
    reg.course = i.course
    reg.timing = f'Intake {i.starts_on:%d %b %Y}' + (f', {i.details}' if i.details else '')
    db.session.add(reg)
    db.session.flush()
    db.session.add(IntakeSignup(intake_id=i.id, registration_id=reg.id, user_id=user_id,
                                by_member=user_id is not None))


def reserve_public(choice, reg):
    """For the form portal, where the chosen course is 'intake:5'. Does not commit."""
    raw = choice.partition(':')[2]
    i = _locked(Intake, id=int(raw)) if raw.isascii() and raw.isdigit() and len(raw) < 10 else None
    problem = None
    if not i or _over(i) or not _is_public(i):
        problem = 'This intake is not open for registration.'
    elif _full(i, live_signups().filter(IntakeSignup.intake_id == i.id).count()):
        problem = 'This intake is full.'
    if problem:
        db.session.rollback()
        raise Closed(problem)
    _reserve(i, reg)


def _intake_dict(i):
    return {'id': i.id, 'course': i.course, 'details': i.details or '', 'starts_on': i.starts_on.isoformat(),
            'member_from': i.member_from.isoformat(), 'public_from': i.public_from.isoformat()}


def _parse(data):
    """Returns (fields, error)."""
    course = str(data.get('course') or '')
    if course not in {c['name'] for c in standards.COURSES}:
        return None, 'Choose a course'
    try:
        dates = {k: datetime.strptime(str(data.get(k) or ''), '%Y-%m-%d').date()
                 for k in ('member_from', 'public_from', 'starts_on')}
    except ValueError:
        return None, 'Enter all three dates'
    if not dates['member_from'] <= dates['public_from'] <= dates['starts_on']:
        return None, 'The dates must run in order: members, everyone, then the first class'
    details = ' '.join(str(data.get('details') or '').split())
    if len(details) > 120:
        return None, 'Keep the class details under 120 characters'
    seats = data.get('seats')
    if seats is not None and not _is_int(seats, 1, 1000):
        return None, 'Places must be between 1 and 1000'
    known, tiers = [code for code, _ in mc.TIERS], data.get('tiers')
    if not isinstance(tiers, list) or not tiers or any(t not in known for t in tiers):
        return None, 'Tick at least one tier'
    if type(data.get('is_published')) is not bool:
        return None, 'is_published must be true or false'
    return {'course': course, 'details': details, 'seats': seats, 'is_published': data['is_published'],
            'tiers': '' if set(tiers) == set(known) else ','.join(t for t in known if t in tiers), **dates}, None


def init_app(app, student_required, admin_required, finish_registration):

    def current_member():
        s = mc.get_settings()
        if not (s['enabled'] and s['priority_open']):
            return None
        return Membership.query.filter_by(user_id=current_user.id, status='active').first()

    def upcoming():
        return [i for i in Intake.query.filter_by(is_published=True).order_by(Intake.starts_on, Intake.id)
                if not _over(i)]

    @app.route('/api/public/intakes')
    def api_public_intakes():
        counts = _counts()
        return jsonify([{k: v for k, v in _intake_dict(i).items() if k in ('id', 'course', 'details', 'starts_on')}
                        for i in upcoming() if _is_public(i) and not _full(i, sum(counts.get(i.id, {}).values()))])

    @app.route('/api/membership/intakes')
    @student_required
    def api_member_intakes():
        m = current_member()
        out = {'open': bool(m)}
        if m:
            counts, names, out['intakes'] = _counts(), dict(mc.TIERS), []
            mine = {s.intake_id for s in live_signups().filter(IntakeSignup.user_id == m.user_id)}
            for i in upcoming():
                taken = sum(counts.get(i.id, {}).values())
                out['intakes'].append({
                    **_intake_dict(i), 'tiers': [names[t] for t in i.tiers.split(',') if t],
                    'left': None if i.seats is None else max(0, i.seats - taken),
                    'state': _state(i, m, taken, i.id in mine)})
        resp = jsonify(out)
        resp.headers['Cache-Control'] = 'no-store'
        return resp

    @app.route('/api/membership/intakes/<int:iid>/register', methods=['POST'])
    @student_required
    def api_member_register(iid):
        m = current_member()
        # Sign-ups for one intake queue up here, so the last place goes once.
        i = _locked(Intake, id=iid) if m else None
        if not i or _over(i):
            db.session.rollback()
            return mc._bad('This intake is no longer available', 404)
        held = live_signups().filter(IntakeSignup.intake_id == i.id)
        now = _state(i, m, held.count(), held.filter(IntakeSignup.user_id == m.user_id).first() is not None)
        if now != 'open':
            db.session.rollback()
            return jsonify({'error': 'You can’t register for this intake right now', 'state': now}), 409
        phone = standards.normalize_phone(m.user.phone)
        if not phone:
            db.session.rollback()
            return mc._bad('We don’t have your phone number. Please WhatsApp us to register.')
        reg = Registration(full_name=m.user.name, whatsapp=phone, email=m.user.email, source='member')
        _reserve(i, reg, m.user_id)
        finish_registration(reg)
        return jsonify({'ok': True}), 201

    # ── Admin ──
    @app.route('/api/admin/membership/intakes')
    @admin_required
    def api_admin_intakes():
        counts, tiers = _counts(), [{'code': c, 'name': n} for c, n in mc.TIERS]
        return jsonify({
            'intakes': [{**_intake_dict(i), 'seats': i.seats, 'is_published': i.is_published,
                         'tiers': [t for t in i.tiers.split(',') if t], 'over': i.starts_on < _today(),
                         **counts.get(i.id, {'members': 0, 'public': 0})}
                        for i in Intake.query.order_by(Intake.starts_on.desc(), Intake.id.desc())],
            'courses': [c['name'] for c in standards.COURSES], 'tiers': tiers})

    @app.route('/api/admin/membership/intakes', methods=['POST'])
    @app.route('/api/admin/membership/intakes/<int:iid>', methods=['PUT'])
    @admin_required
    def api_admin_intake_save(iid=None):
        fields, error = _parse(request.get_json(silent=True) or {})
        if error:
            return mc._bad(error)
        i = db.get_or_404(Intake, iid) if iid else Intake()
        for k, v in fields.items():
            setattr(i, k, v)
        db.session.add(i)
        mc._audit('intake_changed' if iid else 'intake_added', None, f'{i.course}, {i.starts_on}')
        db.session.commit()
        return jsonify({'id': i.id}), 200 if iid else 201
