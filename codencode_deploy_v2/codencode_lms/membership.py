"""
The Seasons Member Club (Symphony Member Experience)
====================================================
Membership cards, QR checks and lesson balances on top of the existing LMS
users, enrolments, attendance and certificates. Nothing here copies that data.

app.py calls init_app() to add the routes and ensure_defaults() after the
tables exist. The whole feature stays hidden from students and the public
portal until an admin switches it on (setting 'enabled').
"""

import csv
import io
import os
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime

from flask import Response, current_app, jsonify, render_template, request, send_file, send_from_directory
from flask_login import current_user
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, selectinload

from models import (db, to_myt, User, Course, Enrollment, Attendance, Certificate,
                    Membership, MembershipCard, MembershipTier, MembershipSetting,
                    MembershipAuditLog, LessonReconciliation, Registration)
from standards import is_foon_yew, normalize_phone

# enabled:            show Member Club to students and on the public portal
# require_paid:       only students with a paid enrolment can be proposed
# missed_uses_lesson: a lesson marked absent also comes off the remaining count
# auto_issue:         approving a registration also issues a card on the first tier
# *_open:             open that page; until then members see "Opening soon"
BOOL_SETTINGS = {'enabled': False, 'require_paid': False, 'missed_uses_lesson': False,
                 'auto_issue': True, 'rewards_open': False, 'referrals_open': False, 'privileges_open': False,
                 'portfolio_open': False, 'priority_open': False, 'parent_access': False}
_LAST_NUMBER = 'last_member_number'

# Lowest to highest. New members start on the first one.
TIERS = (('classic', 'Classic'), ('premium', 'Premium'), ('elite', 'Elite'))
# Lifetime points that reach each tier until an admin changes them in Settings.
TIER_POINTS = {'classic': 0, 'premium': 2800, 'elite': 5600}
# Percent off a course fee. A higher tier's discount replaces the lower one.
TIER_DISCOUNT = {'classic': 0, 'premium': 5, 'elite': 10}
# Printed card: lighter corner, darker corner. Keep in step with membership.css.
CARD_COLOURS = {'classic': ('#0F4530', '#041C13'), 'premium': ('#1D3557', '#0E1B2E'),
                'elite': ('#262626', '#0D0D0D')}
CARD_GOLD = '#D4BC89'
_MAX_ISSUE = 500


# ── Settings, audit, numbering ────────────────
def ensure_defaults():
    """Idempotent, and safe when two workers start together."""
    rows = [MembershipSetting(key=k, value='1' if v else '0') for k, v in BOOL_SETTINGS.items()]
    rows.append(MembershipSetting(key=_LAST_NUMBER, value='0'))
    for row in rows:
        if db.session.get(MembershipSetting, row.key) is None:
            db.session.add(row)
            _commit_ignoring_duplicate()
    for code, name in TIERS:
        if MembershipTier.query.filter_by(code=code).first() is None:
            db.session.add(MembershipTier(code=code, name=name))
            _commit_ignoring_duplicate()


def _commit_ignoring_duplicate():
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()


def get_settings():
    stored = {s.key: s.value for s in MembershipSetting.query.all()}
    return {k: (stored[k] == '1' if k in stored else default) for k, default in BOOL_SETTINGS.items()}


def _by_tier(name, defaults):
    stored = {s.key: s.value for s in MembershipSetting.query.filter(MembershipSetting.key.startswith(name + ':'))}
    return {code: int(stored.get(f'{name}:{code}', default)) for code, default in defaults.items()}


def get_tier_points():
    return _by_tier('tier_points', TIER_POINTS)


def get_tier_discounts():
    return _by_tier('tier_discount', TIER_DISCOUNT)


def is_enabled():
    return get_settings()['enabled']


def _audit(action, member_id=None, detail=''):
    db.session.add(MembershipAuditLog(actor_id=current_user.id, actor_name=current_user.name,
                                      member_id=member_id, action=action, detail=detail[:400]))


def _default_tier():
    return MembershipTier.query.filter_by(code=TIERS[0][0]).one()


def delete_for_user(user_id):
    """Called before a student account is deleted. The audit trail is kept; it
    holds only the member ID."""
    m = Membership.query.filter_by(user_id=user_id).first()
    if m:
        _audit('member_deleted', m.member_id, 'Student account deleted')
        db.session.delete(m)
    LessonReconciliation.query.filter_by(student_id=user_id).delete()
    db.session.flush()


# ── Eligibility ───────────────────────────────
def _digits(phone):
    """Malaysian numbers compared without +60 / leading 0 differences."""
    d = re.sub(r'\D', '', phone or '')
    return re.sub(r'^(60|0)', '', d)


def _norm(value):
    return re.sub(r'\s+', ' ', (value or '').strip().lower())


def _foon_yew_students(by_student):
    """Students who only study through Foon Yew Evening School, by their class or
    the sign-up form's tick box. Anyone also taking another course is left out."""
    signups = defaultdict(int)
    for user_id, course in db.session.query(Registration.user_id, Registration.course).filter(Registration.user_id.isnot(None)):
        signups[user_id] += is_foon_yew(course)
    return {u.id for u, enrs in by_student.items()
            if len(enrs) <= max(signups[u.id], sum(1 for e in enrs if e.cohort and is_foon_yew(e.cohort.name)))}


def build_candidates():
    """Every enrolled student with a verdict:
    member | ready | missing | duplicate | review | not_paid."""
    require_paid = get_settings()['require_paid']
    enrollments = (Enrollment.query.options(joinedload(Enrollment.course), joinedload(Enrollment.student),
                                            joinedload(Enrollment.cohort)).all())
    by_student = defaultdict(list)
    for e in enrollments:
        if e.student and e.student.role == 'student' and e.payment_status != 'cancelled':
            by_student[e.student].append(e)
    members = {m.user_id: m for m in Membership.query.all()}
    foon_yew = _foon_yew_students(by_student)

    names, ics, phones = defaultdict(set), defaultdict(set), defaultdict(set)
    for u in by_student:
        names[_norm(u.name)].add(u.id)
        ic = re.sub(r'\W', '', u.ic_number or '').lower()
        if ic:
            ics[ic].add(u.id)
        if _digits(u.phone):
            phones[_digits(u.phone)].add(u.id)

    out = []
    for u, enrs in by_student.items():
        ic = re.sub(r'\W', '', u.ic_number or '').lower()
        missing = [f for f, v in (('name', u.name), ('email', u.email), ('phone', u.phone))
                   if not (v or '').strip()]
        m = members.get(u.id)
        reasons = []
        if m:
            verdict = 'member'
        elif u.is_active is False:
            verdict, reasons = 'review', ['inactive']
        elif require_paid and not any(e.payment_status == 'paid' for e in enrs):
            verdict = 'not_paid'
        elif u.id in foon_yew:
            # No card by default. An admin can still choose to issue one.
            verdict, reasons = 'review', ['foon_yew', *missing]
        elif missing:
            verdict, reasons = 'missing', missing
        elif len(names[_norm(u.name)]) > 1 or (ic and len(ics[ic]) > 1):
            verdict = 'duplicate'
        elif len(phones[_digits(u.phone)]) > 1:
            # Usually siblings on a parent's number, so a person decides.
            verdict, reasons = 'review', ['shared_phone']
        else:
            verdict = 'ready'
        out.append({
            'student_id': u.id, 'name': u.name, 'email': u.email, 'phone': u.phone or '',
            'courses': [e.course.title for e in enrs if e.course],
            'verdict': verdict, 'reasons': reasons,
            'member_id': m.member_id if m else None,
            '_first': min((e.enrolled_at for e in enrs if e.enrolled_at), default=datetime.max),
        })
    out.sort(key=lambda r: (r['_first'], r['student_id']))
    last = db.session.get(MembershipSetting, _LAST_NUMBER)
    n = int(last.value) if last else 0
    for r in out:
        r.pop('_first')
        if r['verdict'] == 'ready':
            n += 1
            r['proposed_id'] = f'CCA{n:04d}'
    return out


def issue_memberships(student_ids, tier, founding=False, confirm_flagged=False):
    """Create memberships for the given students, skipping anyone who already has
    one. Commits once, so a failure issues nothing. Numbers are never reused."""
    # Locking this row makes concurrent issues queue up (Postgres). On SQLite
    # writes are already serialised, and the unique columns back both up.
    counter = (MembershipSetting.query.filter_by(key=_LAST_NUMBER)
               .populate_existing().with_for_update().one())
    number = int(counter.value)
    info = {c['student_id']: c for c in build_candidates()}
    today = to_myt(datetime.utcnow()).date()
    issued, skipped = [], []
    for c in info.values():          # enrolment order, the same order as the preview
        if c['student_id'] not in student_ids:
            continue
        allowed = c['verdict'] == 'ready' or (
            confirm_flagged and c['verdict'] in ('duplicate', 'review') and c['reasons'] in ([], ['shared_phone'], ['foon_yew']))
        if not allowed:
            skipped.append({'student_id': c['student_id'], 'name': c['name'],
                            'verdict': 'foon_yew' if 'foon_yew' in c['reasons'] else c['verdict']})
            continue
        number += 1
        m = Membership(user_id=c['student_id'], member_number=number, status='active',
                       tier_id=tier.id, is_founding=founding, joined_on=today, issued_by=current_user.id)
        m.cards.append(MembershipCard(version=1, token=secrets.token_urlsafe(16)))
        db.session.add(m)
        _audit('issued', m.member_id, ', '.join(filter(None, (
            tier.name, 'Founding Member' if founding else '',
            'confirmed after a flag' if c['verdict'] != 'ready' else ''))))
        issued.append({'student_id': c['student_id'], 'name': c['name'], 'member_id': m.member_id})
    skipped += [{'student_id': s, 'name': '', 'verdict': 'not_enrolled'} for s in student_ids if s not in info]
    counter.value = str(number)
    db.session.commit()
    return issued, skipped


def issue_on_approval(user):
    """Called once an approved registration is saved. Issues a card, or says why
    not: possible duplicates and the like wait for an admin. A problem here must
    never undo the enrolment. Returns {'member_id', 'issued', 'held'} or None."""
    settings = get_settings()
    if not (settings['enabled'] and settings['auto_issue']):
        return None
    user_id = user.id
    try:
        m = Membership.query.filter_by(user_id=user_id).first()
        if m:
            return {'member_id': m.member_id, 'issued': False, 'held': None}
        if not normalize_phone(user.phone):
            return {'member_id': None, 'issued': False, 'held': 'missing'}
        issued, skipped = issue_memberships({user_id}, _default_tier())
        if issued:
            return {'member_id': issued[0]['member_id'], 'issued': True, 'held': None}
        return {'member_id': None, 'issued': False, 'held': skipped[0]['verdict']}
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Automatic member card failed for user %s', user_id)
        return {'member_id': None, 'issued': False, 'held': 'error'}


def swap_numbers(a, b):
    """Exchange two members' numbers. QR codes are unaffected: they carry a
    random token, not the number. Commits once, so it is all or nothing."""
    na, nb = a.member_number, b.member_number
    a.member_number = -na            # numbers are unique, so park one first
    db.session.flush()
    b.member_number = na
    db.session.flush()
    a.member_number = nb
    for m, old in ((a, na), (b, nb)):
        db.session.add(MembershipAuditLog(actor_name='Server command', member_id=m.member_id,
                                          action='number_changed', detail=f'CCA{old:04d} to {m.member_id}'))
    db.session.commit()


# ── Lessons ───────────────────────────────────
def lesson_summary(student_id):
    """Lesson balances from attendance actually recorded. The course's current
    session, video views and homework are deliberately not used. A lesson with
    no attendance record (for example a cancelled class) uses nothing."""
    missed_counts = get_settings()['missed_uses_lesson']
    enrollments = (Enrollment.query.options(joinedload(Enrollment.course))
                   .filter_by(student_id=student_id).order_by(Enrollment.enrolled_at).all())
    marks = defaultdict(dict)        # one row per lesson: unique (student, course, session)
    for a in Attendance.query.filter_by(student_id=student_id):
        marks[a.course_id][a.session] = a.status
    recon = {}
    for r in LessonReconciliation.query.filter_by(student_id=student_id).order_by(LessonReconciliation.id):
        recon[r.course_id] = r
    out = []
    for e in enrollments:
        c = e.course
        if not c or e.payment_status == 'cancelled':
            continue
        total, r = c.total_sessions or 0, recon.get(c.id)
        through = min(r.through_session, total) if r else 0
        done = min(r.completed_count, through) if r else 0
        missed = through - done
        counted = {s: st for s, st in marks[c.id].items() if through < s <= total}
        done += sum(1 for st in counted.values() if st in ('present', 'late'))
        missed += sum(1 for st in counted.values() if st == 'absent')
        out.append({
            'course_id': c.id, 'title': c.title, 'total': total,
            'completed': done, 'missed': missed,
            'remaining': max(0, total - done - (missed if missed_counts else 0)),
            'recorded': bool(r or counted),
            'recent': [{'session': s, 'status': counted[s]} for s in sorted(counted, reverse=True)[:4]],
            'reconciled_through': through,
        })
    return out


# ── QR ────────────────────────────────────────
def _public_base():
    """Cards must open the LMS host even if requested through form.codencode.my."""
    configured = os.environ.get('PUBLIC_LMS_URL', '').strip().rstrip('/')
    if configured:
        return configured
    host = request.host.split(':')[0].lower()
    if host in ('localhost', '127.0.0.1'):
        return request.host_url.rstrip('/')
    return 'https://learn.codencode.my'


def _qr_matrix(token):
    import qrcode
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=0)
    qr.add_data(f'{_public_base()}/membership/verify/{token}')
    qr.make(fit=True)
    return qr.get_matrix()


def _qr_path(token):
    m = _qr_matrix(token)
    return {'size': len(m), 'path': ''.join(f'M{x} {y}h1v1h-1z' for y, row in enumerate(m)
                                            for x, on in enumerate(row) if on)}


# Light per-address limit on the public page. The 128-bit random token is the real
# protection; this only slows scripts down. Kept per worker, in memory.
_hits, _hits_lock = defaultdict(deque), threading.Lock()


def _rate_limited(limit=60, window=60):
    ip = request.headers.get('X-Forwarded-For', request.remote_addr or '').split(',')[0].strip()
    now = time.monotonic()
    with _hits_lock:
        if len(_hits) > 5000:
            _hits.clear()
        q = _hits[ip]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return True
        q.append(now)
    return False


# ── Printable card ────────────────────────────
def _card_pdf(m, static_folder):
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas as pdf_canvas

    for name, f in (('McScript', 'Allura-Regular.ttf'), ('McSerif', 'LibreBaskerville.ttf'),
                    ('McSans', 'Poppins-Regular.ttf')):
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, os.path.join(static_folder, 'fonts', f)))

    buf = io.BytesIO()
    c = pdf_canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f'Codencode Academy Member Club {m.member_id}')
    W, H = 81 * mm, 54 * mm            # fits a standard card wallet
    gold = HexColor(CARD_GOLD)
    light, dark = (HexColor(h) for h in CARD_COLOURS[m.tier.code])

    def text(s, x, y, size, font='McSans', align='left', spacing=0):
        """x, y in card percent from the top left; size in percent of card width."""
        size = size * W / 100
        sp = spacing * size
        width = pdfmetrics.stringWidth(s, font, size) + sp * (len(s) - 1)
        px = x * W / 100 - (width if align == 'right' else width / 2 if align == 'center' else 0)
        t = c.beginText(px, H - y * H / 100)
        t.setFont(font, size)
        t.setCharSpace(sp)
        t.textOut(s)
        c.drawText(t)

    def face(x0):
        c.saveState()
        c.translate(x0, A4[1] - 25 * mm - H)
        clip = c.beginPath()
        clip.roundRect(0, 0, W, H, 4 * mm)
        c.clipPath(clip, stroke=0, fill=0)
        c.linearGradient(0, H, W * .7, 0, (light, dark), extend=True)
        c.setFillColor(gold)
        c.setStrokeColor(gold)

    left = (A4[0] - 2 * W - 6 * mm) / 2
    face(left)
    for i, s in enumerate(('THE', 'SEASONS', 'MEMBER CLUB')):
        text(s, 7, 13 + i * 5.2, 2.3, spacing=.14)
    text('ESTD 2026', 93, 13, 2.3, align='right', spacing=.12)
    text('Codencode', 58, 36, 19, 'McScript', 'center')
    text('Academy', 50, 59, 14.4, 'McSerif', 'center', -.035)
    text('MEMBER CLUB', 50, 76.5, 3.2, align='center', spacing=.3)
    c.setLineWidth(.4)
    for a, b in ((15, 29), (71, 85)):
        c.line(a * W / 100, H * .247, b * W / 100, H * .247)
    name = m.user.name
    name_font = 'McSans'
    if any(ord(ch) > 0x24F for ch in name):       # Chinese names need a CJK font
        name_font = 'STSong-Light'
        if name_font not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(UnicodeCIDFont(name_font))
    size = 3.0
    while size > 1.6 and pdfmetrics.stringWidth(name, name_font, size * W / 100) > W * .55:
        size -= .1
    text(name, 7, 92, size, name_font)
    if m.is_founding:
        text('FOUNDING MEMBER', 7, 86, 2.2, spacing=.14)
    text(m.tier.name.upper(), 93, 86, 2.2, align='right', spacing=.14)
    text(f'Member since {m.joined_on:%b %Y}', 93, 92, 2.3, align='right')
    c.restoreState()

    face(left + W + 6 * mm)
    text('CODENCODE ACADEMY', 7, 14, 3.4, 'McSerif', spacing=.1)
    text('MEMBER CLUB', 7, 20, 2.2, spacing=.14)
    text('Symphony', 50, 31.5, 11, 'McScript', 'center')
    text('MEMBER EXPERIENCE', 50, 44, 2.3, align='center', spacing=.34)
    c.setLineWidth(.25)
    for i, (a, b) in enumerate((('Exclusive', 'Courses'), ('Member', 'Rewards'),
                                ('Priority', 'Registration'), ('Special', 'Privileges'))):
        cx = 5 + 22.5 * (i + .5)
        text(a, cx, 53, 2.2, align='center')
        text(b, cx, 58, 2.2, align='center')
        if i:
            c.line((5 + 22.5 * i) * W / 100, H * .52, (5 + 22.5 * i) * W / 100, H * .40)
    c.setLineWidth(.5)
    c.roundRect(.07 * W, .07 * H, .86 * W, .27 * H, 1.5 * mm, stroke=1, fill=0)
    text('MEMBER ID', 10, 76, 2.2, spacing=.14)
    text(m.member_id, 10, 87, 6, 'McSerif', spacing=.06)
    q, pad = .25 * H, .011 * W
    qx, qy = .92 * W - q, .08 * H
    c.setFillColor(HexColor('#FFFFFF'))
    c.roundRect(qx, qy, q, q, .6 * mm, stroke=0, fill=1)
    matrix = _qr_matrix(m.active_card.token)
    cell = (q - 2 * pad) / len(matrix)
    path = c.beginPath()
    for y, row in enumerate(matrix):
        for x, on in enumerate(row):
            if on:
                path.rect(qx + pad + x * cell, qy + q - pad - (y + 1) * cell, cell, cell)
    c.setFillColor(HexColor('#0D0D0D'))
    c.drawPath(path, stroke=0, fill=1)
    c.restoreState()
    c.showPage()
    c.save()
    buf.seek(0)
    return buf


# ── Routes ────────────────────────────────────
def _member_dict(m):
    return {'member_id': m.member_id, 'status': m.status, 'tier': m.tier.name, 'tier_code': m.tier.code,
            'founding': m.is_founding, 'since': m.joined_on.strftime('%Y-%m')}


def _bad(message, code=400):
    return jsonify({'error': message}), code


def init_app(app, student_required, admin_required, csv_safe):

    @app.route('/membership')
    @app.route('/membership/<any(card, rewards, referrals, portfolio, events, privileges, priority):page>')
    def serve_membership(page=None):
        # Same page as the LMS: it shows its normal login if needed, then
        # membership.js opens the screen that matches this address.
        return send_from_directory('templates', 'lms.html')

    @app.route('/api/public/member-club')
    def api_member_club_public():
        return jsonify({'enabled': is_enabled()})

    @app.route('/membership/verify/<token>')
    def verify_membership_public(token):
        """Public. Says only whether the card is valid: no name, no course, no
        full member ID."""
        if _rate_limited():
            return Response('Too many checks. Please wait a minute and try again.', 429)
        card = MembershipCard.query.filter_by(token=token).first() if len(token) <= 64 else None
        masked = ''
        if not card:
            state = 'unknown'
        elif card.revoked_at:
            state = 'replaced'
        elif card.membership.status != 'active' or card.membership.user.is_active is False:
            state = 'inactive'
        else:
            state = 'valid'
            mid = card.membership.member_id
            masked = mid[:3] + '•' * (len(mid) - 5) + mid[-2:]
        resp = app.make_response(render_template('membership_verify.html', state=state, masked=masked))
        resp.status_code = 404 if state == 'unknown' else 200
        resp.headers['Cache-Control'] = 'no-store'
        resp.headers['Referrer-Policy'] = 'no-referrer'
        resp.headers['X-Robots-Tag'] = 'noindex, nofollow'
        return resp

    # ── Student ──
    @app.route('/api/membership/me')
    @student_required
    def api_membership_me():
        """Always the signed-in student. There is no ID to tamper with."""
        if not is_enabled():
            return jsonify({'enabled': False})
        m = Membership.query.filter_by(user_id=current_user.id).first()
        out = {'enabled': True, 'name': current_user.name, 'member': None}
        if m:
            out['member'] = _member_dict(m)
            if m.status == 'active':
                out['member']['qr'] = _qr_path(m.active_card.token)
                out['courses'] = lesson_summary(current_user.id)
                out['certificates'] = sum(
                    1 for c in Certificate.query.filter_by(student_id=current_user.id) if c.is_released)
        resp = jsonify(out)
        resp.headers['Cache-Control'] = 'no-store'
        return resp

    @app.route('/api/membership/me/card.pdf')
    @student_required
    def api_membership_card_pdf():
        m = Membership.query.filter_by(user_id=current_user.id).first()
        if not is_enabled() or not m or m.status != 'active':
            return _bad('No active membership', 404)
        return send_file(_card_pdf(m, app.static_folder), mimetype='application/pdf', as_attachment=True,
                         download_name=f'codencode-member-{m.member_id}.pdf', max_age=0)

    # ── Admin ──
    @app.route('/api/admin/membership')
    @admin_required
    def api_admin_membership():
        members = (Membership.query.options(joinedload(Membership.user), joinedload(Membership.tier),
                                            selectinload(Membership.cards))
                   .order_by(Membership.member_number).all())
        rows = []
        for m in members:
            card = m.active_card
            rows.append({**_member_dict(m), 'id': m.id, 'student_id': m.user_id, 'name': m.user.name,
                         'email': m.user.email, 'tier_id': m.tier_id,
                         'card_version': card.version if card else None})
        reach, off = get_tier_points(), get_tier_discounts()
        return jsonify({
            'settings': get_settings(), 'members': rows, 'candidates': build_candidates(),
            'tiers': [{**t.to_dict(), 'points': reach[t.code], 'discount': off[t.code]} for t in MembershipTier.query.order_by(MembershipTier.id)],
            'audit': [a.to_dict() for a in MembershipAuditLog.query
                      .order_by(MembershipAuditLog.id.desc()).limit(50)],
        })

    @app.route('/api/admin/membership/issue', methods=['POST'])
    @admin_required
    def api_admin_membership_issue():
        data = request.get_json()
        ids = data.get('student_ids')
        if not isinstance(ids, list) or not ids or not all(type(i) is int for i in ids):
            return _bad('Select at least one student')
        if len(ids) > _MAX_ISSUE:
            return _bad(f'Issue at most {_MAX_ISSUE} cards at a time')
        tier = db.session.get(MembershipTier, data['tier_id']) if data.get('tier_id') else _default_tier()
        if not tier:
            return _bad('Unknown tier')
        confirm = data.get('confirm_flagged') is True
        if confirm and len(ids) > 1:
            return _bad('Confirm flagged students one at a time')
        try:
            issued, skipped = issue_memberships(set(ids), tier, data.get('founding') is True, confirm)
        except IntegrityError:
            db.session.rollback()
            return _bad('Another admin issued cards at the same time. Refresh and try again.', 409)
        return jsonify({'issued': issued, 'skipped': skipped})

    @app.route('/api/admin/membership/<int:mid>', methods=['PUT'])
    @admin_required
    def api_admin_membership_update(mid):
        m = db.get_or_404(Membership, mid)
        data = request.get_json()
        if 'status' in data and data['status'] not in ('active', 'suspended'):
            return _bad('Status must be active or suspended')
        tier = None
        if 'tier_id' in data:
            tier = db.session.get(MembershipTier, data['tier_id'] or 0)
            if not tier:
                return _bad('Unknown tier')
        reason = str(data.get('reason') or '').strip()
        if tier and tier.id != m.tier_id and not reason:
            return _bad('Enter a reason for changing the tier')
        if 'founding' in data and type(data['founding']) is not bool:
            return _bad('founding must be true or false')
        if data.get('founding', m.is_founding) != m.is_founding:
            m.is_founding = data['founding']
            _audit('founding_added' if m.is_founding else 'founding_removed', m.member_id)
        if data.get('status', m.status) != m.status:
            m.status = data['status']
            _audit('suspended' if m.status == 'suspended' else 'reactivated', m.member_id, reason)
        if tier and tier.id != m.tier_id:
            _audit('tier_changed', m.member_id, f'{m.tier.name} to {tier.name}: {reason}')
            m.tier_id = tier.id
        db.session.commit()
        return jsonify({'ok': True})

    @app.route('/api/admin/membership/<int:mid>/qr', methods=['POST'])
    @admin_required
    def api_admin_membership_new_qr(mid):
        m = db.get_or_404(Membership, mid)
        version = max((c.version for c in m.cards), default=0) + 1
        for c in m.cards:
            if c.revoked_at is None:
                c.revoked_at = datetime.utcnow()
        m.cards.append(MembershipCard(version=version, token=secrets.token_urlsafe(16)))
        _audit('qr_replaced', m.member_id, f'Card version {version}')
        try:
            db.session.commit()
        except IntegrityError:      # two clicks at once: the unique version lets one win
            db.session.rollback()
            return _bad('This QR code was just replaced. Refresh to see it.', 409)
        return jsonify({'ok': True, 'card_version': version})

    @app.route('/api/admin/membership/settings', methods=['PUT'])
    @admin_required
    def api_admin_membership_settings():
        data = request.get_json()
        before = get_settings()
        for key in BOOL_SETTINGS:
            if key not in data:
                continue
            if type(data[key]) is not bool:
                return _bad(f'{key} must be true or false')
            if data[key] != before[key]:
                db.session.merge(MembershipSetting(key=key, value='1' if data[key] else '0'))
                _audit('setting_changed', None, f'{key}: {"on" if data[key] else "off"}')
        db.session.commit()
        return jsonify({'settings': get_settings()})

    @app.route('/api/admin/membership/students/<int:uid>/lessons', methods=['GET', 'POST'])
    @admin_required
    def api_admin_membership_lessons(uid):
        student = User.query.filter_by(id=uid, role='student').first_or_404()
        if request.method == 'POST':
            data = request.get_json()
            course = db.session.get(Course, data.get('course_id') or 0)
            if not course or not Enrollment.query.filter_by(student_id=uid, course_id=course.id).first():
                return _bad('Student is not enrolled in that course')
            through, done = data.get('through_session'), data.get('completed_count')
            reason = str(data.get('reason') or '').strip()[:300]
            if type(through) is not int or type(done) is not int \
                    or not 0 <= done <= through <= (course.total_sessions or 0):
                return _bad('Completed lessons must fit within the lessons checked')
            if not reason:
                return _bad('Enter a reason')
            db.session.add(LessonReconciliation(student_id=uid, course_id=course.id, through_session=through,
                                                completed_count=done, reason=reason, created_by=current_user.id))
            m = Membership.query.filter_by(user_id=uid).first()
            _audit('lessons_confirmed', m.member_id if m else None,
                   f'{course.title}: {done} of first {through}. {reason}')
            db.session.commit()
        return jsonify({'name': student.name, 'courses': lesson_summary(uid)})

    @app.route('/api/admin/membership/export')
    @admin_required
    def api_admin_membership_export():
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(['Member ID', 'Name', 'Email', 'Status', 'Tier', 'Founding Member', 'Member since'])
        for m in Membership.query.options(joinedload(Membership.user)).order_by(Membership.member_number):
            w.writerow([csv_safe(v) for v in (m.member_id, m.user.name, m.user.email, m.status,
                                              m.tier.name, 'Yes' if m.is_founding else '', m.joined_on.isoformat())])
        _audit('exported', None, 'Member list (CSV)')
        db.session.commit()
        return Response('\ufeff' + out.getvalue(), mimetype='text/csv',
                        headers={'Content-Disposition': 'attachment; filename=member-club.csv'})
