# codencode.my LMS

Flask + PostgreSQL (or SQLite) Learning Management System, with the Member Club, parent page and portfolios.

Run the tests with `python -m pytest tests`.

## Files

```
codencode_lms/
├── app.py                  ← web app: pages, API routes, start-up tasks
├── models.py               ← database tables
├── membership.py           ← Member Club: cards, tiers, points
├── membership_rewards.py   ← rewards, claims, vouchers, referrals
├── membership_analytics.py ← Member Club figures for the admin page
├── parent_access.py        ← parent links and the parent page data
├── portfolio.py            ← student project portfolios
├── priority.py             ← priority registration
├── standards.py            ← shared rules (phone numbers, Foon Yew)
├── gcal.py                 ← Google Calendar sync
├── seeds/                  ← starting data loaded on boot
│   ├── curriculum.py       ←   course sessions and their decks
│   ├── python_quizzes.py   ←   Python Fundamentals quizzes
│   ├── ml_quizzes.py       ←   Machine Learning quizzes
│   └── rewards.py          ←   the Member Club rewards list
├── templates/              ← pages (lms.html = student, admin.html = admin/teacher, parent.html = parents)
├── static/                 ← styles, scripts, fonts and pictures
├── bundled_materials/      ← course decks copied to uploads/ on boot
├── tools/                  ← one-off scripts run by hand
├── tests/                  ← pytest tests
└── uploads/                ← created automatically, not in git
```

---

## Quick Start (SQLite — no Postgres needed)

```bash
pip install -r requirements.txt
python app.py
```

Open http://localhost:5000

No accounts have built-in passwords. To create starter accounts, set these before the first run:
- `SEED_ADMIN_PASSWORD` creates `admin@codencode.my` (only if no admin exists)
- `SEED_DEMO_PASSWORD` creates `student@codencode.my` and `teacher@codencode.my` (local use only)

---

## Switch to PostgreSQL

1. Create the database:
```sql
CREATE DATABASE codencode_lms;
```

2. Set environment variable before running:
```bash
export DATABASE_URL="postgresql://postgres:yourpassword@localhost:5432/codencode_lms"
python app.py
```

---

## Production (Ubuntu + Nginx)

```bash
# Install gunicorn
pip install gunicorn

# Run
gunicorn -w 2 -b 0.0.0.0:5000 "app:app"
```

Nginx config snippet:
```nginx
location / {
    proxy_pass http://127.0.0.1:5000;
    proxy_set_header Host $host;
    client_max_body_size 2G;   # for video uploads
}
location /uploads/ {
    alias /path/to/codencode_lms/uploads/;
    internal;                  # only Flask can serve these
}
```

---

## Admin Password Recovery

Run on the server, from this folder. It asks for the new password without showing it:

```bash
flask --app app reset-admin-password
```

For non-interactive use, set `ADMIN_NEW_PASSWORD` for that one command and remove it afterwards.
Use `--email` for an admin other than `admin@codencode.my`. There is no web route for this.

---

## API Endpoints

| Method | URL | Who | What |
|--------|-----|-----|------|
| POST | `/api/auth/login` | All | Login |
| POST | `/api/auth/logout` | All | Logout |
| GET | `/api/auth/me` | All | Current user |
| GET | `/api/courses` | All | List courses |
| GET | `/api/courses/:id/dashboard` | All | Stats |
| GET | `/api/courses/:id/recordings` | All | List recordings |
| POST | `/api/courses/:id/recordings` | Teacher | Upload recording |
| DELETE | `/api/recordings/:id` | Teacher | Delete recording |
| POST | `/api/recordings/:id/watch` | Student | Mark watched |
| GET | `/api/courses/:id/materials` | All | List materials |
| POST | `/api/courses/:id/materials` | Teacher | Upload material |
| DELETE | `/api/materials/:id` | Teacher | Delete material |
| GET | `/api/courses/:id/assignments` | All | List assignments |
| POST | `/api/courses/:id/assignments` | Teacher | Create assignment |
| DELETE | `/api/assignments/:id` | Teacher | Delete assignment |
| POST | `/api/assignments/:id/submit` | Student | Submit work |
| GET | `/api/assignments/:id/submissions` | Teacher | View submissions |
| POST | `/api/submissions/:id/grade` | Teacher | Save grade |

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | SQLite `codencode_lms.db` | Postgres connection string |
| `SECRET_KEY` | none | Flask session key, a long random value. **Required on Railway or with Postgres: the app will not start without it.** Local SQLite runs get a temporary one |
| `SEED_ADMIN_PASSWORD` | unset | Password for a first admin account, used only if no admin exists |
| `SEED_DEMO_PASSWORD` | unset | Password for the demo teacher and student accounts, local use only |
| `DB_PATH` | `codencode_lms.db` | SQLite path (ignored if DATABASE_URL set) |
| `ZOOM_ACCOUNT_ID` | unset | Zoom Server-to-Server OAuth account ID |
| `ZOOM_CLIENT_ID` | unset | Zoom Server-to-Server OAuth client ID |
| `ZOOM_CLIENT_SECRET` | unset | Zoom Server-to-Server OAuth client secret |
| `ZOOM_USER_ID` | `me` | Zoom user ID or email that hosts auto-created LMS meetings |
| `ZOOM_TIMEZONE` | `Asia/Kuala_Lumpur` | Timezone sent when creating scheduled Zoom meetings |

When `ZOOM_ACCOUNT_ID`, `ZOOM_CLIENT_ID`, and `ZOOM_CLIENT_SECRET` are set, teachers can leave the Zoom Link field blank while scheduling a session. The LMS will create the Zoom meeting through Zoom's API and save the returned student join link.
