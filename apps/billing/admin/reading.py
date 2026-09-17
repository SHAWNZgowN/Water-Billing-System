import logging

from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse

from ..forms import RejectReadingsForm
from ..models import MeterReading
from ..permissions import SupervisorOrAdminMixin
from ..services import MeterReadingService

logger = logging.getLogger(__name__)


@admin.register(MeterReading)
class MeterReadingAdmin(SupervisorOrAdminMixin, admin.ModelAdmin):
    """Admin interface for supervisor disposition (approve, hold, reject) of meter readings."""

    list_display = (
        "account",
        "meter",
        "billing_period",
        "reading_date",
        "current_reading",
        "previous_reading",
        "consumption",
        "is_abnormal",
        "status",
        "submitting_user",
        "reviewed_by",
    )
    list_filter = ("batch", "billing_period", "status", "is_abnormal")
    search_fields = (
        "account__account_number",
        "meter__serial_number",
        "billing_period",
        "remarks",
        "submitting_user__username",
        "reviewed_by__username",
    )
    list_select_related = (
        "account",
        "account__customer",
        "meter",
        "submitting_user",
        "reviewed_by",
        "batch",
    )
    readonly_fields = (
        "account",
        "meter",
        "billing_period",
        "reading_date",
        "current_reading",
        "previous_reading",
        "consumption",
        "remarks",
        "submitting_user",
        "batch",
        "is_abnormal",
        "status",
        "reviewed_by",
        "reviewed_at",
        "rejection_reason",
        "created_at",
        "updated_at",
    )
    ordering = ("-reading_date", "account__account_number")
    date_hierarchy = "reading_date"
    actions = [
        "approve_selected_readings",
        "hold_selected_readings",
        "reject_selected_readings",
    ]

    @admin.action(description="Approve selected normal pending readings")
    def approve_selected_readings(self, request, queryset):
        if not self._is_supervisor_or_admin(request):
            self.message_user(request, "Permission denied.", messages.ERROR)
            return

        approved = 0
        skipped_abnormal = 0
        for reading in queryset:
            if reading.status == MeterReading.Status.APPROVED:
                continue
            if reading.status == MeterReading.Status.REJECTED:
                continue
            if reading.status == MeterReading.Status.PENDING and reading.is_abnormal:
                skipped_abnormal += 1
                continue
            try:
                MeterReadingService.approve_reading(reading, request.user)
                approved += 1
            except (ValidationError, PermissionDenied) as exc:
                self.message_user(
                    request,
                    f"Error approving reading #{reading.pk}: {exc}",
                    messages.ERROR,
                )
            except Exception as exc:
                logger.exception("Unexpected error approving reading #%s", reading.pk)
                self.message_user(
                    request,
                    f"Unexpected error approving reading #{reading.pk}: {exc}",
                    messages.ERROR,
                )

        if approved:
            self.message_user(request, f"Approved {approved} reading(s).", messages.SUCCESS)
        if skipped_abnormal:
            self.message_user(
                request,
                f"Skipped {skipped_abnormal} abnormal reading(s). "
                "Review and hold or approve with notes individually.",
                messages.WARNING,
            )

    @admin.action(description="Hold selected readings for verification")
    def hold_selected_readings(self, request, queryset):
        if not self._is_supervisor_or_admin(request):
            self.message_user(request, "Permission denied.", messages.ERROR)
            return

        held = 0
        for reading in queryset:
            if reading.status != MeterReading.Status.PENDING:
                continue
            try:
                MeterReadingService.hold_reading(
                    reading, request.user, reason="Held from admin action."
                )
                held += 1
            except (ValidationError, PermissionDenied) as exc:
                self.message_user(
                    request,
                    f"Error holding reading #{reading.pk}: {exc}",
                    messages.ERROR,
                )
            except Exception as exc:
                logger.exception("Unexpected error holding reading #%s", reading.pk)
                self.message_user(
                    request,
                    f"Unexpected error holding reading #{reading.pk}: {exc}",
                    messages.ERROR,
                )

        if held:
            self.message_user(
                request, f"Held {held} reading(s) for verification.", messages.SUCCESS
            )

    @admin.action(description="Reject selected readings (requires reason)")
    def reject_selected_readings(self, request, queryset):
        if not self._is_supervisor_or_admin(request):
            self.message_user(request, "Permission denied.", messages.ERROR)
            return

        if "apply" in request.POST:
            form = RejectReadingsForm(request.POST)
            if form.is_valid():
                reason = form.cleaned_data["reason"]
                rejected = 0
                for reading in queryset:
                    if reading.status in (
                        MeterReading.Status.PENDING,
                        MeterReading.Status.HELD,
                    ):
                        try:
                            MeterReadingService.reject_reading(
                                reading, request.user, reason=reason
                            )
                            rejected += 1
                        except (ValidationError, PermissionDenied) as exc:
                            self.message_user(
                                request,
                                f"Error rejecting reading #{reading.pk}: {exc}",
                                messages.ERROR,
                            )
                        except Exception as exc:
                            logger.exception("Unexpected error rejecting reading #%s", reading.pk)
                            self.message_user(
                                request,
                                f"Unexpected error rejecting reading #{reading.pk}: {exc}",
                                messages.ERROR,
                            )
                self.message_user(request, f"Rejected {rejected} reading(s).", messages.SUCCESS)
                return HttpResponseRedirect(request.get_full_path())
        else:
            form = RejectReadingsForm()

        context = {
            **self.admin_site.each_context(request),
            "title": "Reject Meter Readings",
            "queryset": queryset,
            "form": form,
            "action_checkbox_name": helpers.ACTION_CHECKBOX_NAME,
        }
        return TemplateResponse(
            request,
            "admin/billing/meterreading/reject_readings_confirmation.html",
            context,
        )
