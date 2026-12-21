"""Portfolios: students add, teachers approve, nobody else sees anything."""
import io
import os
from datetime import datetime

import pytest
from PIL import Image

import portfolio
from app import app
from conftest import issue, login, make_user
from models import (db, Assignment, Course, Enrollment, Membership, MembershipSetting, Notification,
                    PortfolioProject, Submission)

URL = '/api/membership/portfolio'


@pytest.fixture(autouse=True)
def uploads(tmp_path, monkeypatch):
    monkeypatch.setitem(app.config, 'UPLOAD_FOLDER', str(tmp_path))
    return tmp_path


@pytest.fixture
def opened(ctx):
    db.session.merge(MembershipSetting(key='portfolio_open', value='1'))
    db.session.commit()


def picture(fmt='PNG', size=(40, 30), **kw):
    buf = io.BytesIO()
    Image.new('RGB', size, 'teal').save(buf, fmt, **kw)
    buf.seek(0)
    return buf


def add(client, course, title='My game', image=None, url=URL, **kw):
    data = {'title': title, 'source': f'course:{course.id}', 'description': 'It works', **kw}
    if image is not False:
        data['image'] = (image or picture(), 'shot.png')
    return client.post(url, data=data, content_type='multipart/form-data')


@pytest.fixture
def student(admin, course, opened):
    u = make_user(course=course)
    issue(admin, u)
    return u


def files(folder):
    d = os.path.join(folder, 'portfolio')
    return os.listdir(d) if os.path.isdir(d) else []


def decide(client, p, approve=True, **kw):
    return client.post(f"/api/portfolio/{p['id']}/decide", json={'approve': approve, 'version': p['version'], **kw})


def test_closed_until_opened_and_members_only(admin, course):
    u, outsider = make_user(course=course), make_user(course=course)
    issue(admin, u)
    c = login(u)
    assert c.get(URL).json == {'open': False} and add(c, course).status_code == 404
    assert admin.put('/api/admin/membership/settings', json={'portfolio_open': True}).status_code == 200
    assert c.get(URL).json['open'] and add(c, course).status_code == 201
    other = login(outsider)
    assert other.get(URL).json == {'open': False} and add(other, course).status_code == 404
    Membership.query.filter_by(user_id=u.id).one().status = 'suspended'
    db.session.commit()
    pid = PortfolioProject.query.one().id
    assert c.get(URL).json == {'open': False} and c.get(f'/api/portfolio/{pid}/image').status_code == 404


def test_add_review_edit_cycle(admin, course, student):
    c = login(student)
    p = add(c, course).json['project']
    assert (p['status'], p['version'], p['course']) == ('pending', 1, course.title)
    assert decide(admin, p, False).status_code == 400                      # a reason is needed
    assert decide(admin, p, False, note='Hide the address').status_code == 200
    p = c.get(URL).json['projects'][0]
    assert (p['status'], p['note']) == ('changes', 'Hide the address')
    p = add(c, course, title='Better game', image=False, url=f"{URL}/{p['id']}").json['project']
    assert (p['status'], p['note'], p['version'], p['title']) == ('pending', '', 2, 'Better game')
    assert decide(admin, p).status_code == 200
    assert c.get(URL).json['projects'][0]['status'] == 'approved'
    add(c, course, title='Sneaky change', image=False, url=f"{URL}/{p['id']}")
    assert c.get(URL).json['projects'][0]['status'] == 'pending'
    messages = [n.message for n in Notification.query.filter_by(user_id=student.id)]
    assert len(messages) == 2 and not any('game' in m for m in messages)   # shown as HTML, so fixed text only


def test_cannot_approve_what_was_not_seen(admin, course, student):
    c = login(student)
    seen = add(c, course).json['project']
    add(c, course, title='Swapped', url=f"{URL}/{seen['id']}")
    assert decide(admin, seen).status_code == 409
    assert db.session.get(PortfolioProject, seen['id']).status == 'pending'


def test_teacher_scope(admin, course, student):
    mine, other = make_user(role='teacher'), make_user(role='teacher')
    course.teacher_id = mine.id
    db.session.commit()
    p = add(login(student), course).json['project']
    t, o = login(mine), login(other)
    assert [x['id'] for x in t.get('/api/portfolio/review').json['projects']] == [p['id']]
    assert t.get(p['image']).status_code == 200
    assert o.get('/api/portfolio/review').json['projects'] == []
    assert o.get(p['image']).status_code == 404 and decide(o, p).status_code == 404
    # A teacher given only some students of a course sees only those.
    seat = make_user(course=course)
    Enrollment.query.filter_by(student_id=seat.id).one().teacher_id = other.id
    db.session.commit()
    assert o.get('/api/portfolio/review').json['projects'] == [] and decide(o, p).status_code == 404
    assert decide(t, p).status_code == 200


def test_students_cannot_reach_each_other(admin, course, student):
    p = add(login(student), course).json['project']
    other = make_user(course=course)
    issue(admin, other)
    c = login(other)
    assert c.get(URL).json['projects'] == []
    assert c.get(p['image']).status_code == 404
    assert add(c, course, url=f"{URL}/{p['id']}").status_code == 404
    assert c.delete(f"{URL}/{p['id']}").status_code == 404
    assert c.get('/api/portfolio/review').status_code == 403 and decide(c, p).status_code == 403
    anon = app.test_client().get(p['image'])
    assert anon.status_code in (302, 401) and anon.mimetype != 'image/jpeg'


def test_sources_must_be_your_own(admin, course, student):
    other, c = make_user(course=course), login(student)
    elsewhere = Course(title='Not enrolled')
    work = Assignment(course_id=course.id, session=1, title='Quiz app', due_date=datetime.utcnow())
    db.session.add_all([elsewhere, work])
    db.session.flush()
    subs = [Submission(assignment_id=work.id, student_id=u.id, filename=f'{u.id}.py') for u in (student, other)]
    db.session.add_all(subs)
    db.session.commit()
    sources = c.get(URL).json['sources']
    assert [w['value'] for w in sources['work']] == [f'work:{subs[0].id}']
    for bad in (f'work:{subs[1].id}', f'course:{elsewhere.id}', 'course:0', 'work:x', 'user:1', '', 'course:²', 'work:' + '9' * 30):
        assert add(c, course, source=bad).status_code == 400, bad
    p = add(c, course, source=f'work:{subs[0].id}').json['project']
    assert p['work'] == 'Quiz app'
    db.session.delete(subs[0])
    db.session.commit()
    assert c.get(URL).json['projects'][0]['work'] == ''


def test_pictures_are_checked_and_cleaned(admin, course, student, uploads, monkeypatch):
    c = login(student)
    exif = Image.Exif()
    exif[0x010E] = 'home address'
    exif[0x0112] = 6                                  # rotated: must be applied, then dropped
    p = add(c, course, image=picture('JPEG', exif=exif)).json['project']
    with Image.open(io.BytesIO(c.get(p['image']).data)) as img:
        assert img.format == 'JPEG' and img.size == (30, 40) and not img.getexif()
    for bad in (io.BytesIO(b'<svg onload=alert(1)>'), io.BytesIO(b''), picture('GIF'), io.BytesIO(picture().read()[:60])):
        assert add(c, course, image=bad).status_code == 400
    monkeypatch.setattr(portfolio, 'MAX_IMAGE_PIXELS', 100)
    assert add(c, course).status_code == 400
    monkeypatch.setattr(portfolio, 'MAX_IMAGE_BYTES', 10)
    assert 'smaller' in add(c, course).json['error']
    assert add(c, course, image=False).status_code == 400
    assert len(files(uploads)) == 1 and PortfolioProject.query.count() == 1


def test_text_limits_and_project_limit(admin, course, student, monkeypatch):
    c = login(student)
    assert add(c, course, title='  ').status_code == 400 and add(c, course, title='x' * 121).status_code == 400
    assert add(c, course, description='x' * 1501).status_code == 400
    monkeypatch.setattr(portfolio, 'MAX_PROJECTS', 1)
    assert add(c, course).status_code == 201 and add(c, course).status_code == 400


def test_pictures_go_with_the_project_and_the_account(admin, course, student, uploads):
    c = login(student)
    p = add(c, course).json['project']
    first = files(uploads)
    add(c, course, url=f"{URL}/{p['id']}")
    assert len(files(uploads)) == 1 and files(uploads) != first
    q = add(c, course).json['project']
    assert c.delete(f"{URL}/{q['id']}").status_code == 200 and len(files(uploads)) == 1
    assert admin.delete(f'/api/admin/students/{student.id}').status_code == 200
    assert files(uploads) == [] and PortfolioProject.query.count() == 0
