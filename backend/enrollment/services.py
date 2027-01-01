import re
import secrets
import unicodedata
from datetime import timedelta

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction
from django.http import Http404
from django.utils import timezone

from academics.selectors import years_of
from academics.services import create_section
from accounts import roles, selectors as account_selectors
from accounts.models import User
from accounts.services import record_event, reset_user_password
from cashier import services as cashier_services
from cashier.models import Student
from schools.models import School

from .models import NO_LRN_GRADES, SHARED_FIELDS, Application, StudentDetails
from .selectors import CORE_FIELDS, enrolled_for, enrollment_year, is_open

MAX_PENDING = 500  # per school, so a flood of false applications stops somewhere
KEEP_REJECTED = timedelta(days=7)


class RegistrationClosed(Exception):
    pass


class TooManyPending(Exception):
    pass


class AlreadyRejected(Exception):
    pass


class LrnMissing(Exception):
    pass


class LrnTaken(Exception):
    pass


class SectionGradeMismatch(Exception):
    pass


class AlreadyApplied(Exception):
    """An old student has one registration waiting at a time."""


class AlreadyEnrolled(Exception):
    """Their registration for this school year was approved."""


def purge_rejected():
    """shortcut: runs when applications are listed or sent, use a scheduled job when the project has one."""
    Application.objects.filter(status=Application.Status.REJECTED, decided_at__lt=timezone.now() - KEEP_REJECTED).delete()


def new_transaction_no():
    """Six random digits: easy to read out, and it does not show how many registrations a school has."""
    return str(100000 + secrets.randbelow(900000))


@transaction.atomic
def submit_application(*, school, data, walk_in=False):
    """The school comes from the link, or from the signed-in staff for a walk-in, never from what the applicant typed.
    Staff can take a walk-in while online registration is closed or full."""
    purge_rejected()
    school = School.objects.select_for_update().get(pk=school.pk)  # one at a time, so the limit below holds
    if not walk_in and not is_open(school):
        raise RegistrationClosed
    if not walk_in and Application.objects.filter(school=school, status=Application.Status.PENDING).count() >= MAX_PENDING:
        raise TooManyPending
    if data.get("student") and Application.objects.filter(school=school, student=data["student"], status=Application.Status.PENDING).exists():
        raise AlreadyApplied
    year = enrollment_year(school)
    if data.get("student") and enrolled_for(data["student"], year):
        raise AlreadyEnrolled
    number = new_transaction_no()
    # A pupil without an LRN keeps this as their student number, so it must differ from those too.
    while Application.objects.filter(school=school, transaction_no=number).exists() or Student.objects.filter(school=school, student_no=number).exists():
        number = new_transaction_no()
    if data.get("password"):
        data = {**data, "password": make_password(data["password"])}
    return Application.objects.create(school=school, transaction_no=number, consent_at=timezone.now(), school_year=year, **data)


def _lock_pending(school_id, pk):
    application = Application.objects.select_for_update().filter(school_id=school_id, pk=pk).first()
    if application is None:
        raise Http404
    if application.status != Application.Status.PENDING:
        raise AlreadyRejected
    return application


@transaction.atomic
def update_application(*, actor, pk, data):
    application = _lock_pending(actor.school_id, pk)
    for key, value in data.items():
        setattr(application, key, value)
    application.save(update_fields=list(data) or None)
    return application


@transaction.atomic
def approve_application(*, actor, pk, section=None, username="", password=""):
    """The locked application becomes one student with their details and a log in, and is then removed.
    The LRN is the student number; a kindergarten pupil without one uses the transaction number until staff enter it.
    They log in with the username and password they chose, unless staff typed another here.
    An old student keeps their record and log in: see _promote."""
    a = _lock_pending(actor.school_id, pk)
    if section and section.grade_level != a.grade:
        raise SectionGradeMismatch
    if not a.lrn and a.grade not in NO_LRN_GRADES:  # sent before the LRN was required
        raise LrnMissing
    if a.student_id:
        return _promote(actor, a, section)
    try:
        with transaction.atomic():
            student = cashier_services.create_student(
                actor=actor, student_no=a.lrn or a.transaction_no, section=section,
                **{k: getattr(a, k) for k in ("name", "first_name", "middle_name", "last_name", "grade", "contact_number", "guardian_name", "guardian_phone")})
    except IntegrityError:  # student numbers are unique in a school
        raise LrnTaken
    StudentDetails.objects.create(student=student, **{k: getattr(a, k) for k in SHARED_FIELDS}, **_approval(a))
    cashier_services.give_login(actor=actor, student=student, username=username or a.username, password=password, password_hash=a.password)
    a.delete()
    record_event(actor, f"{student.name} was approved as a student of {actor.school.name}", actor.school)
    return student


def _approval(a):
    """What the student keeps of an application once it is approved and removed."""
    return {"enrolled_at": timezone.now(), "enrolled_year": a.school_year,
            "enrolled_grade": a.grade, "enrolled_transaction_no": a.transaction_no}


def _promote(actor, a, section):
    """Move an old student to the grade level in their application and save the details they updated.
    A section belongs to one grade level, so the old section is cleared unless a new one was chosen."""
    student = Student.objects.select_for_update().get(pk=a.student_id, school_id=actor.school_id)
    old = student.grade
    cashier_services.update_student(student=student, data={
        "grade": a.grade, "section": section, **{k: getattr(a, k) for k in CORE_FIELDS}})
    # The agreement first given, often by a parent, stays on file: a later one by the student does not replace it.
    first = StudentDetails.objects.filter(student=student, consent_at__isnull=False).exists()
    save_details(student=student, data={k: getattr(a, k) for k in SHARED_FIELDS if not (first and k.startswith("consent"))} | _approval(a))
    a.delete()
    record_event(actor, f"{student.name} moved from {old or 'no grade'} to {student.grade} at {actor.school.name}", actor.school)
    return student


@transaction.atomic
def reject_application(*, actor, pk, reason):
    a = _lock_pending(actor.school_id, pk)
    a.status, a.reason, a.decided_by, a.decided_at = Application.Status.REJECTED, reason, actor, timezone.now()
    a.save(update_fields=["status", "reason", "decided_by", "decided_at"])
    # No name here: the log outlives the application, which is deleted after a week.
    record_event(actor, f"A student registration was rejected at {actor.school.name}", actor.school)
    return a


@transaction.atomic
def save_details(*, student, data):
    """For a student who came through registration, the student number follows the LRN when it is added or corrected.
    The log in name stays, so the student can still sign in. Students added by hand keep the number the school gave them."""
    old, lrn = StudentDetails.objects.filter(student=student).first(), data.get("lrn")
    if lrn and old and old.consent_at and old.lrn in ("", student.student_no) and lrn != student.student_no:
        student.student_no = lrn
        try:
            with transaction.atomic():
                student.save(update_fields=["student_no"])
        except IntegrityError:
            raise LrnTaken
    if old and old.kind == StudentDetails.Kind.TRANSFEREE and data.get("kind") == StudentDetails.Kind.OLD:
        data = {**data, "transferred_from": old.previous_school or "another school"}
    details, _ = StudentDetails.objects.update_or_create(student=student, defaults=data)
    return details


class ListRefused(Exception):
    """problems: [(position in the list, counted from 0; what is wrong with it)]."""

    def __init__(self, problems):
        self.problems = problems


class NoOpenYear(Exception):
    """The school has no current school year, or it is closed."""


def _plain(text):
    """Small letters and digits only: "Dela Cruz" is delacruz, "Niña" is nina."""
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower())


def _usernames(school, rows):
    """lastname.firstname for each row, with a number when it is taken: santos.maria, santos.maria2."""
    ending = f".demo-{school.pk}" if school.is_demo else ""  # a visitor of a demo never takes the name of a real person
    bases = [f"{_plain(r['last_name']) or 'student'}.{_plain(r['first_name']) or 'student'}"[:36 - len(ending)] for r in rows]
    names, used, waiting, n = [None] * len(rows), set(), range(len(rows)), 1
    while waiting:
        tries = {i: f"{bases[i]}{n if n > 1 else ''}{ending}" for i in waiting}
        used |= account_selectors.logins_taken(set(tries.values()))
        for i, name in tries.items():
            if name not in used:
                names[i] = name
                used.add(name)
        waiting, n = [i for i in waiting if names[i] is None], n + 1
    return names


@transaction.atomic
def import_students(*, actor, rows, save):
    """Add the students of an uploaded list to the current school year, with a log in but no password. All or nothing, and with save
    off only a check. A student already on file is skipped and never changed: found by LRN, or by name and grade level when
    the list or the record has no LRN."""
    school = School.objects.select_for_update().get(pk=actor.school_id)  # no one can take the same LRN meanwhile
    year = years_of(school.pk).filter(is_current=True, is_closed=False).first()
    if year is None:
        raise NoOpenYear
    person = lambda name, grade: (" ".join(name.lower().split()), grade)
    lrns, numbers, people, no_lrn = set(), set(), set(), set()
    for number, name, grade, lrn in Student.objects.filter(school=school).values_list("student_no", "name", "grade", "details__lrn"):
        numbers.add(number)
        people.add(person(name, grade))
        if known := {n for n in (lrn, number) if re.fullmatch(r"[0-9]{12}", n or "")}:
            lrns |= known
        else:
            no_lrn.add(person(name, grade))

    listed, problems, on_file, new = set(), [], [], []
    for n, row in enumerate(rows):
        who = person(row["name"], row["grade"])
        key = row["lrn"] or who
        if key in listed:
            problems.append((n, f"{row['lrn'] or row['name']} is in the list twice."))
        listed.add(key)
        if row["lrn"] in lrns or who in (no_lrn if row["lrn"] else people):
            on_file.append(n)
        else:
            new.append(row)
    if problems:
        raise ListRefused(problems)

    sections = {(s.grade_level, s.name.lower()): s for s in year.sections.all()}
    missing = {}
    for row in new:
        key = (row["grade"], row["section"].lower())
        if row["section"] and key not in sections:
            missing.setdefault(key, row["section"])
    result = {"added": len(new), "on_file": on_file, "new_sections": [f"{grade} {name}" for (grade, _), name in missing.items()]}
    if not save:
        return result

    for (grade, key), name in missing.items():
        sections[grade, key] = create_section(actor=actor, school_year=year, grade_level=grade, name=name)
    names = ("name", "first_name", "middle_name", "last_name")
    users = User.objects.bulk_create([User(email=login, password=make_password(None), school=school, status=User.Status.INVITED, **{k: row[k] for k in names})
                                      for login, row in zip(_usernames(school, new), new)], batch_size=500)
    role, in_role = Group.objects.get(name=roles.STUDENT), User.groups.through
    in_role.objects.bulk_create([in_role(user=user, group=role) for user in users], batch_size=500)
    numbers |= set(Application.objects.filter(school=school).values_list("transaction_no", flat=True))
    students, details, now = [], [], timezone.now()
    for user, row in zip(users, new):
        while (number := new_transaction_no()) in numbers:
            pass
        numbers.add(number)
        student = Student(school=school, user=user, student_no=row["lrn"] or number, grade=row["grade"], section=sections.get((row["grade"], row["section"].lower())),
                          guardian_name=row["guardian_name"], guardian_phone=row.get("guardian_phone", ""), **{k: row[k] for k in names})
        students.append(student)
        # Already enrolled this school year, so their own page offers the next one and not this one.
        details.append(StudentDetails(student=student, kind=StudentDetails.Kind.OLD, enrolled_at=now, enrolled_year=year.name, enrolled_grade=row["grade"],
                                      enrolled_transaction_no=number, **{k: row[k] for k in ("lrn", "name_extension", "birth_date", "sex", "address")}))
    Student.objects.bulk_create(students, batch_size=500)
    StudentDetails.objects.bulk_create(details, batch_size=500)
    record_event(actor, f"{actor.name} uploaded a student list: {len(new)} added, {len(on_file)} already in the system. "
                        "They confirmed that the school has permission from the students or their parents.", school)
    return result


def give_student_password(*, actor, student):
    """A new password such as santos-4821, returned once. The old one and every open session stop working."""
    last = _plain(student.last_name or student.name.split(",")[0]) or "student"
    password = f"{last}-{secrets.randbelow(10000):04}"
    reset_user_password(actor=actor, user=student.user, password=password)
    return password
