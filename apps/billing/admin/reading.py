import logging

from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html

from ..forms import RejectReadingsForm
from ..models import MeterReading
from ..permissions import (
    SupervisorOrAdminMixin,
    is_billing_clerk_or_admin,
    is_office_staff,
    is_supervisor_or_admin,
)
from ..reports import ExportService
from ..services import BillingService, ReadingReviewService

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
        "has_image",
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
        "client_submission_id",
    )
    list_select_related = (
        "account",
        "account__customer",
        "meter",
        "submitting_user",
        "reviewed_by",
        "batch",
    )
    fields = (
        "account",
        "meter",
        "billing_period",
        "reading_date",
        "current_reading",
        "previous_reading",
        "consumption",
        "remarks",
        "meter_image_display",
        "submitting_user",
        "client_submission_id",
        "batch",
        "is_abnormal",
        "status",
        "reviewed_by",
        "reviewed_at",
        "rejection_reason",
        "created_at",
        "updated_at",
    )
    readonly_fields = fields
    ordering = ("-reading_date", "account__account_number")
    date_hierarchy = "reading_date"

    @admin.display(description="Image", boolean=True)
    def has_image(self, obj):
        return bool(obj.meter_image and obj.meter_image.name)

    @admin.display(description="Meter Image")
    def meter_image_display(self, obj):
        """Securely display meter image preview and inspection link in admin change form.

        Only accessible by authenticated staff; links directly to the permission-checked
        streaming view rather than public media URLs.
        """
        if not obj or not obj.pk or not obj.meter_image:
            return "No meter image uploaded."

        url = reverse("plumber-reading-image", kwargs={"reading_id": obj.pk})
        img_style = (
            "max-height: 250px; max-width: 400px; border-radius: 4px; "
            "border: 1px solid #ccc; display: block; margin-bottom: 6px;"
        )
        return format_html(
            '<div style="margin-top: 4px;">'
            '<a href="{url}" target="_blank" rel="noopener noreferrer">'
            '<img src="{url}" alt="Meter Reading Display" style="{style}" />'
            "Inspect Meter Image"
            "</a>"
            "</div>",
            url=url,
            style=img_style,
        )

    meter_image = meter_image_display

    actions = [
        "approve_selected_readings",
        "hold_selected_readings",
        "reject_selected_readings",
        "generate_bills_for_selected_readings",
        "export_abnormal_readings_csv",
    ]

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "export-abnormal/",
                self.admin_site.admin_view(self.export_abnormal_readings_view),
                name="billing_meterreading_export_abnormal",
            ),
        ]
        return custom_urls + urls

    def export_abnormal_readings_view(self, request):
        """Export abnormal meter readings flagged for verification as CSV."""
        if not is_office_staff(request.user):
            raise PermissionDenied("Only office staff members can export abnormal readings.")

        billing_period = request.GET.get("billing_period")
        return ExportService.export_abnormal_readings_to_csv(billing_period=billing_period)

    @admin.action(description="Export abnormal readings to CSV")
    def export_abnormal_readings_csv(self, request, queryset):
        """Admin action to export abnormal meter readings to CSV."""
        if not is_office_staff(request.user):
            self.message_user(request, "Permission denied.", messages.ERROR)
            return
        return ExportService.export_abnormal_readings_to_csv(queryset=queryset)

    @admin.action(description="Approve selected normal pending readings")
    def approve_selected_readings(self, request, queryset):
        if not is_supervisor_or_admin(request.user):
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
                ReadingReviewService.approve_reading(reading, request.user)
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
        if not is_supervisor_or_admin(request.user):
            self.message_user(request, "Permission denied.", messages.ERROR)
            return

        held = 0
        for reading in queryset:
            if reading.status != MeterReading.Status.PENDING:
                continue
            try:
                ReadingReviewService.hold_reading(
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
        if not is_supervisor_or_admin(request.user):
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
                            ReadingReviewService.reject_reading(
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

    @admin.action(description="Generate bills for selected approved readings")
    def generate_bills_for_selected_readings(self, request, queryset):
        if not is_billing_clerk_or_admin(request.user):
            self.message_user(
                request,
                "Permission denied. Only billing clerks or administrators can generate bills.",
                messages.ERROR,
            )
            return

        eligible = queryset.filter(status=MeterReading.Status.APPROVED)
        non_eligible_count = queryset.exclude(status=MeterReading.Status.APPROVED).count()
        if non_eligible_count > 0:
            self.message_user(
                request,
                f"Skipped {non_eligible_count} non-approved reading(s). "
                "Only Approved readings can be billed.",
                messages.WARNING,
            )

        if not eligible.exists():
            self.message_user(
                request, "No eligible approved readings selected for billing.", messages.WARNING
            )
            return

        periods = set(eligible.values_list("billing_period", flat=True))
        total_created = 0
        total_skipped = 0

        for period in periods:
            period_account_ids = list(
                eligible.filter(billing_period=period).values_list("account_id", flat=True)
            )
            try:
                res = BillingService.generate_bills_for_period(
                    billing_period=period,
                    user=request.user,
                    account_ids=period_account_ids,
                )
                total_created += res.created_count
                total_skipped += res.skipped_count
            except ValidationError as exc:
                self.message_user(
                    request,
                    f"Error generating bills for period {period}: {exc}",
                    messages.ERROR,
                )

        if total_created:
            self.message_user(request, f"Generated {total_created} bill(s).", messages.SUCCESS)
        if total_skipped:
            self.message_user(
                request,
                f"{total_skipped} bill(s) were skipped as already generated.",
                messages.INFO,
            )
