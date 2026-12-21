"""
One place for the course list, prices and contact details
=========================================================
Used by the form portal, registrations, the approve panel and CNC Finance
invoices, so a course or price is changed here and nowhere else.
"""

import re

# name:  shown on the forms and saved with the sign-up
# zh:    shown instead of name when the portal is in Chinese 
# topic: also offered as a corporate training topic
COURSES = (
    {'name': 'AI for Workplace Productivity', 'zh': 'AI 职场效率提升', 'topic': True},
    {'name': 'AI for Marketing', 'zh': 'AI 营销', 'topic': True},
    {'name': 'AI for Video Creation', 'zh': 'AI 视频创作', 'topic': True},
    {'name': 'AI Agents & Vibe Coding', 'zh': 'AI 智能体与 Vibe Coding', 'topic': True},
    {'name': 'Python Fundamentals', 'zh': 'Python 基础', 'topic': True},
    {'name': 'Cybersecurity', 'zh': '网络安全', 'topic': True},
    {'name': 'Machine Learning', 'zh': '机器学习', 'topic': True},
    {'name': 'Python + Machine Learning Bundle', 'zh': 'Python + 机器学习配套', 'topic': False},
    {'name': 'Foon Yew Evening School: AI for Workplace Productivity', 'zh': '宽中夜校：AI 职场效率提升', 'topic': False},
)


# Sign-ups who tick "I'm from Foon Yew Evening School" get this before the
# course, so it shows on the registration, the email and the Finance invoice.
# The form has the tick box instead of the Foon Yew course above.
FOON_YEW = 'Foon Yew Evening School: '


def is_foon_yew(name):
    """For a course or class name."""
    return (name or '').strip().lower().startswith('foon yew')


def standard_fee(title, class_format=''):
    """(price in RM, label) for a course, or (None, '') when there is no standard
    price and the admin types it. Matches on words, so it works for both the
    name picked on a form and an LMS course title."""
    t = (title or '').lower()
    python = 'python' in t
    ml = 'machine learning' in t or re.search(r'\bml\b', t) is not None
    if python and ml:
        return 2500, 'Python + ML bundle'
    if python and class_format == '5v1':
        return 250, 'Python 5 vs 1 class, first month (RM875 if paying one-time)'
    if python:
        return 1128, 'Python'
    if 'cyber' in t:
        return 1128, 'Cybersecurity'
    if 'vibe' in t:
        return 1128, 'Vibe Coding'
    if ml:
        return 1388, 'Machine Learning'
    return None, ''


# ── Contact details ───────────────────────────
def normalize_phone(value):
    """'+60123456789', or None if it isn't a usable number. Without a country
    code it is read as Malaysian."""
    raw = str(value or '').strip()
    d = re.sub(r'\D', '', raw)
    if d.startswith('00'):
        raw, d = '+', d[2:]
    if raw.startswith('+') and not d.startswith('60'):
        return f'+{d}' if 8 <= len(d) <= 15 and d[0] != '0' else None
    if d.startswith('60'):
        local = d[2:].lstrip('0')
    elif d.startswith('0') or (d.startswith('1') and len(d) in (9, 10)):
        local = d.lstrip('0')
    else:
        return None
    return f'+60{local}' if 8 <= len(local) <= 10 else None


def clean_phone(value):
    """The standard form when recognised, otherwise what was typed."""
    return normalize_phone(value) or str(value or '').strip()


_SMALL = {'bin', 'binti', 'bt', 'bte', 'a/l', 'a/p', 's/o', 'd/o'}


def tidy_name(value):
    """Collapse spaces, and capitalise a name typed all in capitals or all in
    small letters. Mixed case is left alone, because the person chose it."""
    name = re.sub(r'\s+', ' ', re.sub(r'[<>]', '', str(value or ''))).strip()     # names are shown on many pages
    letters = [c for c in name if c.isalpha() and c.upper() != c.lower()]
    if not letters or not (all(c.isupper() for c in letters) or all(c.islower() for c in letters)):
        return name
    if ' ' not in name and len(name) <= 3 and name.isupper():
        return name                      # probably initials, like TJ
    words = []
    for i, w in enumerate(name.lower().split(' ')):
        words.append(w if i and w.rstrip('.') in _SMALL
                     else re.sub(r"(^|[-'’(/.@])(\w)", lambda m: m[1] + m[2].upper(), w))
    return ' '.join(words)
