from datetime import date

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsCashier, IsParent, IsRegistrar, IsSchoolAdmin, IsStudent, IsSuperAdmin, IsTeacher

from . import selectors, services
from .models import Payment
from .serializers import (
    LrnHolderSerializer,
    SchoolStudentSerializer,
    PaymentSerializer,
    PaymentWriteSerializer,
    StaffStudentWriteSerializer,
    GradeLevelSerializer,
    StudentSerializer,
    StudentWriteSerializer,
    RegistrarStudentSerializer, TeacherStudentSerializer,
    VoidSerializer,
)


def _ctx(request, **extra):
    return {"school_id": request.user.school_id, **extra}


def _lrn_refused():
    return Response({"student_no": [services.LrnActiveElsewhere.MESSAGE]}, status=status.HTTP_400_BAD_REQUEST)


class SummaryView(APIView):
    permission_classes = [IsCashier]

    @extend_schema(responses=None)
    def get(self, request):
        sid = request.user.school_id
        return Response({**selectors.receipt_header(request.user.school), "today": selectors.today_summary(sid), "month": selectors.month_summary(sid)})


# The school admin only reads the school's student and money records. Cashiers are the ones who write them.
class SchoolSummaryView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=None)
    def get(self, request):
        sid = request.user.school_id
        return Response({"today": selectors.today_summary(sid), "month": selectors.month_summary(sid)})


class SchoolStudentsView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=SchoolStudentSerializer(many=True))
    def get(self, request):
        return Response(SchoolStudentSerializer(selectors.students_of(request.user.school_id, request.query_params.get("q", "")), many=True).data)


class SchoolStudentDetailView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(request=StaffStudentWriteSerializer, responses=StudentSerializer)
    def patch(self, request, pk):
        student = selectors.get_student_or_404(request.user.school_id, pk)
        serializer = StaffStudentWriteSerializer(data=request.data, partial=True, context=_ctx(request, student_id=student.pk))
        serializer.is_valid(raise_exception=True)
        try:
            services.update_student_and_login(actor=request.user, student=student, data=serializer.validated_data)
        except services.LrnActiveElsewhere:
            return _lrn_refused()
        return Response(StudentSerializer(selectors.get_student_or_404(request.user.school_id, pk)).data)

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        student = selectors.get_student_or_404(request.user.school_id, pk)
        try:
            services.delete_student(actor=request.user, student=student)
        except services.StudentHasPayments:
            return Response({"detail": "This student has receipts, which must stay on file. Make the student Inactive instead."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SchoolPaymentsView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=PaymentSerializer(many=True))
    def get(self, request):
        p = request.query_params
        limit = min(int(p["limit"]), 200) if p.get("limit", "").isdigit() else 100
        rows = selectors.payments_of(request.user.school_id, status=p.get("status") or None, limit=limit)
        return Response(PaymentSerializer(rows, many=True).data)


# Student and parent dashboards. Each sees only the records tied to their own account.
def _with_payments(student):
    data = StudentSerializer(student).data
    return {**data, "payments": PaymentSerializer(selectors.payments_of(student.school_id, student_id=student.pk, limit=50), many=True).data}


class PortalStudentView(APIView):
    permission_classes = [IsStudent]

    @extend_schema(responses=None)
    def get(self, request):
        student = selectors.student_of_user(request.user.school_id, request.user.pk)
        if student is None:
            return Response({"detail": "Your school has not linked a student record to this account yet."}, status=status.HTTP_404_NOT_FOUND)
        return Response(_with_payments(student))


class PortalTeacherStudentsView(APIView):
    permission_classes = [IsTeacher]

    # A teacher sees the students of the sections they advise or teach a subject in, and no one else.
    @extend_schema(responses=TeacherStudentSerializer(many=True))
    def get(self, request):
        from academics.selectors import teacher_scope

        advising, teaching = teacher_scope(request.user.school_id, request.user.pk)
        students = selectors.students_of(request.user.school_id, request.query_params.get("q", "")).filter(section_id__in=advising | teaching.keys())
        rows = TeacherStudentSerializer(students, many=True).data
        for row in rows:
            row["adviser"] = row["section"] in advising
            row["subjects"] = teaching.get(row["section"], [])
        return Response(rows)


class RegistrarStudentsView(APIView):
    """Registrars keep student profiles. They never see money, so this uses the same safe shape as the teacher's list."""

    permission_classes = [IsRegistrar]

    @extend_schema(responses=RegistrarStudentSerializer(many=True))
    def get(self, request):
        return Response(RegistrarStudentSerializer(selectors.students_of(request.user.school_id, request.query_params.get("q", "")), many=True).data)


class RegistrarStudentDetailView(APIView):
    permission_classes = [IsRegistrar]

    @extend_schema(request=StudentWriteSerializer, responses=TeacherStudentSerializer)
    def patch(self, request, pk):
        student = selectors.get_student_or_404(request.user.school_id, pk)
        serializer = StudentWriteSerializer(data=request.data, partial=True, context=_ctx(request, student_id=student.pk))
        serializer.is_valid(raise_exception=True)
        try:
            services.update_student_and_login(actor=request.user, student=student, data=serializer.validated_data)
        except services.LrnActiveElsewhere:
            return _lrn_refused()
        return Response(TeacherStudentSerializer(student).data)


class RegistrarStudentGradeView(APIView):
    """Enrollment of a returning student: only the grade level changes."""

    permission_classes = [IsRegistrar]

    @extend_schema(request=GradeLevelSerializer, responses=TeacherStudentSerializer)
    def patch(self, request, pk):
        student = selectors.get_student_or_404(request.user.school_id, pk)
        serializer = GradeLevelSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        student, cleared = services.change_grade_level(actor=request.user, student=student, grade=serializer.validated_data["grade"])
        return Response({**TeacherStudentSerializer(student).data, "section_cleared": cleared})


class PortalChildrenView(APIView):
    permission_classes = [IsParent]

    @extend_schema(responses=None)
    def get(self, request):
        return Response([_with_payments(s) for s in selectors.children_of(request.user.school_id, request.user.pk)])


class StudentListView(APIView):
    """Cashiers look students up to take payments. Only the school admin and the registrar add students."""

    permission_classes = [IsCashier]

    @extend_schema(responses=StudentSerializer(many=True))
    def get(self, request):
        return Response(StudentSerializer(selectors.students_of(request.user.school_id, request.query_params.get("q", "")), many=True).data)


class StudentDetailView(APIView):
    permission_classes = [IsCashier]

    @extend_schema(request=StudentWriteSerializer, responses=StudentSerializer)
    def patch(self, request, pk):
        student = selectors.get_student_or_404(request.user.school_id, pk)
        serializer = StudentWriteSerializer(data=request.data, partial=True, context=_ctx(request, student_id=student.pk))
        serializer.is_valid(raise_exception=True)
        try:
            services.update_student(student=student, data=serializer.validated_data)
        except services.LrnActiveElsewhere:
            return _lrn_refused()
        return Response(StudentSerializer(selectors.get_student_or_404(request.user.school_id, pk)).data)


class PaymentListCreateView(APIView):
    permission_classes = [IsCashier]

    @extend_schema(responses=PaymentSerializer(many=True))
    def get(self, request):
        p = request.query_params
        student = p.get("student")
        limit = min(int(p["limit"]), 200) if p.get("limit", "").isdigit() else 100
        rows = selectors.payments_of(
            request.user.school_id, student_id=int(student) if student and student.isdigit() else None,
            category=p.get("category") or None, status=p.get("status") or None, limit=limit,
        )
        return Response(PaymentSerializer(rows, many=True).data)

    @extend_schema(request=PaymentWriteSerializer, responses={201: PaymentSerializer})
    def post(self, request):
        serializer = PaymentWriteSerializer(data=request.data, context=_ctx(request))
        serializer.is_valid(raise_exception=True)
        payment = services.post_payment(actor=request.user, **serializer.validated_data)
        return Response(PaymentSerializer(selectors.get_payment_or_404(request.user.school_id, payment.pk)).data, status=status.HTTP_201_CREATED)


class ReportView(APIView):
    """Collections between two dates, with totals by payment method and by type of payment."""
    permission_classes = [IsCashier]

    @extend_schema(parameters=[OpenApiParameter("start", str, description="First day, YYYY-MM-DD"), OpenApiParameter("end", str, description="Last day, YYYY-MM-DD")],
                   responses=OpenApiTypes.OBJECT)
    def get(self, request):
        try:
            start, end = (date.fromisoformat(request.query_params.get(k, "")) for k in ("start", "end"))
        except ValueError:
            return Response({"detail": "Choose a start and end date."}, status=status.HTTP_400_BAD_REQUEST)
        if end < start:
            return Response({"detail": "The end date is before the start date."}, status=status.HTTP_400_BAD_REQUEST)
        if (end - start).days > 365:
            return Response({"detail": "Choose a period of one year or less."}, status=status.HTTP_400_BAD_REQUEST)
        report = selectors.report_of(request.user.school_id, start, end)
        report["payments"] = PaymentSerializer(report["payments"], many=True).data
        return Response({"school": request.user.school.name, **report})


class SchoolReportView(ReportView):
    """The same collections report, read by the school admin."""
    permission_classes = [IsSchoolAdmin]


class StudentExportView(APIView):
    """Rows for the student data download. ?details=1 adds birth date, address, parents and the rest."""
    permission_classes = [IsSchoolAdmin]

    @extend_schema(parameters=[OpenApiParameter("details", str, description="1 to include personal details")], responses=OpenApiTypes.OBJECT)
    def get(self, request):
        rows = selectors.student_export(request.user.school_id, details=request.query_params.get("details") == "1")
        return Response({"school": request.user.school.name, "students": rows})


class PaymentVoidView(APIView):
    permission_classes = [IsCashier]

    @extend_schema(request=VoidSerializer, responses=PaymentSerializer)
    def post(self, request, pk):
        payment = selectors.get_payment_or_404(request.user.school_id, pk)
        serializer = VoidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            services.void_payment(actor=request.user, payment=payment, reason=serializer.validated_data["reason"])
        except services.AlreadyVoided:
            return Response({"detail": "This receipt is already voided."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(PaymentSerializer(selectors.get_payment_or_404(request.user.school_id, pk)).data)


class LrnHoldersView(APIView):
    """The super admin finds which schools have a student with this LRN. ?lrn= has 12 digits."""

    permission_classes = [IsSuperAdmin]

    @extend_schema(parameters=[OpenApiParameter("lrn", str, description="12 digits")], responses=LrnHolderSerializer(many=True))
    def get(self, request):
        lrn = serializers.RegexField(r"^[0-9]{12}$", error_messages={"invalid": "The LRN has 12 digits."}).run_validation(request.query_params.get("lrn", "").strip())
        return Response(LrnHolderSerializer(selectors.students_with_lrn(lrn), many=True).data)


class LrnReleaseView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(request=None, responses={204: None, 404: None})
    def post(self, request, pk):
        services.release_lrn(actor=request.user, student=selectors.real_student_or_404(pk))
        return Response(status=status.HTTP_204_NO_CONTENT)
