from rest_framework import serializers

from ..models import AccountClassification, WaterAccount


class AccountClassificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = AccountClassification
        fields = ["id", "name", "is_active", "description"]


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
