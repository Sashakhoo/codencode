"""Real per-course curriculum decks (self-contained HTML slide apps, each with
its own Prev/Next/Fullscreen nav) - one Material per session, matched to the
course by title. Source files ship in ../bundled_materials/ (not uploads/ -
that's on Railway's persistent volume, which shadows anything git puts
there) and are synced onto the live uploads/materials/ at startup by
_sync_bundled_materials() in app.py.

Course matching uses AND-of-substrings 'include' plus optional 'exclude',
so a course whose title contains BOTH "python" and "machine learning" (the
bundled course) is matched by its own spec instead of colliding with either
standalone course."""

PYTHON_SESSIONS = [
    (1, 'Session 01: Python Basics', 'pf-session-01.html'),
    (2, 'Session 02: Conditionals & Logic', 'pf-session-02.html'),
    (3, 'Session 03: Loops & Data Structures', 'pf-session-03.html'),
    (4, 'Session 04: Functions & Modules', 'pf-session-04.html'),
    (5, 'Session 05: Object-Oriented Programming', 'pf-session-05.html'),
    (6, 'Session 06: Files, APIs & Project Ideation', 'pf-session-06.html'),
    (7, 'Session 07: Building Your Own Software', 'pf-session-07.html'),
]

# Extra downloads that sit alongside a session's deck (practice data, starter
# files). Shipped from bundled_materials/ like the decks, seeded after the deck
# in the same session, and treated as course-owned by the restart policies, so
# they are never mistaken for a stale upload (or for a teacher's replacement
# deck). (session, title, filename, description)
PYTHON_SESSION_EXTRAS = [
    (6, 'Session 06: Practice Files (download & unzip before coding)',
     'pf-session-06-practice-files.zip',
     'Mock data files for the hands-on: notes.txt, expenses.csv, expenses.json, '
     'expenses_corrupt.json, weather_log.csv and data/sample_open_meteo_response.json. '
     'Unzip into the same folder as your .py file. See README.md inside for which '
     'file is used in each exercise.'),
]

PYTHON_INTERMEDIATE_SESSIONS = [
    (1, 'Session 01: Functions & Pythonic Foundations', 'pi-session-01.html'),
    (2, 'Session 02: Files, Modules & Errors', 'pi-session-02.html'),
    (3, 'Session 03: OOP Fundamentals', 'pi-session-03.html'),
    (4, 'Session 04: OOP Design & Persistence', 'pi-session-04.html'),
    (5, 'Session 05: APIs & Data Analysis', 'pi-session-05.html'),
    (6, 'Session 06: Advanced Python & Testing', 'pi-session-06.html'),
    (7, 'Session 07: Project Completion with Claude', 'pi-session-07.html'),
]

CYBERSECURITY_SESSIONS = [
    (1, 'Session 01: You Are Your Data', 'cyber-session-01.html'),
    (2, 'Session 02: How Your Data Travels', 'cyber-session-02.html'),
    (3, 'Session 03: Social Engineering & Phishing', 'cyber-session-03.html'),
    (4, 'Session 04: What is Malware', 'cyber-session-04.html'),
    (5, 'Session 05: Encryption & Decryption', 'cyber-session-05.html'),
    (6, 'Session 06: What is Python', 'cyber-session-06.html'),
    (7, 'Session 07: FYP — Python Encryption Program', 'cyber-session-07.html'),
]

CYBERSECURITY_SESSION_EXTRAS = [
    (1, 'Activity: Breach Bingo + Domino Hack',
     'mission-a-pwned.html',
     'Interactive game: discover how breaches happen and chain your own '
     'domino-style hack sequence.'),
    (1, 'Activity: OSINT Detective',
     'mission-b-osint.html',
     'Open-Source Intelligence challenge: find hidden clues using only '
     'public information.'),
    (2, 'Activity: Topology Detective',
     'topology-detective.html',
     'Identify network topologies and trace how data travels across '
     'different network layouts.'),
    (3, 'Activity: Phish or Legit?',
     'phish-or-legit.html',
     'Test your skills at spotting phishing emails, URLs, and social '
     'engineering attempts.'),
    (4, 'Activity: Malware Detective',
     'malware-detective.html',
     'Investigate suspicious files and behaviour to identify different '
     'types of malware.'),
    (5, 'Activity: Secret Agent Race',
     'secret-agent-race.html',
     'Race to encrypt and decrypt secret messages using different '
     'cipher techniques.'),
]

ML_SESSIONS = [
    (1, 'ML Session 01: Feature Engineering', 'ml-session-01.html'),
    (2, 'ML Session 02: Intro to Machine Learning', 'ml-session-02.html'),
    (3, 'ML Session 03: Regression Models', 'ml-session-03.html'),
    (4, 'ML Session 04: Classification & Random Forest', 'ml-session-04.html'),
    (5, 'ML Session 05: Neural Networks & Deep Learning', 'ml-session-05.html'),
    (6, 'ML Session 06: LSTM & Time Series', 'ml-session-06.html'),
    (7, 'ML Session 07: Ensembles & Model Tuning', 'ml-session-07.html'),
    (8, 'ML Session 08: Capstone - Project Planning & Execution', 'ml-session-08.html'),
]


# AI for Workplace and Productivity: one 4-hour deck (3 modules) in two
# languages, both under General (session 0) so learners see them from day one
# and pick their language.
AI_WORKPLACE_DECKS = [
    (0, 'AI at Work · Practical AI Skills (English)', 'aiw-en.html'),
    (0, 'AI 职场实战 · 实用 AI 技能（中文）', 'aiw-zh.html'),
]


def _offset(sessions, by):
    return [(n + by, title, filename) for n, title, filename in sessions]


CURRICULUM = [
    {
        'include': ['python fundamentals'],
        'exclude': [],
        'sessions': PYTHON_SESSIONS,
        'extras': PYTHON_SESSION_EXTRAS,
    },
    {
        'include': ['workplace'],
        'exclude': [],
        'sessions': AI_WORKPLACE_DECKS,
    },
    {
        'include': ['python intermediate'],
        'exclude': [],
        'sessions': PYTHON_INTERMEDIATE_SESSIONS,
    },
    {
        'include': ['cybersecurity'],
        'exclude': [],
        'sessions': CYBERSECURITY_SESSIONS,
        'extras': CYBERSECURITY_SESSION_EXTRAS,
    },
    {
        'include': ['machine learning'],
        'exclude': ['python'],
        'sessions': ML_SESSIONS,
    },
    {
        # The bundled course: Python 1-7, then Machine Learning continuing at 8-15.
        # 'fixup_ml_cutoff' corrects an earlier bug where a looser match wrote
        # the ML sessions here at 1-8 (colliding with the Python sessions)
        # instead of offset - see seed_course_curriculum_materials().
        'include': ['python', 'machine learning'],
        'exclude': [],
        'sessions': PYTHON_SESSIONS + _offset(ML_SESSIONS, len(PYTHON_SESSIONS)),
        'extras': PYTHON_SESSION_EXTRAS,  # Python sits unshifted at 1-7 here
        'fixup_ml_cutoff': len(PYTHON_SESSIONS),
    },
]
