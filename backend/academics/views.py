from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsParent, IsRegistrar, IsSchoolAdmin, IsStudent, IsTeacher
from cashier import selectors as cashier_selectors

from . import selectors, services
from .serializers import (GradeWriteSerializer, SectionSerializer, SectionStudentsSerializer, SectionSubjectSerializer, SectionSubjectWriteSerializer, SectionWriteSerializer,
                          SlotSerializer, SlotWriteSerializer, SubjectSerializer, SubjectWriteSerializer, YearSerializer, YearWriteSerializer)

IN_USE = status.HTTP_400_BAD_REQUEST


def _ctx(request, **extra):
    return {"school_id": request.user.school_id, **extra}


def _valid(serializer_class, request, partial=False, **ctx):
    s = serializer_class(data=request.data, partial=partial, context=_ctx(request, **ctx))
    s.is_valid(raise_exception=True)
    return s.validated_data


class AcademicsView(APIView):
    """Everything the Academics screen shows, in one call."""

    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=None)
    def get(self, request):
        sid = request.user.school_id
        return Response({
            "years": YearSerializer(selectors.years_of(sid), many=True).data,
            "sections": SectionSerializer(selectors.sections_of(sid), many=True).data,
            "subjects": SubjectSerializer(selectors.subjects_of(sid), many=True).data,
            "slots": SlotSerializer(selectors.slots_of(sid), many=True).data,
        })


class YearsView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=YearWriteSerializer, responses={201: YearSerializer})
    def post(self, request):
        try:
            year = services.create_year(actor=request.user, **_valid(YearWriteSerializer, request))
        except services.InUse as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(YearSerializer(year).data, status=status.HTTP_201_CREATED)


class YearDetailView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=YearWriteSerializer, responses=YearSerializer)
    def patch(self, request, pk):
        year = selectors.get_year_or_404(request.user.school_id, pk)
        data = _valid(YearWriteSerializer, request, partial=True, exclude_id=year.pk)
        return Response(YearSerializer(services.update_year(actor=request.user, year=year, data=data)).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        year = selectors.get_year_or_404(request.user.school_id, pk)
        try:
            services.delete_year(actor=request.user, year=year)
        except services.InUse as e:
            return Response({"detail": str(e)}, status=IN_USE)
        return Response(status=status.HTTP_204_NO_CONTENT)


class YearCloseView(APIView):
    """POST closes the current school year; DELETE reopens it."""

    permission_classes = [IsSchoolAdmin]

    def _run(self, request, pk, action):
        year = selectors.get_year_or_404(request.user.school_id, pk)
        try:
            year = action(actor=request.user, year=year)
        except services.InUse as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(YearSerializer(year).data)

    @extend_schema(request=None, responses={200: YearSerializer, 400: None, 404: None})
    def post(self, request, pk):
        return self._run(request, pk, services.close_year)

    @extend_schema(responses={200: YearSerializer, 400: None, 404: None})
    def delete(self, request, pk):
        return self._run(request, pk, services.reopen_year)


class YearCopyView(APIView):
    """Copy the previous school year's sections and subjects into this one."""

    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=None, responses={201: None, 400: None, 404: None})
    def post(self, request, pk):
        year = selectors.get_year_or_404(request.user.school_id, pk)
        try:
            source, sections, subjects = services.copy_year(actor=request.user, year=year)
        except services.InUse as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"from": source.name, "sections": sections, "subjects": subjects}, status=status.HTTP_201_CREATED)


class SectionsView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=SectionWriteSerializer, responses={201: SectionSerializer})
    def post(self, request):
        section = services.create_section(actor=request.user, **_valid(SectionWriteSerializer, request))
        return Response(SectionSerializer(section).data, status=status.HTTP_201_CREATED)


class SectionDetailView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=SectionWriteSerializer, responses=SectionSerializer)
    def patch(self, request, pk):
        section = selectors.get_section_or_404(request.user.school_id, pk)
        data = _valid(SectionWriteSerializer, request, partial=True, section=section)
        return Response(SectionSerializer(services.update_section(actor=request.user, section=section, data=data)).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        try:
            services.delete_section(actor=request.user, section=selectors.get_section_or_404(request.user.school_id, pk))
        except services.InUse as e:
            return Response({"detail": str(e)}, status=IN_USE)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SectionStudentsView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=SectionStudentsSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        section = selectors.get_section_or_404(request.user.school_id, pk)
        students = _valid(SectionStudentsSerializer, request, section=section)["students"]
        return Response({"added": services.add_students(actor=request.user, section=section, students=students)})


class SubjectsView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=SubjectWriteSerializer, responses={201: SubjectSerializer})
    def post(self, request):
        subject = services.create_subject(actor=request.user, **_valid(SubjectWriteSerializer, request))
        return Response(SubjectSerializer(subject).data, status=status.HTTP_201_CREATED)


class SubjectDetailView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=SubjectWriteSerializer, responses=SubjectSerializer)
    def patch(self, request, pk):
        subject = selectors.get_subject_or_404(request.user.school_id, pk)
        data = _valid(SubjectWriteSerializer, request, exclude_id=subject.pk)
        return Response(SubjectSerializer(services.update_subject(actor=request.user, subject=subject, data=data)).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        try:
            services.delete_subject(actor=request.user, subject=selectors.get_subject_or_404(request.user.school_id, pk))
        except services.InUse as e:
            return Response({"detail": str(e)}, status=IN_USE)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SectionSubjectsView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=SectionSubjectWriteSerializer, responses={201: SectionSubjectSerializer})
    def post(self, request):
        data = _valid(SectionSubjectWriteSerializer, request, creating=True)
        link = services.add_section_subject(actor=request.user, **data)
        return Response(SectionSubjectSerializer(link).data, status=status.HTTP_201_CREATED)


class SectionSubjectDetailView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=SectionSubjectWriteSerializer, responses=SectionSubjectSerializer)
    def patch(self, request, pk):
        link = selectors.get_section_subject_or_404(request.user.school_id, pk)
        data = _valid(SectionSubjectWriteSerializer, request, partial=True)
        try:
            link = services.update_section_subject(actor=request.user, link=link, data=data)
        except services.Conflict as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(SectionSubjectSerializer(link).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        try:
            services.remove_section_subject(actor=request.user, link=selectors.get_section_subject_or_404(request.user.school_id, pk))
        except services.InUse as e:
            return Response({"detail": str(e)}, status=IN_USE)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _conflict(e):
    return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)


class SlotsView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=SlotWriteSerializer, responses={201: SlotSerializer(many=True)})
    def post(self, request):
        data = _valid(SlotWriteSerializer, request)
        try:
            slots = services.create_slots(actor=request.user, **data)
        except services.Conflict as e:
            return _conflict(e)
        ids = {s.pk for s in slots}
        added = [s for s in selectors.slots_of(request.user.school_id) if s.pk in ids]
        return Response(SlotSerializer(added, many=True).data, status=status.HTTP_201_CREATED)


class SlotDetailView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=SlotWriteSerializer, responses=SlotSerializer)
    def patch(self, request, pk):
        slot = selectors.get_slot_or_404(request.user.school_id, pk)
        data = _valid(SlotWriteSerializer, request, partial=True, slot=slot)
        try:
            services.update_slot(actor=request.user, slot=slot, data=data)
        except services.Conflict as e:
            return _conflict(e)
        return Response(SlotSerializer(selectors.get_slot_or_404(request.user.school_id, pk)).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        services.delete_slot(actor=request.user, slot=selectors.get_slot_or_404(request.user.school_id, pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---- what teachers, students and parents see: always read from the one master timetable ----
class TeacherTimetableView(APIView):
    """Only the periods of the subjects this teacher is assigned to, in whichever sections."""

    permission_classes = [IsTeacher]

    @extend_schema(responses=SlotSerializer(many=True))
    def get(self, request):
        return Response(SlotSerializer(selectors.teacher_slots(request.user.school_id, request.user.pk), many=True).data)


def _child_timetable(student):
    slots = selectors.section_slots(student.school_id, student.section_id) if student.section_id else []
    return {"student_id": student.pk, "name": student.name, "section": f"{student.section.grade_level} {student.section.name}" if student.section_id else None,
            "slots": SlotSerializer(slots, many=True).data}


class StudentSubjectsView(APIView):
    """The subjects of the student's own section and who teaches each. No id is taken from the request."""

    permission_classes = [IsStudent]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        student = cashier_selectors.student_of_user(request.user.school_id, request.user.pk)
        if student is None:
            return Response({"detail": "Your school has not linked a student record to this account yet."}, status=status.HTTP_404_NOT_FOUND)
        section = student.section
        links = selectors.section_subjects(student.school_id, section.pk) if section else []
        periods = {}
        for slot in selectors.section_slots(student.school_id, section.pk) if section else []:
            periods.setdefault(slot.section_subject_id, []).append({"day": slot.day, "start_time": f"{slot.start_time:%H:%M}", "end_time": f"{slot.end_time:%H:%M}"})
        return Response({"section": f"{section.grade_level} {section.name}" if section else None,
                         "adviser": section.adviser.name if section and section.adviser else None,
                         "subjects": [{"subject_name": l.subject.name, "teacher_name": l.teacher.name if l.teacher else None, "periods": periods.get(l.pk, [])} for l in links]})


class StudentGradesView(APIView):
    """The student's own grades, latest school year first. No id is taken from the request."""

    permission_classes = [IsStudent]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        student = cashier_selectors.student_of_user(request.user.school_id, request.user.pk)
        if student is None:
            return Response({"detail": "Your school has not linked a student record to this account yet."}, status=status.HTTP_404_NOT_FOUND)
        sections = {}
        for link, grades in selectors.student_grades(student):
            section = link.section
            sections.setdefault(section.pk, {"section": f"{section.grade_level} {section.name}", "school_year": section.school_year.name, "subjects": []})["subjects"].append(
                {"subject_name": link.subject.name, "teacher_name": link.teacher.name if link.teacher else None, "grades": grades})
        return Response(list(sections.values()))


class StudentTimetableView(APIView):
    permission_classes = [IsStudent]

    @extend_schema(responses=None)
    def get(self, request):
        student = cashier_selectors.student_of_user(request.user.school_id, request.user.pk)
        if student is None:
            return Response({"detail": "Your school has not linked a student record to this account yet."}, status=status.HTTP_404_NOT_FOUND)
        return Response(_child_timetable(student))


class ChildrenTimetableView(APIView):
    permission_classes = [IsParent]

    @extend_schema(responses=None)
    def get(self, request):
        return Response([_child_timetable(s) for s in cashier_selectors.children_of(request.user.school_id, request.user.pk)])


class TeacherClassesView(APIView):
    """The classes a teacher gives grades in: one per subject the school assigned to them, with the section's students."""

    permission_classes = [IsTeacher]

    @extend_schema(responses=None)
    def get(self, request):
        links = list(selectors.teacher_links(request.user.school_id, request.user.pk))
        return Response([{"id": l.id, "section": l.section_id, "section_name": f"{l.section.grade_level} {l.section.name}", "subject_name": l.subject.name,
                          "school_year": l.section.school_year.name, "is_current": l.section.school_year.is_current} for l in links])


class TeacherMyClassesView(APIView):
    """Everything the school admin assigned to this teacher: the sections they advise and each subject they teach in a section."""

    permission_classes = [IsTeacher]

    @extend_schema(responses=None)
    def get(self, request):
        from django.db.models import Count, Q

        sid, tid = request.user.school_id, request.user.pk
        counts = dict(cashier_selectors.students_of(sid).filter(status="Active").values_list("section_id").annotate(n=Count("id")))
        mine = selectors.sections_of(sid).select_related("school_year")
        advisory = [{"section": s.id, "section_name": f"{s.grade_level} {s.name}", "grade_level": s.grade_level, "school_year": s.school_year.name,
                     "is_current": s.school_year.is_current, "students": counts.get(s.id, 0)} for s in mine.filter(adviser_id=tid)]
        slots = {}
        for p in selectors.teacher_slots(sid, tid):
            slots.setdefault(p.section_subject_id, []).append({"day": p.day, "start_time": p.start_time.strftime("%H:%M"), "end_time": p.end_time.strftime("%H:%M"), "room": p.room})
        classes = [{"id": l.id, "section": l.section_id, "section_name": f"{l.section.grade_level} {l.section.name}", "grade_level": l.section.grade_level,
                    "subject_name": l.subject.name, "school_year": l.section.school_year.name, "is_current": l.section.school_year.is_current,
                    "students": counts.get(l.section_id, 0), "periods": slots.get(l.id, [])} for l in selectors.teacher_links(sid, tid)]
        return Response({"advisory": advisory, "classes": classes})


class TeacherHonorsView(APIView):
    """The top students of the section this teacher advises. Rank, name and average only: never the grades other teachers gave in each subject."""

    permission_classes = [IsTeacher]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response({"advisory": selectors.honor_students(request.user.school_id, request.user.pk)})


class TeacherGradesView(APIView):
    permission_classes = [IsTeacher]

    @extend_schema(responses=None)
    def get(self, request):
        link = selectors.teacher_links(request.user.school_id, request.user.pk).filter(pk=request.query_params.get("class") or 0).first()
        if link is None:
            return Response({"detail": "You do not teach this subject in this section."}, status=status.HTTP_404_NOT_FOUND)
        by_student = {}
        for g in selectors.grades_of(link):
            by_student.setdefault(g.student_id, {})[g.quarter] = str(g.score)
        students = cashier_selectors.students_of(request.user.school_id).filter(section_id=link.section_id, status="Active")
        return Response({"id": link.id, "section_name": f"{link.section.grade_level} {link.section.name}", "subject_name": link.subject.name,
                         "students": [{"id": s.id, "name": s.name, "student_no": s.student_no, "grades": by_student.get(s.id, {})} for s in students]})

    @extend_schema(request=GradeWriteSerializer, responses=None)
    def put(self, request):
        s = GradeWriteSerializer(data=request.data, context=_ctx(request, teacher_id=request.user.pk))
        s.is_valid(raise_exception=True)
        grade = services.set_grade(actor=request.user, **{k: s.validated_data[k] for k in ("student", "quarter", "score")}, link=s.validated_data["section_subject"])
        return Response({"quarter": s.validated_data["quarter"], "score": str(grade.score) if grade else None})


class GradeReportView(APIView):
    """Passed, failed and incomplete students of one school year. ?year=<id>"""

    permission_classes = [IsSchoolAdmin]

    @extend_schema(parameters=[OpenApiParameter("year", int, description="School year id")], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        pk = request.query_params.get("year", "")
        if not pk.isdigit():
            return Response({"detail": "Choose a school year."}, status=status.HTTP_400_BAD_REQUEST)
        year = selectors.get_year_or_404(request.user.school_id, int(pk))
        return Response({"school": request.user.school.name, **selectors.grade_report(request.user.school_id, year)})
