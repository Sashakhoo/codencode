"""Deleting a student removes everything that points to them, and nobody else's."""
import os
from datetime import date, datetime

from conftest import issue, login, make_user, mark

from app import app
from models import (db, Assignment, Certificate, DiscussionPost, DiscussionReply, Intake, IntakeSignup, ParentLink, Registration,
                    LastLesson, Material, MaterialProgress, Notification, PortfolioProject, PostUpvote,
                    Quiz, QuizAnswer, QuizAttempt, Recording, Session, SessionParticipant, Submission, User,
                    WatchLog, Workshop, WorkshopAttendee, WorkshopFeedback, WorkshopRun)

# Columns that point to staff, not to the student a record is about.
STAFF = {'teacher_id', 'created_by', 'issued_by'}


def add(*rows):
    db.session.add_all(rows)
    db.session.flush()
    return rows[0]


def fill(u, other, course):
    """One of everything for student u, plus the other student's part in it."""
    cid = course.id
    rec = add(Recording(course_id=cid, week=1, session_num=1, title='R', filename='r.mp4'))
    mat = add(Material(course_id=cid, session=1, title='M', filename='m.pdf', file_type='pdf'))
    work = add(Assignment(course_id=cid, session=1, title='A', due_date=datetime.utcnow()))
    quiz, meet = add(Quiz(course_id=cid, title='Q')), add(Session(course_id=cid, title='S', session_type='online', start_datetime=datetime.utcnow()))
    run = add(WorkshopRun(workshop_id=add(Workshop(title='W')).id, start_datetime=datetime.utcnow()))
    seat = add(WorkshopAttendee(run_id=run.id, client_id=u.id))
    attempt = add(QuizAttempt(quiz_id=quiz.id, student_id=u.id))
    post, theirs = add(DiscussionPost(course_id=cid, author_id=u.id, body='x')), add(DiscussionPost(course_id=cid, author_id=other.id, body='y'))
    name = f'del_{u.id}.py'
    today = date.today()
    intake = add(Intake(course='C', starts_on=today, member_from=today, public_from=today))
    reg = add(Registration(full_name='N', whatsapp='1', email=u.email))
    add(ParentLink(student_id=u.id, label='Mum', token_hash=f'h{u.id}'), IntakeSignup(intake_id=intake.id, registration_id=reg.id, user_id=u.id))
    add(WatchLog(student_id=u.id, recording_id=rec.id), Submission(assignment_id=work.id, student_id=u.id, filename=name),
        Submission(assignment_id=work.id, student_id=other.id, filename=f'del_{other.id}.py'),
        SessionParticipant(session_id=meet.id, student_id=u.id), Notification(user_id=u.id, message='N'),
        Certificate(student_id=u.id, course_id=cid, cert_number=f'CC-TEST-{u.id}'),
        QuizAnswer(attempt_id=attempt.id), DiscussionReply(post_id=post.id, author_id=other.id, body='r'),
        DiscussionReply(post_id=theirs.id, author_id=u.id, body='r'), PostUpvote(post_id=theirs.id, user_id=u.id),
        PostUpvote(post_id=post.id, user_id=other.id), LastLesson(student_id=u.id, course_id=cid, material_id=mat.id),
        MaterialProgress(student_id=u.id, material_id=mat.id),
        PortfolioProject(user_id=u.id, course_id=cid, title='P', image=f'del_{u.id}.jpg'),
        WorkshopFeedback(run_id=run.id, attendee_id=seat.id, event_rating=5))
    db.session.commit()
    return name, run.id, theirs.id


def pointing_at(uid):
    found = {}
    for table in db.metadata.tables.values():
        for fk in table.foreign_keys:
            if fk.column.table.name == 'users' and fk.parent.name not in STAFF:
                n = db.session.query(table).filter(fk.parent == uid).count()
                found[f'{table.name}.{fk.parent.name}'] = n
    return found


def test_delete_removes_every_record_and_keeps_others(admin, course):
    u, other = make_user(course=course), make_user(course=course)
    uid, oid = u.id, other.id
    issue(admin, u)
    login(u), login(other)
    mark(u, course, s1='present'), mark(other, course, s1='present')
    name, run_id, their_post = fill(u, other, course)
    before = pointing_at(uid)
    # Rewards and confirmed lessons have their own tests. A new table must be added to fill() too.
    assert {k for k, n in before.items() if not n} == {
        'lesson_reconciliations.student_id', 'reward_transactions.user_id', 'referral_codes.user_id',
        'referrals.referrer_id', 'reward_redemptions.user_id'}
    folder = os.path.join(app.config['UPLOAD_FOLDER'], 'submissions')
    os.makedirs(folder, exist_ok=True)
    paths = [os.path.join(folder, f'del_{i}.py') for i in (uid, oid)]
    for p in paths:
        open(p, 'w').close()
    try:
        r = admin.delete(f'/api/admin/students/{uid}')
        assert r.status_code == 200, r.json
        assert [os.path.exists(p) for p in paths] == [False, True]
    finally:
        for p in paths:
            if os.path.exists(p):
                os.remove(p)
    db.session.expire_all()
    assert db.session.get(User, uid) is None and not any(pointing_at(uid).values())
    assert WorkshopFeedback.query.filter_by(run_id=run_id).one().attendee_id is None
    kept = pointing_at(oid)
    for col in ('enrollments.student_id', 'attendance.student_id', 'submissions.student_id', 'login_logs.user_id'):
        assert kept[col] == 1, col
    assert db.session.get(DiscussionPost, their_post) and login(other).get('/api/auth/me').status_code == 200


def test_only_students_can_be_deleted_here(admin):
    for role in ('teacher', 'admin'):
        u = make_user(role=role)
        assert admin.delete(f'/api/admin/students/{u.id}').status_code == 403
        assert db.session.get(User, u.id)
