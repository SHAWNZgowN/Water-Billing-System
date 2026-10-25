"""Reading-history output serializer.

Explicit read-only contract for the Meter Reader reading history/detail
boundary. Views build plain dicts from bulk-fetched readings; this serializer
validates and renders that shape so the API boundary stays explicit.
Image access is exposed only through the permission-checked image endpoint,
never as a raw storage URL.
"""

from rest_framework import serializers


class ReadingHistorySerializer(serializers.Serializer):
    """One submitted meter reading with submitted values and server outcome."""

    reading_id = serializers.IntegerField(
        read_only=True,
        help_text=(
            "Server-assigned Meter Reading identity; use it for the detail and image endpoints."
        ),
    )
    status = serializers.ChoiceField(
        choices=["pending", "held", "approved", "rejected"],
        read_only=True,
        help_text=(
            "Reading Review Status decided by the backend: pending, held, "
            "approved, or rejected. Clients must display it, not infer it."
        ),
    )
    account_number = serializers.CharField(
        read_only=True,
        help_text="Water Account number of the submitted observation.",
    )
    meter_serial_number = serializers.CharField(
        read_only=True,
        help_text="Meter serial number of the submitted observation.",
    )
    billing_period = serializers.CharField(
        read_only=True,
        help_text="Billing Period of the observation in YYYY-MM format.",
    )
    reading_date = serializers.DateField(
        read_only=True,
        help_text="Field observation date in YYYY-MM-DD format.",
    )
    current_reading = serializers.DecimalField(
        max_digits=10,
        decimal_places=3,
        read_only=True,
        help_text="Meter index submitted by the Meter Reader.",
    )
    previous_reading = serializers.DecimalField(
        max_digits=10,
        decimal_places=3,
        read_only=True,
        help_text=(
            "Previous applicable reading selected by the server; clients must not recompute it."
        ),
    )
    consumption = serializers.DecimalField(
        max_digits=10,
        decimal_places=3,
        read_only=True,
        help_text="Server-calculated consumption (current minus previous reading).",
    )
    is_abnormal = serializers.BooleanField(
        read_only=True,
        help_text="Server-calculated abnormal-consumption flag.",
    )
    meter_condition = serializers.CharField(
        read_only=True,
        help_text=(
            "Submitted observational Meter Condition: normal, damaged, leaking, "
            "inaccessible, suspected_tampering, or other. It does not change "
            "review status or billability."
        ),
    )
    route_stop_id = serializers.IntegerField(
        read_only=True,
        allow_null=True,
        default=None,
        help_text=(
            "Route Stop linked to the observation, or null for staff-imported "
            "readings that have no Route Stop."
        ),
    )
    remarks = serializers.CharField(
        read_only=True,
        allow_blank=True,
        default="",
        help_text="Optional remarks submitted with the observation.",
    )
    rejection_reason = serializers.CharField(
        read_only=True,
        allow_blank=True,
        default="",
        help_text=(
            "Reviewer reason when status is rejected; empty otherwise. Display it "
            "with the rejected status."
        ),
    )
    client_submission_id = serializers.UUIDField(
        read_only=True,
        allow_null=True,
        default=None,
        help_text=(
            "Client-generated idempotency UUID scoped to the submitting user, or "
            "null for staff-imported readings."
        ),
    )
    is_billable = serializers.BooleanField(
        read_only=True,
        help_text=(
            "Server-authoritative billability; true only when the reading is "
            "approved and eligible for billing."
        ),
    )
    has_image = serializers.BooleanField(
        read_only=True,
        default=False,
        help_text="Whether a meter image is attached to the reading.",
    )
    image_url = serializers.CharField(
        read_only=True,
        allow_null=True,
        default=None,
        help_text=(
            "Permission-checked image endpoint path to fetch with the Bearer "
            "token. Never a public media URL; null when no image is attached."
        ),
    )
