from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsParent, IsRegistrar, IsSchoolAdmin, IsStudent, IsTeacher
from cashier import selectors as cashier_selectors

from . import selectors, services
from .serializers import (SectionSerializer, SectionSubjectSerializer, SectionSubjectWriteSerializer, SectionWriteSerializer,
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
        year = services.create_year(actor=request.user, **_valid(YearWriteSerializer, request))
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
        services.delete_section(actor=request.user, section=selectors.get_section_or_404(request.user.school_id, pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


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
        services.delete_subject(actor=request.user, subject=selectors.get_subject_or_404(request.user.school_id, pk))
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
        services.remove_section_subject(actor=request.user, link=selectors.get_section_subject_or_404(request.user.school_id, pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


def _conflict(e):
    return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)


class SlotsView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=SlotWriteSerializer, responses={201: SlotSerializer})
    def post(self, request):
        data = _valid(SlotWriteSerializer, request)
        try:
            slot = services.create_slot(actor=request.user, **data)
        except services.Conflict as e:
            return _conflict(e)
        return Response(SlotSerializer(selectors.get_slot_or_404(request.user.school_id, slot.pk)).data, status=status.HTTP_201_CREATED)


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


class RegistrarSectionsView(APIView):
    """The registrar puts students in sections, so it may read the section list (and nothing else of Academics)."""

    permission_classes = [IsRegistrar]

    @extend_schema(responses=None)
    def get(self, request):
        return Response([{"id": x.id, "grade_level": x.grade_level, "name": x.name, "school_year": x.school_year.name, "is_current": x.school_year.is_current}
                         for x in selectors.sections_of(request.user.school_id).select_related("school_year")])
