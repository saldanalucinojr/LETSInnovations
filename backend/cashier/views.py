from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsCashier, IsSchoolAdmin

from . import selectors, services
from .models import Payment
from .serializers import (
    PaymentSerializer,
    PaymentWriteSerializer,
    StudentSerializer,
    StudentWriteSerializer,
    VoidSerializer,
)


def _ctx(request, **extra):
    return {"school_id": request.user.school_id, **extra}


class SummaryView(APIView):
    permission_classes = [IsCashier]

    @extend_schema(responses=None)
    def get(self, request):
        sid = request.user.school_id
        return Response({"school": request.user.school.name, "today": selectors.today_summary(sid), "month": selectors.month_summary(sid)})


# The school admin only reads the school's student and money records. Cashiers are the ones who write them.
class SchoolSummaryView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=None)
    def get(self, request):
        sid = request.user.school_id
        return Response({"today": selectors.today_summary(sid), "month": selectors.month_summary(sid)})


class SchoolStudentsView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=StudentSerializer(many=True))
    def get(self, request):
        return Response(StudentSerializer(selectors.students_of(request.user.school_id, request.query_params.get("q", "")), many=True).data)


class SchoolPaymentsView(APIView):
    permission_classes = [IsSchoolAdmin]

    @extend_schema(responses=PaymentSerializer(many=True))
    def get(self, request):
        p = request.query_params
        limit = min(int(p["limit"]), 200) if p.get("limit", "").isdigit() else 100
        rows = selectors.payments_of(request.user.school_id, status=p.get("status") or None, limit=limit)
        return Response(PaymentSerializer(rows, many=True).data)


class StudentListCreateView(APIView):
    permission_classes = [IsCashier]

    @extend_schema(responses=StudentSerializer(many=True))
    def get(self, request):
        return Response(StudentSerializer(selectors.students_of(request.user.school_id, request.query_params.get("q", "")), many=True).data)

    @extend_schema(request=StudentWriteSerializer, responses={201: StudentSerializer})
    def post(self, request):
        serializer = StudentWriteSerializer(data=request.data, context=_ctx(request))
        serializer.is_valid(raise_exception=True)
        student = services.create_student(actor=request.user, **serializer.validated_data)
        return Response(StudentSerializer(selectors.get_student_or_404(request.user.school_id, student.pk)).data, status=status.HTTP_201_CREATED)


class StudentDetailView(APIView):
    permission_classes = [IsCashier]

    @extend_schema(request=StudentWriteSerializer, responses=StudentSerializer)
    def patch(self, request, pk):
        student = selectors.get_student_or_404(request.user.school_id, pk)
        serializer = StudentWriteSerializer(data=request.data, partial=True, context=_ctx(request, student_id=student.pk))
        serializer.is_valid(raise_exception=True)
        services.update_student(student=student, data=serializer.validated_data)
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
