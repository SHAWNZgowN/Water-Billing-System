from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path

from .forms import ReadingImportUploadForm, RejectReadingsForm
from .models import (
    AccountClassification,
    AuditLog,
    Customer,
    Meter,
    MeterReading,
    ReadingImportBatch,
    ReadingImportRow,
    WaterAccount,
)
from .permissions import AdminOnlyMixin, SupervisorOrAdminMixin
from .services import MeterReadingService, ReadingImportService


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """Read-only admin for audit trail."""

    list_display = ("timestamp", "actor", "action", "target_type", "target_id")
    list_filter = ("action", "target_type", "timestamp")
    search_fields = ("actor__username", "action", "target_type", "reason")
    readonly_fields = (
        "actor",
        "action",
        "target_type",
        "target_id",
        "timestamp",
        "reason",
        "old_snapshot",
        "new_snapshot",
    )
    date_hierarchy = "timestamp"
    ordering = ("-timestamp",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AccountClassification)
class AccountClassificationAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = ("name", "is_active", "description")
    list_filter = ("is_active",)
    search_fields = ("name", "description")


@admin.register(Customer)
class CustomerAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = ("full_name", "phone", "email", "address")
    search_fields = (
        "first_name",
        "last_name",
        "organization_name",
        "email",
        "phone",
        "address",
    )
    ordering = ("last_name", "first_name")


@admin.register(WaterAccount)
class WaterAccountAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = ("account_number", "customer", "classification", "barangay", "status")
    list_filter = ("status", "classification", "barangay")
    list_select_related = ("customer", "classification")
    search_fields = (
        "account_number",
        "customer__first_name",
        "customer__last_name",
        "customer__organization_name",
        "address",
        "meters__serial_number",
    )
    ordering = ("account_number",)
    date_hierarchy = "created_at"


@admin.register(Meter)
class MeterAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = ("serial_number", "account", "size", "installation_date", "is_active")
    list_filter = ("is_active", "size")
    list_select_related = ("account", "account__customer")
    search_fields = (
        "serial_number",
        "account__account_number",
        "account__customer__first_name",
        "account__customer__last_name",
        "account__customer__organization_name",
    )
    ordering = ("serial_number",)
    readonly_fields = ("created_at",)


class ReadingImportRowInline(admin.TabularInline):
    """Inline view of rows within a ReadingImportBatch."""

    model = ReadingImportRow
    extra = 0
    can_delete = False
    fields = (
        "row_number",
        "account_number",
        "meter_serial_number",
        "billing_period",
        "reading_date",
        "current_reading",
        "consumption",
        "is_abnormal",
        "status",
        "error_message",
    )
    readonly_fields = (
        "row_number",
        "account_number",
        "meter_serial_number",
        "billing_period",
        "reading_date",
        "current_reading",
        "consumption",
        "is_abnormal",
        "status",
        "error_message",
    )

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ReadingImportBatch)
class ReadingImportBatchAdmin(SupervisorOrAdminMixin, admin.ModelAdmin):
    """Admin interface for managing and confirming CSV meter reading batches."""

    list_display = (
        "id",
        "original_filename",
        "uploader",
        "uploaded_at",
        "status",
        "total_rows",
        "valid_rows_count",
        "error_rows_count",
    )
    list_filter = ("status", "uploaded_at")
    search_fields = ("original_filename", "uploader__username", "notes")
    readonly_fields = (
        "original_filename",
        "uploader",
        "uploaded_at",
        "status",
        "total_rows",
        "valid_rows_count",
        "error_rows_count",
        "file",
        "notes",
    )
    ordering = ("-uploaded_at",)
    date_hierarchy = "uploaded_at"
    inlines = [ReadingImportRowInline]
    actions = ["confirm_selected_batches"]

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "<path:object_id>/confirm/",
                self.admin_site.admin_view(self.confirm_batch_view),
                name="billing_readingimportbatch_confirm",
            ),
        ]
        return custom_urls + urls

    def add_view(self, request, form_url="", extra_context=None):
        if not self._is_supervisor_or_admin(request):
            raise PermissionDenied(
                "Only supervisors or administrators can upload reading imports."
            )

        if request.method == "POST":
            form = ReadingImportUploadForm(request.POST, request.FILES)
            if form.is_valid():
                uploaded_file = form.cleaned_data["file"]
                notes = form.cleaned_data.get("notes", "")
                try:
                    batch = ReadingImportService.preview_import(
                        file=uploaded_file,
                        original_filename=uploaded_file.name,
                        uploader=request.user,
                        notes=notes,
                    )
                    self.message_user(
                        request,
                        f"CSV preview created for '{batch.original_filename}'. "
                        f"{batch.valid_rows_count} valid rows, {batch.error_rows_count} errors.",
                        messages.SUCCESS,
                    )
                    return redirect("admin:billing_readingimportbatch_change", batch.pk)
                except Exception as exc:
                    form.add_error(None, str(exc))
        else:
            form = ReadingImportUploadForm()

        context = {
            **self.admin_site.each_context(request),
            "form": form,
            "title": "Upload Meter Reading CSV",
            "opts": self.model._meta,
            **(extra_context or {}),
        }
        return TemplateResponse(
            request,
            "admin/billing/readingimportbatch/upload_form.html",
            context,
        )

    def confirm_batch_view(self, request, object_id):
        if not self._is_supervisor_or_admin(request):
            raise PermissionDenied("Only supervisors or administrators can confirm imports.")

        batch = get_object_or_404(ReadingImportBatch, pk=object_id)
        if request.method == "POST":
            try:
                readings = ReadingImportService.confirm_import(batch, request.user)
                self.message_user(
                    request,
                    f"Successfully confirmed batch #{batch.pk}. "
                    f"Created {len(readings)} pending meter readings.",
                    messages.SUCCESS,
                )

            except Exception as exc:
                self.message_user(
                    request,
                    f"Failed to confirm batch #{batch.pk}: {exc}",
                    messages.ERROR,
                )
        return redirect("admin:billing_readingimportbatch_change", batch.pk)

    @admin.action(description="Confirm selected previewed batches")
    def confirm_selected_batches(self, request, queryset):
        if not self._is_supervisor_or_admin(request):
            self.message_user(request, "Permission denied.", messages.ERROR)
            return

        confirmed_count = 0
        for batch in queryset:
            if batch.status == ReadingImportBatch.Status.PREVIEWED:
                try:
                    readings = ReadingImportService.confirm_import(batch, request.user)
                    confirmed_count += len(readings)
                    self.message_user(
                        request,
                        f"Confirmed batch #{batch.pk} ({len(readings)} readings created).",
                        messages.SUCCESS,
                    )
                except Exception as exc:
                    self.message_user(
                        request,
                        f"Batch #{batch.pk} confirmation error: {exc}",
                        messages.ERROR,
                    )
            else:
                self.message_user(
                    request,
                    f"Batch #{batch.pk} is already {batch.status} and was skipped.",
                    messages.WARNING,
                )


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
            except Exception as exc:
                self.message_user(
                    request,
                    f"Error approving reading #{reading.pk}: {exc}",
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
            except Exception as exc:
                self.message_user(
                    request,
                    f"Error holding reading #{reading.pk}: {exc}",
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
                        except Exception as exc:
                            self.message_user(
                                request,
                                f"Error rejecting reading #{reading.pk}: {exc}",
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
