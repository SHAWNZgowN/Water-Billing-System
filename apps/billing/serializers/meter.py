from rest_framework import serializers

from ..models import Meter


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
