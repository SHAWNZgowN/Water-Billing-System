import re
from datetime import date
from decimal import Decimal

from rest_framework import exceptions, serializers, status

from ..validators import validate_meter_reading_image


class IdempotencyConflictException(exceptions.APIException):
    """Legacy transport-level conflict; service now owns idempotency via ReadingSubmissionConflictError."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = (
        "A submission with this client_submission_id already exists with different payload data."
    )
    default_code = "idempotency_conflict"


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
    meter_image = serializers.ImageField(
        required=False,
        allow_null=True,
        default=None,
        validators=[validate_meter_reading_image],
        help_text="Optional photograph of the meter display taken during reading.",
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
        """Return parsed input unchanged.

        Stateful submission policy (account/meter resolution and eligibility,
        uniqueness, idempotency, previous Approved selection, consumption,
        tariff coverage) is owned solely by ``MeterReadingService.submit_reading``.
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

    reading_id = serializers.IntegerField(source="id", read_only=True)
    id = serializers.IntegerField(read_only=True)
    status = serializers.CharField(read_only=True)
    account_number = serializers.CharField(read_only=True)
    meter_serial_number = serializers.CharField(read_only=True)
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
    client_submission_id = serializers.UUIDField(read_only=True, required=False, allow_null=True)
    idempotent_replay = serializers.BooleanField(read_only=True, default=False)
    meter_image = serializers.SerializerMethodField(read_only=True)

    def get_meter_image(self, obj):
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
            "id": reading.pk,
            "status": reading.status,
            "account_number": reading.account.account_number,
            "meter_serial_number": reading.meter.serial_number,
            "billing_period": reading.billing_period,
            "reading_date": reading.reading_date,
            "current_reading": reading.current_reading,
            "previous_reading": reading.previous_reading,
            "consumption": reading.consumption,
            "is_abnormal": reading.is_abnormal,
            "remarks": reading.remarks,
            "tariff_id": tariff.pk if tariff is not None else None,
            "tariff_version": tariff.name if tariff is not None else None,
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
            "meter_image": reading.meter_image.url if reading.meter_image else None,
            "client_submission_id": reading.client_submission_id,
            "idempotent_replay": is_replay,
        }
        return super().to_representation(instance_dict)
