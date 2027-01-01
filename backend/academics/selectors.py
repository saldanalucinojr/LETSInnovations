from collections import Counter
from decimal import ROUND_HALF_UP, Decimal

from django.http import Http404

from accounts.models import User
from accounts.roles import TEACHER
from cashier.models import GRADE_LEVELS, Student

from django.db.models import Q

from .models import Grade, Section, SectionSubject, SchoolYear, Subject, TimetableSlot


def years_of(school_id):
    return SchoolYear.objects.filter(school_id=school_id)


def previous_year_with_sections(school_id, year):
    """The latest school year before this one that has sections, or None."""
    return years_of(school_id).filter(name__lt=year.name, sections__isnull=False).order_by("-name").first()


def sections_of(school_id):
    return (Section.objects.filter(school_id=school_id).select_related("adviser")
            .prefetch_related("subjects__subject", "subjects__teacher"))


def section_subjects(school_id, section_id):
    return SectionSubject.objects.filter(school_id=school_id, section_id=section_id).select_related("subject", "teacher")


def student_grades(student):
    """One (subject link, {quarter: score}) per subject of the student's section, and per subject they have grades in from earlier."""
    related = ("section__school_year", "subject", "teacher")
    links = SectionSubject.objects.filter(school_id=student.school_id).select_related(*related)
    scores = {}
    for g in Grade.objects.filter(school_id=student.school_id, student=student):
        scores.setdefault(g.section_subject_id, {})[g.quarter] = str(g.score)
    mine = links.filter(Q(pk__in=scores) | Q(section_id=student.section_id)) if student.section_id else links.filter(pk__in=scores)
    return [(link, scores.get(link.pk, {})) for link in mine.order_by("-section__school_year__name", "section_id", "subject__name")]


def subjects_of(school_id):
    return Subject.objects.filter(school_id=school_id)


def teachers_of(school_id):
    return User.objects.filter(school_id=school_id, groups__name=TEACHER).order_by("name", "id")


def _get(qs, pk):
    try:
        return qs.get(pk=pk)
    except qs.model.DoesNotExist:
        raise Http404


def get_year_or_404(school_id, pk):
    return _get(years_of(school_id), pk)


def get_section_or_404(school_id, pk):
    return _get(Section.objects.filter(school_id=school_id), pk)


def get_subject_or_404(school_id, pk):
    return _get(subjects_of(school_id), pk)


def get_section_subject_or_404(school_id, pk):
    return _get(SectionSubject.objects.filter(school_id=school_id).select_related("section", "subject", "teacher"), pk)


def slots_of(school_id):
    return TimetableSlot.objects.filter(school_id=school_id).select_related(
        "section_subject__subject", "section_subject__teacher", "section_subject__section")


def teacher_slots(school_id, teacher_id):
    return slots_of(school_id).filter(section_subject__teacher_id=teacher_id)


def section_slots(school_id, section_id):
    return slots_of(school_id).filter(section_subject__section_id=section_id)


def get_slot_or_404(school_id, pk):
    return _get(slots_of(school_id), pk)


def teacher_scope(school_id, teacher_id):
    """Where a teacher works: the sections they advise, and the subjects they teach in each section."""
    advising = set(Section.objects.filter(school_id=school_id, adviser_id=teacher_id).values_list("id", flat=True))
    teaching = {}
    for link in SectionSubject.objects.filter(school_id=school_id, teacher_id=teacher_id).select_related("subject"):
        teaching.setdefault(link.section_id, []).append(link.subject.name)
    return advising, teaching


def teacher_links(school_id, teacher_id):
    return SectionSubject.objects.filter(school_id=school_id, teacher_id=teacher_id).select_related("section__school_year", "subject")


def grades_of(link):
    return Grade.objects.filter(section_subject=link)


PASSING_GRADE = 75
RESULTS = ("passed", "failed", "incomplete")
HONOR_PLACES = 10


def _final_grade(quarters):
    """A subject's grade for the year: the mean of its four quarters, rounded half up."""
    return int((sum(quarters) / Decimal(4)).quantize(Decimal("1"), ROUND_HALF_UP))


def honor_students(school_id, teacher_id):
    """The top students of the current section this teacher advises, for each quarter and the whole year. None when they advise no section.
    Every subject counts the same. A student with a missing grade is not ranked but counted as waiting, and one grade below 75 leaves them out.
    Students with the same average share a rank, and all of those at the last place are kept."""
    section = Section.objects.filter(school_id=school_id, adviser_id=teacher_id, school_year__is_current=True).first()
    if section is None:
        return None
    links = list(section_subjects(school_id, section.pk).values_list("pk", flat=True))
    students = list(Student.objects.filter(school_id=school_id, section=section, status=Student.Status.ACTIVE))
    scores = {(student, link, quarter): score for student, link, quarter, score in
              Grade.objects.filter(school_id=school_id, section_subject__in=links, student__in=students)
              .values_list("student_id", "section_subject_id", "quarter", "score")}

    def period(quarters):
        averages, waiting = [], 0
        for s in students:
            marks = [[scores.get((s.pk, link, q)) for q in quarters] for link in links]
            if not marks or any(score is None for subject in marks for score in subject):
                waiting += 1
                continue
            if min(_final_grade(m) if len(m) == 4 else m[0] for m in marks) < PASSING_GRADE:
                continue
            total = sum(score for subject in marks for score in subject)
            averages.append(((total / (len(links) * len(quarters))).quantize(Decimal("0.01"), ROUND_HALF_UP), s.name))
        averages.sort(key=lambda a: (-a[0], a[1].casefold()))
        values = [a for a, _ in averages]
        ranked = [{"rank": values.index(a) + 1, "name": name, "average": str(a)} for a, name in averages]
        return {"ranked": [r for r in ranked if r["rank"] <= HONOR_PLACES], "waiting": waiting}

    return {"section_name": f"{section.grade_level} {section.name}", "students": len(students), "subjects": len(links),
            "latest_quarter": max((q for _, _, q in scores), default=1),
            "periods": {**{str(q): period([q]) for q in range(1, 5)}, "year": period([1, 2, 3, 4])}}


def grade_report(school_id, year):
    """Who passed, failed or is incomplete in one school year, for active students.
    A subject's grade is the mean of its four quarters, rounded half up. One subject below 75 fails the student.
    Any missing quarter makes the student incomplete. A student with no subjects that year is left out."""
    sections = {s.id: s for s in Section.objects.filter(school_id=school_id, school_year=year)}
    subjects = {}  # section id -> its subject links
    for link in SectionSubject.objects.filter(school_id=school_id, section_id__in=sections).select_related("subject"):
        subjects.setdefault(link.section_id, []).append(link)
    scores, sat_in = {}, {}  # (student, link) -> quarter scores; student -> sections they have grades in
    rows = Grade.objects.filter(school_id=school_id, section_subject__section_id__in=sections)
    for student, link, section, score in rows.values_list("student_id", "section_subject_id", "section_subject__section_id", "score"):
        scores.setdefault((student, link), []).append(score)
        sat_in.setdefault(student, Counter())[section] += 1

    totals = dict.fromkeys(RESULTS, 0)
    by_section, failed = {}, []
    for s in Student.objects.filter(school_id=school_id, status=Student.Status.ACTIVE):
        # The section they sit in now, or, for an earlier year, the one most of their grades of that year are in.
        sid = s.section_id if s.section_id in sections else next((k for k, _ in sat_in.get(s.id, Counter()).most_common(1)), None)
        if sid not in subjects:
            continue
        marks, complete = [], True
        for link in subjects[sid]:
            quarters = scores.get((s.id, link.id), [])
            if len(quarters) < 4:
                complete = False
                break
            marks.append((link.subject.name, _final_grade(quarters)))
        low = [{"name": n, "grade": g} for n, g in marks if g < PASSING_GRADE]
        result = "incomplete" if not complete else "failed" if low else "passed"
        totals[result] += 1
        by_section.setdefault(sid, dict.fromkeys(RESULTS, 0))[result] += 1
        if result == "failed":
            failed.append({"student_no": s.student_no, "name": s.name, "grade_level": sections[sid].grade_level,
                           "section": sections[sid].name, "subjects": low})

    order = {g: i for i, g in enumerate(GRADE_LEVELS)}
    rank = lambda grade_level: order.get(grade_level, len(order))
    return {
        "school_year": year.name, "totals": totals,
        "sections": [{"grade_level": sections[k].grade_level, "section": sections[k].name, **v}
                     for k, v in sorted(by_section.items(), key=lambda kv: (rank(sections[kv[0]].grade_level), sections[kv[0]].name))],
        "failed": sorted(failed, key=lambda f: (rank(f["grade_level"]), f["section"], f["name"])),
    }
