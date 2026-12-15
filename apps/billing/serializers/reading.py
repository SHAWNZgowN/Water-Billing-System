import re
from datetime import date
from decimal import Decimal

from django.urls import reverse
from rest_framework import serializers

from ..validators import today_pht, validate_meter_reading_image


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
        help_text="Billing Period in strict YYYY-MM format; month must be 01 through 12.",
    )
    reading_date = serializers.DateField(
        required=True,
        help_text="Observation date in YYYY-MM-DD format; future dates are rejected.",
    )
    current_reading = serializers.DecimalField(
        max_digits=10,
        decimal_places=3,
        min_value=Decimal("0.000"),
        required=True,
        help_text="Non-negative meter index with at most 3 decimal places.",
    )
    remarks = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        help_text="Optional field notes or physical conditions; defaults to an empty string.",
    )
    meter_condition = serializers.ChoiceField(
        choices=[
            "normal",
            "damaged",
            "leaking",
            "inaccessible",
            "suspected_tampering",
            "other",
        ],
        required=False,
        default="normal",
        help_text=(
            "Observational Meter Condition; one of normal, damaged, leaking, "
            "inaccessible, suspected_tampering, or other. Defaults to normal."
        ),
    )
    meter_image = serializers.ImageField(
        required=False,
        allow_null=True,
        default=None,
        validators=[validate_meter_reading_image],
        help_text=("Optional JPEG or PNG meter photograph; maximum 5 MiB (5,242,880 bytes)."),
    )
    client_submission_id = serializers.UUIDField(
        required=True,
        help_text="Stable client-generated UUID reused for every retry of the queued observation.",
    )

    def to_internal_value(self, data):
        """Map client submission UUID aliases before standard validation."""
        if hasattr(data, "copy"):
            mutable_data = data.copy()
        else:
            mutable_data = dict(data)

        if mutable_data.get("meter_image") == "":
            mutable_data.pop("meter_image", None)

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
        """Confirm reading_date is not in the future (Philippine Standard Time)."""
        if value > today_pht():
            raise serializers.ValidationError("Reading date cannot be in the future.")
        return value

    def validate_current_reading(self, value: Decimal) -> Decimal:
        """Confirm current reading is non-negative."""
        if value < Decimal("0.000"):
            raise serializers.ValidationError("Current reading cannot be negative.")
        return value

    def validate(self, attrs: dict) -> dict:
        """Return parsed input unchanged.

        Stateful submission policy (account/meter resolution and eligibility,
        uniqueness, idempotency, previous Approved selection, consumption,
        tariff coverage) is owned solely by
        ``ReadingSubmissionService.submit_reading``.
        This serializer stays transport-only: field parsing, UUID alias
        normalization, primitive validation, and image type/size checks.
        """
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

    Model-driven: accepts a ``ReadingSubmissionResult`` service object and
    derives response fields from ``result.reading``, ``result.tariff``,
    ``result.calc_result``, and ``result.is_replay`` so views stay thin.
    """

    reading_id = serializers.IntegerField(read_only=True)
    status = serializers.ChoiceField(
        choices=["pending", "held", "approved", "rejected"],
        read_only=True,
        help_text="Server-authoritative Reading Review Status; a new submission is pending.",
    )
    account_number = serializers.CharField(read_only=True)
    meter_serial_number = serializers.CharField(read_only=True)
    billing_period = serializers.CharField(read_only=True)
    reading_date = serializers.DateField(read_only=True)
    current_reading = serializers.DecimalField(max_digits=10, decimal_places=3, read_only=True)
    previous_reading = serializers.DecimalField(
        max_digits=10,
        decimal_places=3,
        read_only=True,
        help_text="Server-selected previous approved or initial meter reading.",
    )
    consumption = serializers.DecimalField(
        max_digits=10,
        decimal_places=3,
        read_only=True,
        help_text="Server-calculated current_reading minus previous_reading.",
    )
    is_abnormal = serializers.BooleanField(
        read_only=True,
        help_text="Server-calculated abnormal-consumption flag.",
    )
    meter_condition = serializers.ChoiceField(
        choices=[
            "normal",
            "damaged",
            "leaking",
            "inaccessible",
            "suspected_tampering",
            "other",
        ],
        read_only=True,
        help_text="Submitted observational Meter Condition; it does not alter billing.",
    )
    route_stop_id = serializers.IntegerField(read_only=True, allow_null=True, required=False)
    remarks = serializers.CharField(read_only=True)
    tariff = PlumberTariffSummarySerializer(read_only=True)
    estimated_amount = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        read_only=True,
        help_text=(
            "Server-authoritative tariff preview; no official Bill is created by submission."
        ),
    )
    breakdown = serializers.ListField(
        child=serializers.DictField(),
        read_only=True,
        help_text="Server-authoritative tariff bracket calculation preview.",
    )
    client_submission_id = serializers.UUIDField(read_only=True, required=False, allow_null=True)
    idempotent_replay = serializers.BooleanField(read_only=True, default=False)
    meter_image = serializers.SerializerMethodField(
        read_only=True,
        help_text=(
            "Permission-checked image endpoint reference, or null when no image was attached."
        ),
    )

    def get_meter_image(self, obj) -> str | None:
        # Active path always supplies a resolved URL string or None.
        if isinstance(obj, dict):
            return obj.get("meter_image")
        return None

    def to_representation(self, instance):
        # Unpack service-layer result object (duck-typed to avoid import cycle).
        reading = instance.reading
        tariff = instance.tariff
        calc_result = instance.calc_result or {}
        is_replay = instance.is_replay

        instance_dict = {
            "reading_id": reading.pk,
            "status": reading.status,
            "account_number": reading.account.account_number,
            "meter_serial_number": reading.meter.serial_number,
            "billing_period": reading.billing_period,
            "reading_date": reading.reading_date,
            "current_reading": reading.current_reading,
            "previous_reading": reading.previous_reading,
            "consumption": reading.consumption,
            "is_abnormal": reading.is_abnormal,
            "meter_condition": reading.meter_condition,
            "route_stop_id": reading.route_stop_id,
            "remarks": reading.remarks,
            "tariff": (
                {
                    "id": tariff.pk,
                    "name": tariff.name,
                    "version": tariff.name,
                    "effective_date": tariff.effective_date,
                }
                if tariff is not None
                else None
            ),
            "estimated_amount": calc_result.get("total_amount"),
            "breakdown": calc_result.get("breakdown", []),
            # Permission-checked image endpoint, never raw storage URL
            # (same reference worklist/history expose).
            "meter_image": (
                reverse("plumber-reading-image", kwargs={"reading_id": reading.pk})
                if reading.meter_image and reading.meter_image.name
                else None
            ),
            "client_submission_id": reading.client_submission_id,
            "idempotent_replay": is_replay,
        }
        return super().to_representation(instance_dict)
