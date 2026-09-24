from decimal import Decimal

from rest_framework import serializers

from ..models import Payment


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
