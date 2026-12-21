"""Moving students of one course between its classes."""
from datetime import datetime, timedelta

from conftest import admin, course, login, make_user  # noqa: F401 (fixtures)
from models import db, Attendance, Certificate, Cohort, Course, Enrollment


def move(client, course, users, **to):
    return client.post(f'/api/admin/courses/{course.id}/move-class',
                       json={'student_ids': [u.id for u in users], **to})


def place(u):
    db.session.expire_all()
    c = Enrollment.query.filter_by(student_id=u.id).one().cohort
    return c and c.name


def enrolled_weeks_ago(u, weeks):
    Enrollment.query.filter_by(student_id=u.id).update({'enrolled_at': datetime.utcnow() - timedelta(days=7 * weeks + 1)})
    db.session.commit()


def test_new_class_moves_only_the_chosen_students(admin, course):
    a, b, other = (make_user(course=course) for _ in range(3))
    enrolled_weeks_ago(a, 2)
    enrolled_weeks_ago(b, 5)
    db.session.add_all([Attendance(student_id=a.id, course_id=course.id, session=1, status='present'),
                        Certificate(student_id=a.id, course_id=course.id, cert_number='MV-1')])
    db.session.commit()
    r = move(admin, course, [a, b], new_name=' Foon Yew ')
    assert r.json == {'moved': 2, 'session': 6, 'behind': 0}      # the furthest student's session
    assert (place(a), place(b), place(other)) == ('Foon Yew', 'Foon Yew', None)
    assert Attendance.query.filter_by(student_id=a.id).count() == Certificate.query.filter_by(student_id=a.id).count() == 1
    assert Enrollment.query.filter_by(student_id=a.id).one().payment_status == 'paid'
    assert move(admin, course, [other], new_name='foon yew').status_code == 409


def test_existing_class_and_no_class(admin, course):
    u = make_user(course=course)
    enrolled_weeks_ago(u, 3)
    c = Cohort(course_id=course.id, name='Early', current_session=1)
    db.session.add(c)
    db.session.commit()
    assert move(admin, course, [u], cohort_id=c.id).json == {'moved': 1, 'session': 1, 'behind': 1}
    assert place(u) == 'Early'
    assert move(admin, course, [u], cohort_id=None).json['session'] is None and place(u) is None


def test_refusals_change_nothing(admin, course):
    u, stranger = make_user(course=course), make_user()
    elsewhere = Course(title='Other course')
    db.session.add(elsewhere)
    db.session.flush()
    c = Cohort(course_id=elsewhere.id, name='Elsewhere')
    db.session.add(c)
    db.session.commit()
    assert move(admin, course, [u, stranger], new_name='X').status_code == 409
    assert move(admin, course, [u], cohort_id=c.id).status_code == 404
    assert move(admin, course, [], new_name='X').status_code == 400
    assert move(login(make_user(role='teacher')), course, [u], new_name='X').status_code in (302, 401, 403)
    assert place(u) is None and Cohort.query.filter_by(name='X').count() == 0
