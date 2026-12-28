from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from accounts.permissions import IsSchoolAdmin, IsStudent
from cashier.selectors import student_of_user

from . import selectors, services
from .models import EnrollmentInfo
from .permissions import IsEnrollmentStaff, ReadInSchoolWriteByEnrollmentStaff
from .serializers import (
    AdminApproveSerializer,
    ApplicationReviewSerializer,
    ApplicationSerializer,
    ApplicationSubmitSerializer,
    ApplicationUpdateSerializer,
    DetailsUpdateSerializer,
    RejectSerializer,
    ReturningSubmitSerializer,
    StudentDetailsSerializer,
)


def _refuse(detail, code=status.HTTP_400_BAD_REQUEST):
    return Response({"detail": detail}, status=code)


ALREADY_REJECTED = "This application was already rejected."
CLOSED = "Online registration is closed. Contact the school."
FULL = "The school cannot take more online registrations right now. Contact the school."


class EnrollView(APIView):
    """A school's public registration form. The school is the one in the link."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "enroll"

    def get_throttles(self):
        return [ScopedRateThrottle()] if self.request.method == "POST" else []

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request, slug):
        school = selectors.school_by_slug_or_404(slug)
        return Response({"school": school.name, "open": selectors.is_open(school)})

    @extend_schema(request=ApplicationSubmitSerializer, responses={201: None, 400: None, 403: None, 404: None, 429: None})
    def post(self, request, slug):
        school = selectors.school_by_slug_or_404(slug)
        sent = lambda number: Response({"detail": "Registration sent.", "transaction_no": number}, status=status.HTTP_201_CREATED)
        if hasattr(request.data, "get") and request.data.get("website"):
            return sent(services.new_transaction_no())  # a hidden box only a bot fills in; nothing is saved and it is not told
        serializer = ApplicationSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            application = services.submit_application(school=school, data=serializer.validated_data)
        except services.RegistrationClosed:
            return _refuse(CLOSED, status.HTTP_403_FORBIDDEN)
        except services.TooManyPending:
            return _refuse(FULL)
        return sent(application.transaction_no)


class ReturningEnrollView(APIView):
    """An old student registers for a higher grade level. It is always their own record, found from who is signed in."""

    permission_classes = [IsStudent]

    def _student(self, request):
        student = student_of_user(request.user.school_id, request.user.pk)
        if student is None:
            raise NotFound("Your school has not linked a student record to this account yet.")
        return student

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        student = self._student(request)
        year = selectors.enrollment_year(student.school)
        application = selectors.last_application_of(student)
        approval = selectors.approval_of(student)
        enrolled = bool(approval) and approval.enrolled_year == year
        # What the page shows: a waiting registration first, then this year's approval, then a rejection, then an older approval.
        if approval and (application is None or (application.status != "Pending" and enrolled)):
            last = {"status": "Approved", "transaction_no": approval.enrolled_transaction_no, "grade": approval.enrolled_grade,
                    "school_year": approval.enrolled_year, "date": approval.enrolled_at}
        else:
            last = application and {"status": application.status, "transaction_no": application.transaction_no, "grade": application.grade,
                                    "school_year": application.school_year, "date": application.created_at}
        record = selectors.returning_record(student)
        return Response({
            "open": selectors.is_open(student.school), "year": year, "enrolled": enrolled, "grade": student.grade, "grades": selectors.grades_open_to(student.grade),
            "record": {**{k: v for k, v in record.items() if not k.startswith("consent") and k != "documents"}, "kind": EnrollmentInfo.Kind.OLD},
            "locked": [k for k in selectors.SCHOOL_KEEPS if record[k]],
            "last": last,
        })

    @extend_schema(request=ReturningSubmitSerializer, responses={201: OpenApiTypes.OBJECT, 400: None, 403: None, 404: None})
    def post(self, request):
        student = self._student(request)
        serializer = ReturningSubmitSerializer(data=request.data, context={"student": student})
        serializer.is_valid(raise_exception=True)
        try:
            application = services.submit_application(school=student.school, data=serializer.validated_data)
        except services.RegistrationClosed:
            return _refuse(CLOSED, status.HTTP_403_FORBIDDEN)
        except services.TooManyPending:
            return _refuse(FULL)
        except services.AlreadyApplied:
            return _refuse("You already sent a registration. Wait for the school to review it.")
        except services.AlreadyEnrolled:
            return _refuse("Your registration for this school year was approved. You cannot send another.")
        return Response({"detail": "Registration sent.", "transaction_no": application.transaction_no}, status=status.HTTP_201_CREATED)


LRN_TAKEN = {"lrn": ["Another student in this school already has this LRN."]}


class ApplicationPendingView(APIView):
    """Polled by the notification bell, so it is kept small."""

    permission_classes = [IsEnrollmentStaff]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response(selectors.pending_summary(request.user.school_id))


class ApplicationListView(APIView):
    permission_classes = [IsEnrollmentStaff]

    @extend_schema(request=ApplicationSubmitSerializer, responses={201: OpenApiTypes.OBJECT, 400: None})
    def post(self, request):
        """A walk-in: the same form, sent from the school's own computer. It goes to the staff member's school."""
        serializer = ApplicationSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        application = services.submit_application(school=request.user.school, data=serializer.validated_data, walk_in=True)
        return Response({"detail": "Registration sent.", "transaction_no": application.transaction_no}, status=status.HTTP_201_CREATED)

    @extend_schema(responses=ApplicationSerializer(many=True))
    def get(self, request):
        services.purge_rejected()
        return Response(ApplicationSerializer(selectors.applications_of(request.user.school_id), many=True).data)


class RegistrationLinkView(APIView):
    """What the registrar needs to share the form of their own school. Opening and closing it stays with the school admin."""

    permission_classes = [IsEnrollmentStaff]

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        school = request.user.school
        return Response({"school": school.name, "slug": school.slug, "open": selectors.is_open(school)})


class ApplicationDetailView(APIView):
    permission_classes = [IsEnrollmentStaff]

    @extend_schema(responses=ApplicationReviewSerializer)
    def get(self, request, pk):
        return Response(ApplicationReviewSerializer(selectors.get_application_or_404(request.user.school_id, pk)).data)

    @extend_schema(request=ApplicationUpdateSerializer, responses=ApplicationReviewSerializer)
    def patch(self, request, pk):
        application = selectors.get_application_or_404(request.user.school_id, pk)
        serializer = ApplicationUpdateSerializer(application, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            application = services.update_application(actor=request.user, pk=pk, data=serializer.validated_data)
        except services.AlreadyRejected:
            return _refuse(ALREADY_REJECTED)
        return Response(ApplicationReviewSerializer(application).data)


class ApplicationApproveView(APIView):
    permission_classes = [IsEnrollmentStaff]

    @extend_schema(request=AdminApproveSerializer, responses={201: OpenApiTypes.OBJECT, 400: None, 404: None})
    def post(self, request, pk):
        selectors.get_application_or_404(request.user.school_id, pk)
        chosen = {}
        if IsSchoolAdmin().has_permission(request, self):  # a registrar's section is ignored
            serializer = AdminApproveSerializer(data=request.data, context={"school_id": request.user.school_id})
            serializer.is_valid(raise_exception=True)
            chosen = serializer.validated_data
        try:
            student, temporary = services.approve_application(actor=request.user, pk=pk, **chosen)
        except services.AlreadyRejected:
            return _refuse(ALREADY_REJECTED)
        except services.LrnMissing:
            return Response({"lrn": ["Enter the LRN first."]}, status=status.HTTP_400_BAD_REQUEST)
        except services.LrnTaken:
            return Response(LRN_TAKEN, status=status.HTTP_400_BAD_REQUEST)
        except services.SectionGradeMismatch:
            return Response({"section": ["Choose a section of the student's grade level."]}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"id": student.pk, "name": student.name, "student_no": student.student_no, "login": student.user.email if student.user else "", "temporary_password": temporary}, status=status.HTTP_201_CREATED)


class ApplicationRejectView(APIView):
    permission_classes = [IsEnrollmentStaff]

    @extend_schema(request=RejectSerializer, responses=ApplicationSerializer)
    def post(self, request, pk):
        selectors.get_application_or_404(request.user.school_id, pk)
        serializer = RejectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            application = services.reject_application(actor=request.user, pk=pk, **serializer.validated_data)
        except services.AlreadyRejected:
            return _refuse(ALREADY_REJECTED)
        return Response(ApplicationSerializer(application).data)


class StudentDetailsView(APIView):
    permission_classes = [ReadInSchoolWriteByEnrollmentStaff]

    @extend_schema(responses=StudentDetailsSerializer)
    def get(self, request, pk):
        return Response(StudentDetailsSerializer(selectors.details_of(selectors.visible_student_or_404(request.user, pk))).data)

    @extend_schema(request=DetailsUpdateSerializer, responses=StudentDetailsSerializer)
    def patch(self, request, pk):
        student = selectors.visible_student_or_404(request.user, pk)
        serializer = DetailsUpdateSerializer(data=request.data, partial=True, context={"grade": student.grade})
        serializer.is_valid(raise_exception=True)
        try:
            details = services.save_details(student=student, data=serializer.validated_data)
        except services.LrnTaken:
            return Response(LRN_TAKEN, status=status.HTTP_400_BAD_REQUEST)
        return Response({**StudentDetailsSerializer(details).data, "student_no": student.student_no})
