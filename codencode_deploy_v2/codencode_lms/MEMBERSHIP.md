# Member Club: Phase 1 notes

## How it fits the existing LMS
One Flask app serves the LMS, admin dashboard, form portal and public certificate checks. Member Club adds to it and reuses:

| Reused | For |
|---|---|
| Student accounts, login, roles | Membership belongs to an existing user; no second login |
| Enrolments | Who can be proposed for a card |
| Attendance | Completed, missed and remaining lessons |
| Timetable | Coming up |
| Certificates | Count, and a link to the existing page |
| Language switcher | English, Chinese, Malay |

## Names and tiers
- Programme: The Seasons Member Club. Experience: Symphony Member Experience.
- Tiers: Classic (green), Premium (`#14253D`), Elite (`#151515`). Lettering and icons are `#D4BC89` on all three. New members start on Classic unless the admin picks another tier.
- Founding Member is a separate mark, kept through tier changes and suspension.
- Card colours live in `static/css/membership.css` (screen and PNG) and `CARD_COLOURS` in `membership.py` (PDF). Change both together.
- Tier benefits are not confirmed, so students see none.

## Files
- New: `membership.py`, `templates/membership_verify.html`, `static/css/membership.css`, `static/css/membership-admin.css`, `static/js/membership.js`, `static/js/membership-admin.js`, `tests/test_membership.py`
- Changed: `models.py` (new tables), `app.py` (registration, startup, clean-up when a student or course is deleted), `templates/lms.html`, `templates/admin.html`, `templates/portal.html`

## Addresses
| Address | Opens |
|---|---|
| `/portal` | Existing portal, plus the Member Club tile |
| `/membership` | Membership dashboard |
| `/membership/card` | Full-screen card |
| `/membership/rewards`, `/referrals`, `/portfolio`, `/events`, `/privileges` | "Opening soon" until their phase |
| `/membership/verify/{token}` | Public QR check: valid or not, no name |

## Database
Six new tables, created at startup. No existing table is altered: `membership_tiers`, `memberships`, `membership_cards`, `lesson_reconciliations`, `membership_settings`, `membership_audit_logs`.

## Lesson rules
- Present and late count as completed. A lesson with no attendance record uses nothing, so a cancelled class costs nothing. The course's "Session 7 of 7" position is never used.
- Whether a missed lesson uses a lesson is an admin setting, off by default.
- Admins confirm older lessons as "N completed of the first X". Attendance counts only after lesson X, so nothing is counted twice. Every confirmation is kept.
- The LMS has no record of rescheduled or cancelled classes, so those are not shown.

## Deploy
1. Back up the production database.
2. Merge and deploy. Nothing changes for students: Member Club starts switched off.
3. Admin > Membership > Settings: choose the eligibility and missed-lesson rules.
4. Issue cards: check flagged students, issue one card, test it on a phone.
5. Issue the rest, then turn on "Show Member Club to students".

`PUBLIC_LMS_URL` is optional. Without it, QR codes use `https://learn.codencode.my`; set it on a staging site.

## Roll back
- Quick: turn off "Show Member Club to students". Existing QR codes still answer.
- Full: redeploy the previous version. The new tables stay unused and no existing data is affected. Before deleting a student who has a membership or confirmed lessons, return to this version: the old code does not know these tables and Postgres will refuse the deletion.

## Tests
    pip install pytest pypdf
    python -m pytest tests -q

## Roadmap
- Phase 2: points and rewards, referrals, privileges, vouchers
- Phase 3: parent access, portfolios, events, priority registration, analytics
