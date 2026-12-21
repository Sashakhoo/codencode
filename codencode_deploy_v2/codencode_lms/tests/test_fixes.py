"""Problems found in the code review, so they stay fixed."""
import io

import pytest

import standards
from app import app
from conftest import login, make_user
from models import (db, Assignment, Cohort, Course, DiscussionPost, Enrollment, Material, Quiz, QuizChoice,
                    QuizQuestion, Recording, Submission)


@pytest.fixture(autouse=True)
def uploads(tmp_path, monkeypatch):
    monkeypatch.setitem(app.config, 'UPLOAD_FOLDER', str(tmp_path))
    (tmp_path / 'videos').mkdir()
    (tmp_path / 'videos' / 'lesson.mp4').write_bytes(b'video')
    return tmp_path


def save(*rows):
    db.session.add_all(rows)
    db.session.commit()
    return rows[0]


def test_one_right_answer_does_not_mark_every_question_right(course):
    quiz = save(Quiz(course_id=course.id, title='Q', session=1, is_published=True))
    qs = [save(QuizQuestion(quiz_id=quiz.id, question_text=t, question_type='mcq', points=1)) for t in 'ab']
    right = [save(QuizChoice(question_id=q.id, choice_text='yes', is_correct=True)) for q in qs]
    c = login(make_user(course=course))

    def score(*choices):
        r = c.post(f'/api/quizzes/{quiz.id}/attempt', json={
            'submit': True, 'answers': {str(q.id): ch.id for q, ch in zip(qs, choices)}})
        return r.json['score']
    assert score(right[0], right[0]) == 50
    assert score(right[0], right[1]) == 100


def test_students_do_not_get_the_teachers_private_details(course):
    t = make_user('Teacher', role='teacher', ic_number='900101-01-1234', bio='Teaches Python')
    course.teacher_id = t.id
    db.session.commit()
    r = login(make_user(course=course)).get(f'/api/courses/{course.id}/teacher-profile')
    assert r.json['teacher']['bio'] == 'Teaches Python'
    for private in (t.ic_number, t.email, t.phone):
        assert private not in r.text


def test_same_named_assignments_keep_separate_files(course, uploads):
    work = [save(Assignment(course_id=course.id, session=1, title='Homework')) for _ in range(2)]
    c = login(make_user(course=course))

    def send(a, text):
        return c.post(f'/api/assignments/{a.id}/submit', data={'file': (io.BytesIO(text), 'x.py')},
                      content_type='multipart/form-data').status_code
    assert (send(work[0], b'one'), send(work[1], b'two')) == (201, 201)
    files = [Submission.query.filter_by(assignment_id=a.id).one().filename for a in work]
    assert [(uploads / 'submissions' / f).read_bytes() for f in files] == [b'one', b'two']
    # An older upload that two rows share survives when one is replaced.
    old = uploads / 'submissions' / 'shared.txt'
    old.write_bytes(b'old')
    Submission.query.update({'filename': 'shared.txt'})
    db.session.commit()
    assert send(work[0], b'new') == 200 and old.exists()


def test_other_courses_are_closed_to_students(course):
    a = save(Assignment(course_id=course.id, session=1, title='Homework'))
    post = save(DiscussionPost(course_id=course.id, author_id=make_user(role='teacher').id, body='Hi'))
    save(Recording(course_id=course.id, week=1, session_num=1, title='R', filename='lesson.mp4'),
         Cohort(course_id=course.id, name='Class A', current_session=1))
    inside, outside = login(make_user(course=course)), login(make_user())
    for path in ('/uploads/videos/lesson.mp4', f'/api/courses/{course.id}/cohorts'):
        assert (inside.get(path).status_code, outside.get(path).status_code) == (200, 403), path
    assert outside.post(f'/api/assignments/{a.id}/submit').status_code == 403
    assert outside.post(f'/api/discussions/{post.id}/upvote').status_code == 403
    assert inside.post(f'/api/discussions/{post.id}/upvote').status_code == 200


def test_switched_off_account_is_told_so(ctx):
    u = make_user(is_active=False)
    r = app.test_client().post('/api/auth/login', json={'email': u.email, 'password': 'test-password'})
    assert r.status_code == 403 and u.last_login is None


def test_a_course_with_content_is_kept(admin):
    c = save(Course(title='Has lessons', total_sessions=2))
    save(Material(course_id=c.id, session=1, title='L', filename='l.pdf'))
    u = make_user(course=c)
    r = admin.delete(f'/api/admin/courses/{c.id}')
    assert r.status_code == 409 and 'not deleted' in r.json['error']
    assert Enrollment.query.filter_by(student_id=u.id).count() == 1
    empty = save(Course(title='Empty', total_sessions=2))
    assert admin.delete(f'/api/admin/courses/{empty.id}').status_code == 200


def test_names_cannot_carry_html():
    assert '<' not in standards.tidy_name('Ali <img src=x onerror=alert(1)>')
    assert standards.tidy_name('ali  tan') == 'Ali Tan'


def test_dropout_keeps_records_and_blocks_login(admin, course, monkeypatch):
    u, teacher = make_user(course=course), make_user(role='teacher')
    client, sent = login(u), []
    assert client.get('/api/auth/me').status_code == 200
    row = lambda: next(s for s in admin.get('/api/admin/students').json if s['id'] == u.id)
    assert row()['dropout'] is False
    assert admin.put(f'/api/admin/students/{u.id}', json={'dropout': True}).status_code == 200
    assert row()['dropout'] is True and len(row()['enrollments']) == 1
    assert client.get('/api/auth/me').status_code != 200             # already signed in, now locked out
    monkeypatch.setattr('app.email_announcement', lambda *a: sent.append(a))
    admin.post('/api/announcements', json={'title': 'T', 'content': 'C', 'course_id': course.id})
    assert sent == []
    assert admin.put(f'/api/admin/students/{teacher.id}', json={'dropout': True}).status_code == 403
    assert admin.put(f'/api/admin/students/{u.id}', json={'dropout': False}).status_code == 200
    assert client.get('/api/auth/me').status_code == 200
