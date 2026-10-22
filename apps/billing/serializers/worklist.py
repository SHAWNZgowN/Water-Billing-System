"""Worklist output serializers for Issue #46.

Explicit read-only contracts for the Meter Reader route worklist. Views
build plain dicts with bulk-fetched readings; these serializers validate
and render that shape so the API boundary stays explicit.
"""

from rest_framework import serializers


class WorklistStopSerializer(serializers.Serializer):
    """One ordered active Route Stop enriched with reading state."""

    route_stop_id = serializers.IntegerField(
        read_only=True,
        help_text="Route Stop primary key for this Water Account and Meter visit.",
    )
    sequence = serializers.IntegerField(
        read_only=True,
        help_text="Server-defined visit order within the Route; ascending and starting at 1.",
    )
    account_number = serializers.CharField(
        read_only=True,
        help_text="Water Account number to submit with the Meter Reading.",
    )
    customer_name = serializers.CharField(
        read_only=True,
        help_text="Customer full name responsible for the Water Account.",
    )
    address = serializers.CharField(
        read_only=True,
        help_text="Service location street address for the Water Account.",
    )
    barangay = serializers.CharField(
        read_only=True,
        help_text="Barangay of the service location.",
    )
    account_status = serializers.CharField(
        read_only=True,
        help_text="Water Account status (for example active, pending, or closed).",
    )
    meter_serial_number = serializers.CharField(
        read_only=True,
        help_text="Installed Meter serial number to submit with the Meter Reading.",
    )
    meter_initial_reading = serializers.DecimalField(
        max_digits=10,
        decimal_places=3,
        read_only=True,
        help_text="Meter installation reading used when no approved prior reading exists.",
    )
    meter_is_active = serializers.BooleanField(
        read_only=True,
        help_text="False when the Meter is retired or otherwise inactive.",
    )
    is_writable = serializers.BooleanField(
        read_only=True,
        help_text=(
            "True only when the Water Account and Meter are active and no "
            "current-period Meter Reading exists yet."
        ),
    )
    previous_reading = serializers.DecimalField(
        max_digits=10,
        decimal_places=3,
        read_only=True,
        help_text=(
            "Most recent approved Meter Reading for this account/meter with a "
            "Billing Period before the assignment period, or the Meter initial "
            "reading when none exists."
        ),
    )
    reading_state = serializers.ChoiceField(
        choices=["not_started", "pending", "held", "approved", "rejected"],
        read_only=True,
        help_text=(
            "Current-period Reading Review Status, or not_started when no Meter "
            "Reading exists for the assignment period."
        ),
    )
    reading_id = serializers.IntegerField(
        read_only=True,
        allow_null=True,
        default=None,
        help_text="Current-period Meter Reading primary key, or null when not_started.",
    )
    current_reading = serializers.DecimalField(
        max_digits=10,
        decimal_places=3,
        read_only=True,
        allow_null=True,
        default=None,
        help_text="Submitted current-period meter index, or null when not_started.",
    )
    consumption = serializers.DecimalField(
        max_digits=10,
        decimal_places=3,
        read_only=True,
        allow_null=True,
        default=None,
        help_text="Server-calculated consumption for the current-period reading.",
    )
    is_abnormal = serializers.BooleanField(
        read_only=True,
        default=False,
        help_text="Server-calculated abnormal-consumption flag for the current period.",
    )
    meter_condition = serializers.CharField(
        read_only=True,
        allow_null=True,
        default=None,
        help_text="Submitted Meter Condition, or null when not_started.",
    )
    has_image = serializers.BooleanField(
        read_only=True,
        default=False,
        help_text="True when the current-period reading has an attached meter image.",
    )
    image_url = serializers.CharField(
        read_only=True,
        allow_null=True,
        default=None,
        help_text=(
            "Permission-checked image endpoint path; null when no image exists. "
            "Fetch it with the Bearer access token."
        ),
    )


class WorklistAssignmentSerializer(serializers.Serializer):
    """One active Route Assignment with ordered stops and progress totals."""

    assignment_id = serializers.IntegerField(
        read_only=True,
        help_text="Route Assignment primary key for this Route and Billing Period.",
    )
    route_id = serializers.IntegerField(read_only=True, help_text="Route primary key.")
    route_name = serializers.CharField(
        read_only=True,
        help_text="Human-readable Route name.",
    )
    route_code = serializers.CharField(
        read_only=True,
        help_text="Stable short Route code for display and operational reference.",
    )
    billing_period = serializers.CharField(
        read_only=True,
        help_text="Billing Period in YYYY-MM format.",
    )
    status = serializers.CharField(
        read_only=True,
        help_text=(
            "Route Assignment status: active, completed, or cancelled. Meter "
            "Readers only receive active assignments."
        ),
    )
    total_stops = serializers.IntegerField(
        read_only=True,
        help_text="Number of active Route Stops in the assigned Route.",
    )
    completed_stops = serializers.IntegerField(
        read_only=True,
        help_text=(
            "Active Route Stops that already have a current-period Meter Reading "
            "in any review state."
        ),
    )
    remaining_stops = serializers.IntegerField(
        read_only=True,
        help_text="Active Route Stops still missing a current-period Meter Reading.",
    )
    stops = WorklistStopSerializer(
        many=True,
        read_only=True,
        help_text="Active Route Stops ordered by ascending sequence.",
    )
