from rest_framework import serializers

from .models import AccountClassification, Customer, Meter, WaterAccount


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
