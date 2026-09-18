from rest_framework import serializers

from .models import (
    AccountClassification,
    Bill,
    Customer,
    Meter,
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
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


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
            "tariff_snapshot",
            "created_at",
            "updated_at",
        ]
