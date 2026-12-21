# Member Club notes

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
- New: `membership.py`, `templates/membership_verify.html`, `static/css/membership.css`, `static/css/membership-admin.css`, `static/js/membership.js`, `static/js/membership-admin.js`, `tests/`
- New in Phase 2: `membership_rewards.py`, `static/js/membership-rewards.js`, `static/js/membership-rewards-admin.js`
- Changed: `models.py` (new tables), `app.py` (registration, startup, clean-up when a student or course is deleted), `templates/lms.html`, `templates/admin.html`, `templates/portal.html`

## Addresses
| Address | Opens |
|---|---|
| `/portal` | Existing portal, plus the Member Club tile |
| `/membership` | Membership dashboard |
| `/membership/card` | Full-screen card |
| `/membership/rewards`, `/referrals`, `/privileges` | "Opening soon" until opened in Settings |
| `/membership/portfolio` | "Opening soon" until opened in Settings |
| `/membership/priority` | "Opening soon" until opened in Settings |
| `/membership/events` | "Opening soon": not built yet |
| `/parent#SECRET` | Read-only page for a parent. Off until allowed in Settings |
| `/portal?ref=CODE` | Registration form, with the sign-up recorded as a referral |
| `/membership/verify/{token}` | Public QR check: valid or not, no name |

## Database
Six new tables, created at startup. No existing table is altered: `membership_tiers`, `memberships`, `membership_cards`, `lesson_reconciliations`, `membership_settings`, `membership_audit_logs`.

Phase 2 adds six more the same way: `reward_rules`, `reward_transactions`, `referral_codes`, `referrals`, `member_offers`, `reward_redemptions`.

## Lesson rules
- Present and late count as completed. A lesson with no attendance record uses nothing, so a cancelled class costs nothing. The course's "Session 7 of 7" position is never used.
- Whether a missed lesson uses a lesson is an admin setting, off by default.
- Admins confirm older lessons as "N completed of the first X". Attendance counts only after lesson X, so nothing is counted twice. Every confirmation is kept.
- The LMS has no record of rescheduled or cancelled classes, so those are not shown.

## Rewards, referrals and privileges
- Points and course credit (RM) are separate balances, worked out from approved entries in `reward_transactions`. There is no cash withdrawal.
- Enrolment and completion points are per paid course hour. Set each course's hours in Settings; a course without hours earns nothing. Half a point rounds up. Free places (payment amount 0) and completions without a paid enrolment earn nothing.
- Lifetime points are a third record that only decides the tier: 100 per completed paid hour, added when an admin approves a completion. Claims, expiry and bonus points never touch them. A member moves up at 2,800 (Premium) and 5,600 (Elite), set in `TIER_POINTS` in `membership.py`, and never moves down automatically.
- After a refund, correct the points and the lifetime points in Members > Points, then lower the tier by hand if needed. Each step is logged.
- All reward rules start off and at zero. Turning on enrolment or completion proposes points from that moment, never for earlier activity, and an admin approves each entry. Event and achievement points are awarded by hand.
- Changing a rule affects new entries only. Spending uses the points that expire soonest.
- A referral can be approved once the new student is enrolled and has paid. Self-referrals, existing students and repeat rewards are refused; a phone number shared with the member needs a second confirmation. Members see dates and status, never who signed up.
- An offer that costs points is a reward; a free one is a privilege. Offers start as drafts and show in the language they were typed in. They can be unpublished, not deleted.
- Claiming takes the points at once. Rejecting or cancelling gives them back with their original expiry date. Approving creates the voucher code.
- Using course credit only lowers the balance. Staff still enter the discount on the student's payment.

## Portfolios
- Off until "Open My Portfolio" is ticked in Settings. Active members only.
- A project needs a title, a picture and a course the student is enrolled in. It can point to work they handed in.
- A teacher of that student in that course, or an admin, approves it or asks for changes. Any edit by the student sends it back for approval, and a reviewer can only approve the version they were shown.
- Nothing is public: the student, those teachers and admins can see it. Sharing by link is not built. Get parental consent before adding it for children.
- Pictures are converted to a new JPEG, which removes photo location data. They are stored in `uploads/portfolio` and served only through an access check.
- Code: `portfolio.py`, `static/js/portfolio.js` (student), `static/js/portfolio-review.js` (teachers and admins), `static/css/portfolio.css`. One new table, `portfolio_projects`.

## Parent links
- Off until "Allow parent links" is ticked in Settings. Works for any student, member or not.
- An admin creates a link for one child in Membership > Parents and sends it to the parent. It shows lessons, upcoming classes, assignment scores with feedback, best quiz scores, released certificates and approved portfolio projects. It never shows email, phone, IC number or payments.
- A link works like a password and has no end date. Only its hash is stored, so it is shown once. Cancel it if it gets out, or when the student leaves.
- Code: `parent_access.py`, `templates/parent.html`. One new table, `parent_links`.

## Priority registration
- Off until "Open Priority Registration" is ticked in Settings. Active members only.
- An intake has a course, first class, optional number of places, a date members can register, a later date everyone can, and the tiers that get early access. Dates start at midnight, Malaysia time. After the public date every member can register, whatever their tier.
- Members register in the LMS. The public picks the class on the form portal. Both create a normal registration for an admin to approve, with the usual email and Finance invoice.
- Cancelling a registration frees its place.
- Code: `priority.py`, `static/js/priority.js`. Two new tables, `intakes` and `intake_signups`.

## Analytics
- Membership > Analytics counts from live records each time it opens and stores nothing. "Quiet" means no login and no class attended in 30 days, for members who joined more than 30 days ago.
- Code: `membership_analytics.py`. The admin screens for intakes, parents and analytics are in `static/js/membership-more-admin.js`.

## From sign-up to member
1. Everyone registers at `/portal`. `/register` now redirects there.
2. Approving the registration creates the student, enrols them and issues a Classic card. Possible duplicates, shared phones and missing numbers are held for a person in Issue cards. Turn this off with "Issue a Classic card on approval" in Settings. It only runs while Member Club is shown to students.
3. Courses, prices and the name and phone rules are in `standards.py` and nowhere else.
4. Registrations > Tidy student details previews the same clean-up for existing students. It saves only what is ticked.

Add Student, workshops and CNC Finance also create students, but do not issue cards.

## Swap two member IDs
There is no button for this. On the server: `flask --app app swap-member-numbers CCA0001 CCA0052`. It shows both names and asks before changing anything. QR codes keep working; cards already downloaded or printed show the old ID.

## Deploy
1. Back up the production database.
2. Merge and deploy. Nothing changes for students: Member Club starts switched off.
3. Admin > Membership > Settings: choose the eligibility and missed-lesson rules.
4. Issue cards: check flagged students, issue one card, test it on a phone.
5. Issue the rest, then turn on "Show Member Club to students".
6. Phase 2, when its values are approved: set "What members earn", publish offers, then open each page in Settings.

`PUBLIC_LMS_URL` is optional. Without it, QR codes use `https://learn.codencode.my`; set it on a staging site.

## Roll back
- Quick: turn off "Show Member Club to students". Existing QR codes still answer.
- Full: redeploy the previous version. The new tables stay unused and no existing data is affected. Before deleting a student who has a membership, confirmed lessons, points or referrals, return to this version: the old code does not know these tables and Postgres will refuse the deletion.

## Tests
    pip install pytest pypdf
    python -m pytest tests -q

## Roadmap
- Phase 3: parent access, events, priority registration, analytics
