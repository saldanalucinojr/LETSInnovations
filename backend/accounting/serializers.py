from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from accounts.models import User
from accounts.roles import ACCOUNTING_STAFF
from accounts.serializers import ChosenLoginSerializer, LoginIdField, NamePartsFields, NewPasswordField, check_new_password, compose_name, full_name, phone_field
from accounts.selectors import login_refused
from cashier.models import GRADE_LEVELS
from enrollment.models import NO_LRN_GRADES

from .models import Customer, Expense, ExpensePayment, Method, Registration, Supplier, Supply

MIN = Decimal("0.01")


def _money(**kwargs):
    return serializers.DecimalField(max_digits=12, decimal_places=2, **kwargs)


def status_of(record, total, paid):
    if record.voided:
        return "Void"
    if paid >= total:
        return "Paid"
    if record.due_date < timezone.localdate():
        return "Overdue"
    return "Partly paid" if paid else "Unpaid"


class CustomerSerializer(serializers.ModelSerializer):
    grade = serializers.ChoiceField(choices=GRADE_LEVELS, required=False, allow_blank=True)
    name = serializers.CharField(max_length=150, required=False, help_text="Or the three parts, which build it.")
    first_name = serializers.CharField(max_length=70, required=False, allow_blank=True)
    middle_name = serializers.CharField(max_length=70, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=70, required=False, allow_blank=True)

    class Meta:
        model = Customer
        fields = ["id", "name", "first_name", "middle_name", "last_name", "kind", "code", "grade", "section", "guardian_name", "email", "phone", "address", "tin"]

    def validate(self, data):
        if "name" in data and "last_name" not in data:
            data |= {"first_name": "", "middle_name": "", "last_name": ""}  # a typed full name makes the parts stale
        else:
            compose_name(data, creating=not self.partial)
        return data


class CustomerCreateSerializer(ChosenLoginSerializer, CustomerSerializer):
    anyway = serializers.BooleanField(required=False, write_only=True, help_text="Save it even though it looks like one already on file (409).")

    username = LoginIdField(required=False, allow_blank=True, write_only=True, help_text="With password, makes their log in.")
    password = NewPasswordField(required=False, allow_blank=True)

    class Meta(CustomerSerializer.Meta):
        fields = [*CustomerSerializer.Meta.fields, "username", "password", "anyway"]


class CustomerAccountSerializer(CustomerSerializer):
    total_paid = _money(read_only=True)
    owes = _money(read_only=True)
    has_records = serializers.BooleanField(read_only=True, help_text="Has a bill or a payment, void ones too, so removing them keeps the record.")
    login = serializers.CharField(source="user.email", default="", read_only=True, help_text="Empty until the office gives them a log in.")

    class Meta(CustomerSerializer.Meta):
        fields = [*CustomerSerializer.Meta.fields, "total_paid", "owes", "has_records", "login"]


class PayerSerializer(serializers.ModelSerializer):
    """Enough to tell who it is."""

    class Meta:
        model = Customer
        fields = ["id", "name", "kind", "code", "grade", "section"]


class StudentRowSerializer(serializers.Serializer):
    """One line of an uploaded student list."""

    lrn = serializers.RegexField(r"^[0-9]{12}$", source="code", allow_blank=True, default="", error_messages={"invalid": "The LRN needs 12 digits."})
    last_name = serializers.CharField(max_length=70)
    first_name = serializers.CharField(max_length=70)
    middle_name = serializers.CharField(max_length=70, allow_blank=True, default="")
    grade = serializers.ChoiceField(choices=GRADE_LEVELS)
    section = serializers.CharField(max_length=50, allow_blank=True, default="")
    guardian_name = serializers.CharField(max_length=150, allow_blank=True, default="")
    phone = serializers.CharField(max_length=30, allow_blank=True, default="")

    def validate(self, data):
        data["name"] = full_name(data["first_name"], data["middle_name"], data["last_name"])
        return data


class RegistrationSubmitSerializer(ChosenLoginSerializer, StudentRowSerializer):
    """What the public form sends."""

    guardian_name = serializers.CharField(max_length=150)
    phone = phone_field()
    email = serializers.EmailField(max_length=254, allow_blank=True, default="")
    address = serializers.CharField(max_length=300, allow_blank=True, default="")
    consent = serializers.BooleanField()

    def validate_consent(self, value):
        if not value:
            raise serializers.ValidationError("Agree to the privacy notice to send the form.")
        return value

    def validate(self, data):
        data = super().validate(data)
        data.pop("consent")
        if len(data["name"]) > 150:
            raise serializers.ValidationError({"last_name": "The full name is too long. Shorten the middle name."})
        if not data["code"] and data["grade"] not in NO_LRN_GRADES:
            raise serializers.ValidationError({"lrn": "Enter the LRN. It has 12 digits and is on the report card."})
        return data


class RegistrationSerializer(serializers.ModelSerializer):
    on_file = PayerSerializer(read_only=True, allow_null=True)
    has_password = serializers.BooleanField(read_only=True, help_text="They chose a password on the form. It is never shown.")

    class Meta:
        model = Registration
        fields = ["id", "number", "name", "first_name", "middle_name", "last_name", "code", "grade", "section", "guardian_name", "phone", "email", "address", "consent_name", "created_at", "on_file", "username", "has_password"]


class RegistrationApproveSerializer(ChosenLoginSerializer, CustomerSerializer):
    username = LoginIdField(required=False, allow_blank=True, write_only=True, help_text="Left out, they keep the one they chose on the form.")
    password = NewPasswordField(required=False, allow_blank=True, help_text="Replaces the one they chose on the form.")
    update = serializers.BooleanField(default=False, help_text="Change the student on file who has this LRN, not add a new one.")

    class Meta(CustomerSerializer.Meta):
        fields = ["name", "first_name", "middle_name", "last_name", "code", "grade", "section", "guardian_name", "phone", "email", "address", "update", "username", "password"]


class RegistrationLinkSerializer(serializers.Serializer):
    school = serializers.CharField(source="name", read_only=True)
    slug = serializers.CharField(read_only=True)
    open = serializers.BooleanField(source="accounting_forms_open")


class StudentListSerializer(serializers.Serializer):
    students = serializers.ListField(child=serializers.DictField(), min_length=1, max_length=2000,
                                     error_messages={"max_length": "Upload up to 2,000 students at a time.", "min_length": "The list has no students."})


class ImportResultSerializer(serializers.Serializer):
    added = serializers.IntegerField()
    updated = serializers.IntegerField()


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = ["id", "name", "email", "phone", "address", "tin"]


class SupplierCreateSerializer(SupplierSerializer):
    anyway = serializers.BooleanField(required=False, write_only=True, help_text="Save it even though it looks like one already on file (409).")

    class Meta(SupplierSerializer.Meta):
        fields = [*SupplierSerializer.Meta.fields, "anyway"]


class SupplySerializer(serializers.ModelSerializer):
    price = _money(min_value=MIN)
    quantity = serializers.IntegerField(min_value=0, max_value=1_000_000, required=False, help_text="Only when adding it. Afterwards the stock address changes it.")

    class Meta:
        model = Supply
        fields = ["id", "name", "price", "quantity"]


class SupplyEditSerializer(SupplySerializer):
    class Meta(SupplySerializer.Meta):
        read_only_fields = ["quantity"]

    quantity = serializers.IntegerField(read_only=True)


class StockChangeSerializer(serializers.Serializer):
    change = serializers.IntegerField(min_value=-1_000_000, max_value=1_000_000, help_text="How many were added; below zero, how many were taken out.")
    reason = serializers.CharField(max_length=100, required=False, allow_blank=True)

    def validate_change(self, value):
        if not value:
            raise serializers.ValidationError("Enter how many.")
        return value


class ReceiptLineSerializer(serializers.Serializer):
    description = serializers.CharField(max_length=200)
    amount = _money(min_value=MIN)
    supply_id = serializers.IntegerField(required=False, allow_null=True, write_only=True, help_text="Set to take it from the stock of the supplies.")
    quantity = serializers.IntegerField(min_value=1, max_value=1_000_000, default=1, write_only=True)
    details = serializers.CharField(max_length=80, required=False, allow_blank=True, write_only=True, help_text="Only with a supply: printed after its name.")


class ReceiptSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    number = serializers.SerializerMethodField()
    invoice_id = serializers.IntegerField(required=False, allow_null=True)
    customer_id = serializers.IntegerField(required=False, allow_null=True)
    customer = PayerSerializer(read_only=True)
    payer = serializers.CharField(max_length=150, required=False, allow_blank=True)
    description = serializers.CharField(max_length=200, required=False, allow_blank=True)
    lines = ReceiptLineSerializer(many=True, required=False)
    amount = _money(min_value=MIN, required=False)
    method = serializers.ChoiceField(Method.choices)
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True)
    voided = serializers.BooleanField(read_only=True)
    void_reason = serializers.CharField(read_only=True)
    received_by = serializers.CharField(source="received_by.name", read_only=True)
    created_at = serializers.DateTimeField(read_only=True)

    def get_number(self, r) -> str:
        return f"R-{r.number:06d}"

    def validate(self, data):
        if len(data.get("lines", [])) > 20:
            raise serializers.ValidationError({"lines": "A receipt can hold up to 20 items."})
        if data.get("lines") and data.get("invoice_id"):
            raise serializers.ValidationError({"lines": "An invoice is paid on its own receipt."})
        if not data.get("lines") and "amount" not in data:
            raise serializers.ValidationError({"amount": "Enter the amount."})
        return data


class LineSerializer(serializers.Serializer):
    description = serializers.CharField(max_length=200)
    quantity = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=MIN)
    unit_price = _money(min_value=Decimal("0"))
    amount = _money(read_only=True)


class InvoiceSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    number = serializers.SerializerMethodField()
    customer_id = serializers.IntegerField()
    customer = CustomerSerializer(read_only=True)
    issue_date = serializers.DateField()
    due_date = serializers.DateField()
    notes = serializers.CharField(max_length=300, required=False, allow_blank=True)
    lines = LineSerializer(many=True)
    receipts = ReceiptSerializer(many=True, read_only=True)
    total = _money(read_only=True)
    paid = _money(read_only=True)
    balance = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(read_only=True)

    def get_number(self, i) -> str:
        return f"INV-{i.number:06d}"

    def get_balance(self, i) -> str:
        return "0.00" if i.voided else f"{i.total - i.paid:.2f}"

    def get_status(self, i) -> str:
        return status_of(i, i.total, i.paid)

    def validate_lines(self, value):
        if not 1 <= len(value) <= 100:
            raise serializers.ValidationError("Add between 1 and 100 lines.")
        return value

    def validate(self, data):
        if data["due_date"] < data["issue_date"]:
            raise serializers.ValidationError({"due_date": "The due date is before the invoice date."})
        return data


class OwnReceiptSerializer(ReceiptSerializer):
    void_reason = None  # the office's own note


class OwnInvoiceSerializer(InvoiceSerializer):
    customer = customer_id = receipts = None  # the page has them already


class ExpensePaymentSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    amount = _money(min_value=MIN)
    method = serializers.ChoiceField(Method.choices)
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True)
    voided = serializers.BooleanField(read_only=True)
    paid_by = serializers.CharField(source="paid_by.name", read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class ExpenseSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    number = serializers.SerializerMethodField()
    supplier_id = serializers.IntegerField(required=False, allow_null=True)
    supplier = serializers.SerializerMethodField()
    category = serializers.ChoiceField(Expense.Category.choices)
    description = serializers.CharField(max_length=200)
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True)
    bill_date = serializers.DateField()
    due_date = serializers.DateField()
    amount = _money(min_value=MIN)
    paid_with = serializers.ChoiceField(Method.choices, required=False, allow_blank=True, write_only=True)
    anyway = serializers.BooleanField(required=False, write_only=True, help_text="Save it even though it looks like one already on file (409).")
    payments = ExpensePaymentSerializer(many=True, read_only=True)
    balance = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()

    def get_number(self, e) -> str:
        return f"E-{e.number:06d}"

    def get_supplier(self, e) -> str:
        return e.supplier.name if e.supplier else ""

    def _paid(self, e):
        return sum((p.amount for p in e.payments.all() if not p.voided), Decimal("0.00"))

    def get_balance(self, e) -> str:
        return "0.00" if e.voided else f"{e.amount - self._paid(e):.2f}"

    def get_status(self, e) -> str:
        return status_of(e, e.amount, self._paid(e))

    def validate(self, data):
        if data["due_date"] < data["bill_date"]:
            raise serializers.ValidationError({"due_date": "The due date is before the bill date."})
        return data


class ReceiptVoidSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=150)


class InvoiceFilterSerializer(serializers.Serializer):
    owed = serializers.BooleanField(default=False, help_text="Only the invoices that can still take a payment, the one due first on top.")


class PeriodSerializer(serializers.Serializer):
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)


class ReportPeriodSerializer(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()
    received_by = serializers.IntegerField(required=False)
    status = serializers.ChoiceField(choices=["Posted", "Void"], required=False)

    def validate(self, data):
        if data["end"] < data["start"]:
            raise serializers.ValidationError({"end": "The end date is before the start date."})
        return data


class MonthSerializer(serializers.Serializer):
    month = serializers.DateField()
    received = _money()
    spent = _money()
    days_to_pay = serializers.FloatField(allow_null=True)


class SliceSerializer(serializers.Serializer):
    label = serializers.CharField()
    amount = _money()


class CountedSliceSerializer(SliceSerializer):
    count = serializers.IntegerField()


class PersonSliceSerializer(CountedSliceSerializer):
    id = serializers.IntegerField()


class CollectedSerializer(serializers.Serializer):
    total = _money()
    count = serializers.IntegerField()
    voided = serializers.IntegerField()
    methods = CountedSliceSerializer(many=True)


class ReportExpenseSerializer(serializers.ModelSerializer):
    """One payment on an expense, as the report lists it."""

    number = serializers.SerializerMethodField()
    description = serializers.CharField(source="expense.description")
    category = serializers.CharField(source="expense.category")
    supplier = serializers.CharField(source="expense.supplier.name", default="")
    paid_by = serializers.CharField(source="paid_by.name")

    class Meta:
        model = ExpensePayment
        fields = ["id", "number", "description", "category", "supplier", "method", "amount", "voided", "paid_by", "created_at"]

    def get_number(self, p) -> str:
        return f"E-{p.expense.number:06d}"


class ReportSerializer(CollectedSerializer):
    spent = _money(help_text="Paid out on expenses.")
    spent_count = serializers.IntegerField()
    spent_voided = serializers.IntegerField()
    categories = CountedSliceSerializer(many=True)
    expenses = ReportExpenseSerializer(many=True)
    net = _money(help_text="Collected less paid out. Below zero when more went out than came in.")
    start = serializers.DateField()
    end = serializers.DateField()
    kinds = CountedSliceSerializer(many=True)
    people = PersonSliceSerializer(many=True)
    receipts = ReceiptSerializer(many=True)


class OverdueSerializer(serializers.Serializer):
    amount = _money()
    invoices = serializers.IntegerField()
    customers = serializers.IntegerField()


class BusinessSerializer(serializers.Serializer):
    """What is printed at the top of an invoice or a receipt."""

    name = serializers.CharField()
    tin = serializers.CharField()
    phone = serializers.CharField()
    email = serializers.CharField()
    address = serializers.SerializerMethodField()
    street = serializers.CharField(source="address")
    barangay = serializers.CharField()
    city = serializers.CharField()
    province = serializers.CharField()
    plan = serializers.CharField()
    limited = serializers.BooleanField()  # on Trial: the office sees locked pages
    trial_days_left = serializers.IntegerField(allow_null=True)
    trial_over = serializers.BooleanField()
    upgrade_requested = serializers.SerializerMethodField()

    def get_upgrade_requested(self, s) -> bool:
        return s.upgrade_requested_at is not None

    def get_address(self, s) -> str:
        return ", ".join(filter(None, (s.address, s.barangay, s.city, s.province)))


class OwnAccountSerializer(serializers.Serializer):
    """What a student or other payer sees after they log in."""

    school = BusinessSerializer()
    payer = PayerSerializer()
    total_paid = _money(source="payer.total_paid")
    owes = _money(source="payer.owes")
    invoices = OwnInvoiceSerializer(many=True)
    receipts = OwnReceiptSerializer(many=True)


class StaffWriteSerializer(NamePartsFields):
    """No school field on purpose: the admin can only ever act inside their own school."""

    email = LoginIdField()
    password = NewPasswordField(required=False, help_text="Needed for a new user. A PATCH ignores it.")
    role = serializers.ChoiceField(choices=ACCOUNTING_STAFF)
    status = serializers.ChoiceField(choices=[User.Status.ACTIVE, User.Status.SUSPENDED], required=False)

    def validate_email(self, value):
        if login_refused(value, exclude_id=self.context.get("user_id")):
            raise serializers.ValidationError("That email or username already belongs to another user. Use a different one.")
        return value

    def validate(self, data):
        compose_name(data, creating=not self.partial)
        check_new_password(data, {"creating": not self.partial})
        return data


class SummarySerializer(serializers.Serializer):
    months = MonthSerializer(many=True)
    today = _money()
    receivable = _money()
    overdue = OverdueSerializer()
    payable = _money()
    methods = SliceSerializer(many=True)
    categories = SliceSerializer(many=True)


class DemoSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=["admin", "finance"])
