"""Reading-history output serializer for Issue #48.

Explicit read-only contract for the Meter Reader reading history/detail
boundary. Views build plain dicts from bulk-fetched readings; this serializer
validates and renders that shape so the API boundary stays explicit.
Image access is exposed only through the permission-checked image endpoint,
never as a raw storage URL.
"""

from rest_framework import serializers


class ReadingHistorySerializer(serializers.Serializer):
    """One submitted meter reading with review and idempotency identity."""

    reading_id = serializers.IntegerField(read_only=True)
    status = serializers.ChoiceField(
        choices=["pending", "held", "approved", "rejected"],
        read_only=True,
    )
    account_number = serializers.CharField(read_only=True)
    meter_serial_number = serializers.CharField(read_only=True)
    billing_period = serializers.CharField(read_only=True)
    reading_date = serializers.DateField(read_only=True)
    current_reading = serializers.DecimalField(max_digits=10, decimal_places=3, read_only=True)
    previous_reading = serializers.DecimalField(max_digits=10, decimal_places=3, read_only=True)
    consumption = serializers.DecimalField(max_digits=10, decimal_places=3, read_only=True)
    is_abnormal = serializers.BooleanField(read_only=True)
    meter_condition = serializers.CharField(read_only=True)
    route_stop_id = serializers.IntegerField(read_only=True, allow_null=True, default=None)
    remarks = serializers.CharField(read_only=True, allow_blank=True, default="")
    rejection_reason = serializers.CharField(read_only=True, allow_blank=True, default="")
    client_submission_id = serializers.UUIDField(read_only=True, allow_null=True, default=None)
    is_billable = serializers.BooleanField(read_only=True)
    has_image = serializers.BooleanField(read_only=True, default=False)
    image_url = serializers.CharField(read_only=True, allow_null=True, default=None)
