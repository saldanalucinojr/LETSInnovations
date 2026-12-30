from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers

from accounts.models import User
from accounts.roles import ACCOUNTING_STAFF
from accounts.serializers import LoginIdField, NamePartsFields, compose_name
from accounts.selectors import email_taken

from .models import Customer, Expense, Method, Supplier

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
    class Meta:
        model = Customer
        fields = ["id", "name", "email", "phone", "address", "tin"]


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = CustomerSerializer.Meta.fields


class ReceiptSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    number = serializers.SerializerMethodField()
    invoice_id = serializers.IntegerField(required=False, allow_null=True)
    payer = serializers.CharField(max_length=150, required=False, allow_blank=True)
    description = serializers.CharField(max_length=200, required=False, allow_blank=True)
    amount = _money(min_value=MIN)
    method = serializers.ChoiceField(Method.choices)
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True)
    voided = serializers.BooleanField(read_only=True)
    void_reason = serializers.CharField(read_only=True)
    received_by = serializers.CharField(source="received_by.name", read_only=True)
    created_at = serializers.DateTimeField(read_only=True)

    def get_number(self, r) -> str:
        return f"R-{r.number:06d}"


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


class PeriodSerializer(serializers.Serializer):
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)


class MonthSerializer(serializers.Serializer):
    month = serializers.DateField()
    received = _money()
    spent = _money()
    days_to_pay = serializers.FloatField(allow_null=True)


class SliceSerializer(serializers.Serializer):
    label = serializers.CharField()
    amount = _money()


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

    def get_address(self, s) -> str:
        return ", ".join(filter(None, (s.address, s.barangay, s.city, s.province)))


class StaffWriteSerializer(NamePartsFields):
    """No business field on purpose: the owner can only ever act inside their own business."""

    email = LoginIdField()
    role = serializers.ChoiceField(choices=ACCOUNTING_STAFF)
    status = serializers.ChoiceField(choices=[User.Status.ACTIVE, User.Status.SUSPENDED], required=False)

    def validate_email(self, value):
        if email_taken(value, exclude_id=self.context.get("user_id")):
            raise serializers.ValidationError("That email or username already belongs to another user. Use a different one.")
        return value

    def validate(self, data):
        compose_name(data, creating=not self.partial)
        return data


class SummarySerializer(serializers.Serializer):
    months = MonthSerializer(many=True)
    today = _money()
    receivable = _money()
    overdue = OverdueSerializer()
    payable = _money()
    methods = SliceSerializer(many=True)
    categories = SliceSerializer(many=True)
