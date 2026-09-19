from decimal import Decimal

from rest_framework import serializers

from .models import (
    AccountClassification,
    Bill,
    Customer,
    Meter,
    Payment,
    Tariff,
    TariffBracket,
    WaterAccount,
)


class AccountClassificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = AccountClassification
        fields = ["id", "name", "is_active", "description"]


class CustomerSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)

    class Meta:
        model = Customer
        fields = [
            "id",
            "first_name",
            "last_name",
            "organization_name",
            "middle_name",
            "full_name",
            "phone",
            "email",
            "address",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class WaterAccountSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.full_name", read_only=True)
    classification_name = serializers.CharField(source="classification.name", read_only=True)
    total_billed = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    total_paid = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    balance = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = WaterAccount
        fields = [
            "id",
            "account_number",
            "customer",
            "customer_name",
            "classification",
            "classification_name",
            "address",
            "barangay",
            "status",
            "total_billed",
            "total_paid",
            "balance",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "total_billed",
            "total_paid",
            "balance",
            "created_at",
            "updated_at",
        ]


class MeterSerializer(serializers.ModelSerializer):
    account_number = serializers.CharField(source="account.account_number", read_only=True)

    class Meta:
        model = Meter
        fields = [
            "id",
            "serial_number",
            "account",
            "account_number",
            "size",
            "installation_date",
            "initial_reading",
            "is_active",
            "retired_at",
            "retirement_reason",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]


class TariffBracketSerializer(serializers.ModelSerializer):
    class Meta:
        model = TariffBracket
        fields = ["id", "tier_order", "lower_bound", "upper_bound", "rate"]


class TariffSerializer(serializers.ModelSerializer):
    classification_name = serializers.CharField(source="classification.name", read_only=True)
    brackets = TariffBracketSerializer(many=True, read_only=True)

    class Meta:
        model = Tariff
        fields = [
            "id",
            "name",
            "classification",
            "classification_name",
            "effective_date",
            "end_date",
            "base_charge",
            "description",
            "brackets",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class BillSerializer(serializers.ModelSerializer):
    account_number = serializers.CharField(source="account.account_number", read_only=True)
    tariff_name = serializers.CharField(source="tariff.name", read_only=True)
    issuing_username = serializers.CharField(source="issuing_user.username", read_only=True)
    total_paid = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    remaining_balance = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = Bill
        fields = [
            "id",
            "bill_number",
            "account",
            "account_number",
            "reading",
            "tariff",
            "tariff_name",
            "billing_period",
            "current_reading",
            "previous_reading",
            "consumption",
            "amount",
            "total_paid",
            "remaining_balance",
            "tariff_snapshot",
            "issuing_user",
            "issuing_username",
            "payment_status",
            "issue_date",
            "due_date",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "bill_number",
            "current_reading",
            "previous_reading",
            "consumption",
            "amount",
            "total_paid",
            "remaining_balance",
            "tariff_snapshot",
            "created_at",
            "updated_at",
        ]


class PaymentSerializer(serializers.ModelSerializer):
    bill_number = serializers.CharField(source="bill.bill_number", read_only=True)
    account_number = serializers.CharField(source="bill.account.account_number", read_only=True)
    customer_name = serializers.CharField(source="bill.account.customer.full_name", read_only=True)
    posting_username = serializers.CharField(source="posting_user.username", read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "receipt_number",
            "bill",
            "bill_number",
            "account_number",
            "customer_name",
            "amount",
            "payment_date",
            "posting_user",
            "posting_username",
            "remarks",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "bill_number",
            "account_number",
            "customer_name",
            "posting_user",
            "posting_username",
            "created_at",
            "updated_at",
        ]


class PaymentCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = [
            "bill",
            "amount",
            "receipt_number",
            "payment_date",
            "remarks",
        ]

    def validate_amount(self, value):
        if value <= Decimal("0.00"):
            raise serializers.ValidationError("Payment amount must be greater than zero.")
        return value

    def validate(self, data):
        bill = data.get("bill")
        amount = data.get("amount")
        if bill and amount:
            if amount > bill.remaining_balance:
                raise serializers.ValidationError(
                    f"Payment amount ₱{amount} exceeds remaining bill balance of "
                    f"₱{bill.remaining_balance}."
                )
        return data
