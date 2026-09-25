import re
from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from ..models import Meter, MeterReading, WaterAccount
from ..services.tariff import TariffService


class PlumberReadingSubmissionSerializer(serializers.Serializer):
    """Serializer for plumber meter reading submission with domain validation."""

    account_number = serializers.CharField(
        max_length=50,
        required=True,
        help_text="Target water account number.",
    )
    meter_serial_number = serializers.CharField(
        max_length=50,
        required=True,
        help_text="Installed meter serial number.",
    )
    billing_period = serializers.CharField(
        max_length=7,
        required=True,
        help_text="Billing period in YYYY-MM format.",
    )
    reading_date = serializers.DateField(
        required=True,
        help_text="Observation date in YYYY-MM-DD format.",
    )
    current_reading = serializers.DecimalField(
        max_digits=10,
        decimal_places=3,
        min_value=Decimal("0.000"),
        required=True,
        help_text="Current meter index value.",
    )
    remarks = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        help_text="Optional field notes or physical conditions.",
    )
    client_submission_id = serializers.UUIDField(
        required=True,
        help_text="Client-generated unique submission UUID.",
    )

    def to_internal_value(self, data):
        """Map client submission UUID aliases before standard validation."""
        if hasattr(data, "copy"):
            mutable_data = data.copy()
        else:
            mutable_data = dict(data)

        if "client_submission_id" not in mutable_data:
            if "client_submission_uuid" in mutable_data:
                mutable_data["client_submission_id"] = mutable_data["client_submission_uuid"]
            elif "submission_uuid" in mutable_data:
                mutable_data["client_submission_id"] = mutable_data["submission_uuid"]

        return super().to_internal_value(mutable_data)

    def validate_billing_period(self, value: str) -> str:
        """Confirm billing_period follows strict YYYY-MM format."""
        if not re.match(r"^\d{4}-(0[1-9]|1[0-2])$", value):
            raise serializers.ValidationError(
                f"Invalid billing period format '{value}'. Expected YYYY-MM."
            )
        return value

    def validate_reading_date(self, value: date) -> date:
        """Confirm reading_date is not in the future."""
        if value > date.today():
            raise serializers.ValidationError("Reading date cannot be in the future.")
        return value

    def validate_current_reading(self, value: Decimal) -> Decimal:
        """Confirm current reading is non-negative."""
        if value < Decimal("0.000"):
            raise serializers.ValidationError("Current reading cannot be negative.")
        return value

    def validate(self, attrs: dict) -> dict:
        """Cross-field domain validation for account, meter, previous reading, and tariff."""
        account_number = attrs["account_number"]
        meter_serial_number = attrs["meter_serial_number"]
        billing_period = attrs["billing_period"]
        current_reading = attrs["current_reading"]

        # 1. Account existence
        try:
            account = WaterAccount.objects.select_related("classification", "customer").get(
                account_number=account_number
            )
        except WaterAccount.DoesNotExist:
            raise serializers.ValidationError(
                {"account_number": f"Account '{account_number}' not found."}
            )

        # 2. Meter existence
        try:
            meter = Meter.objects.select_related("account").get(serial_number=meter_serial_number)
        except Meter.DoesNotExist:
            raise serializers.ValidationError(
                {"meter_serial_number": f"Meter '{meter_serial_number}' not found."}
            )

        # 3. Meter belongs to account
        if meter.account_id != account.id:
            raise serializers.ValidationError(
                {
                    "meter_serial_number": (
                        f"Meter '{meter_serial_number}' does not belong "
                        f"to account '{account_number}'."
                    )
                }
            )

        # 4. Meter is active
        if not meter.is_active:
            raise serializers.ValidationError(
                {"meter_serial_number": f"Meter '{meter_serial_number}' is inactive."}
            )

        # 5. Duplicate account and billing-period reading
        if MeterReading.objects.filter(account=account, billing_period=billing_period).exists():
            raise serializers.ValidationError(
                {
                    "billing_period": (
                        f"Reading for account '{account.account_number}' "
                        f"and period '{billing_period}' already exists."
                    )
                }
            )

        # 6. Previous Approved reading or meter initial reading
        prev_approved = (
            MeterReading.objects.filter(
                account=account,
                meter=meter,
                status=MeterReading.Status.APPROVED,
            )
            .order_by("-reading_date", "-billing_period")
            .first()
        )
        if prev_approved:
            previous_reading = prev_approved.current_reading
        else:
            previous_reading = meter.initial_reading

        # 7. Current reading >= previous reading
        consumption = current_reading - previous_reading
        if consumption < Decimal("0.000"):
            raise serializers.ValidationError(
                {
                    "current_reading": (
                        f"Current reading ({current_reading}) cannot be less than "
                        f"previous reading ({previous_reading})."
                    )
                }
            )

        # 8. Tariff coverage check
        try:
            tariff = TariffService.get_tariff_for_period(account.classification, billing_period)
        except DjangoValidationError as exc:
            msg = exc.messages[0] if hasattr(exc, "messages") and exc.messages else str(exc)
            raise serializers.ValidationError({"billing_period": msg})

        # Inject resolved domain objects for service execution
        attrs["account"] = account
        attrs["meter"] = meter
        attrs["previous_reading"] = previous_reading
        attrs["consumption"] = consumption
        attrs["tariff"] = tariff

        return attrs


class PlumberTariffSummarySerializer(serializers.Serializer):
    """Sanitized tariff summary for plumber reading preview."""

    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)
    version = serializers.CharField(source="name", read_only=True)
    effective_date = serializers.DateField(read_only=True)


class PlumberReadingResponseSerializer(serializers.Serializer):
    """Sanitized response serializer for plumber reading submission preview.

    Exposes calculation preview without customer PII or account balances.
    """

    reading_id = serializers.IntegerField(source="id", read_only=True)
    id = serializers.IntegerField(read_only=True)
    status = serializers.CharField(read_only=True)
    account_number = serializers.CharField(source="account.account_number", read_only=True)
    meter_serial_number = serializers.CharField(source="meter.serial_number", read_only=True)
    billing_period = serializers.CharField(read_only=True)
    reading_date = serializers.DateField(read_only=True)
    current_reading = serializers.DecimalField(max_digits=10, decimal_places=3, read_only=True)
    previous_reading = serializers.DecimalField(max_digits=10, decimal_places=3, read_only=True)
    consumption = serializers.DecimalField(max_digits=10, decimal_places=3, read_only=True)
    is_abnormal = serializers.BooleanField(read_only=True)
    remarks = serializers.CharField(read_only=True)
    tariff_id = serializers.IntegerField(read_only=True)
    tariff_version = serializers.CharField(read_only=True)
    tariff = PlumberTariffSummarySerializer(read_only=True)
    estimated_amount = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    breakdown = serializers.ListField(child=serializers.DictField(), read_only=True)
