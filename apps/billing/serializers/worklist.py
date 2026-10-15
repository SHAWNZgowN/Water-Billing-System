"""Worklist output serializers for Issue #46.

Explicit read-only contracts for the Meter Reader route worklist. Views
build plain dicts with bulk-fetched readings; these serializers validate
and render that shape so the API boundary stays explicit.
"""

from rest_framework import serializers


class WorklistStopSerializer(serializers.Serializer):
    """One ordered active Route Stop enriched with reading state."""

    route_stop_id = serializers.IntegerField(read_only=True)
    sequence = serializers.IntegerField(read_only=True)
    account_number = serializers.CharField(read_only=True)
    customer_name = serializers.CharField(read_only=True)
    address = serializers.CharField(read_only=True)
    barangay = serializers.CharField(read_only=True)
    account_status = serializers.CharField(read_only=True)
    meter_serial_number = serializers.CharField(read_only=True)
    meter_initial_reading = serializers.DecimalField(
        max_digits=10, decimal_places=3, read_only=True
    )
    meter_is_active = serializers.BooleanField(read_only=True)
    is_writable = serializers.BooleanField(read_only=True)
    previous_reading = serializers.DecimalField(max_digits=10, decimal_places=3, read_only=True)
    reading_state = serializers.ChoiceField(
        choices=["not_started", "pending", "held", "approved", "rejected"],
        read_only=True,
    )
    reading_id = serializers.IntegerField(read_only=True, allow_null=True, default=None)
    current_reading = serializers.DecimalField(
        max_digits=10, decimal_places=3, read_only=True, allow_null=True, default=None
    )
    consumption = serializers.DecimalField(
        max_digits=10, decimal_places=3, read_only=True, allow_null=True, default=None
    )
    is_abnormal = serializers.BooleanField(read_only=True, default=False)
    meter_condition = serializers.CharField(read_only=True, allow_null=True, default=None)
    has_image = serializers.BooleanField(read_only=True, default=False)
    image_url = serializers.CharField(read_only=True, allow_null=True, default=None)


class WorklistAssignmentSerializer(serializers.Serializer):
    """One active Route Assignment with ordered stops and progress totals."""

    assignment_id = serializers.IntegerField(read_only=True)
    route_id = serializers.IntegerField(read_only=True)
    route_name = serializers.CharField(read_only=True)
    route_code = serializers.CharField(read_only=True)
    billing_period = serializers.CharField(read_only=True)
    status = serializers.CharField(read_only=True)
    total_stops = serializers.IntegerField(read_only=True)
    completed_stops = serializers.IntegerField(read_only=True)
    remaining_stops = serializers.IntegerField(read_only=True)
    stops = WorklistStopSerializer(many=True, read_only=True)
