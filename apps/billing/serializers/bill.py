from rest_framework import serializers

from ..models import Bill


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
