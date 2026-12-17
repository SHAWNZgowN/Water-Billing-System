import logging

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path

from ..forms import ReadingImportUploadForm
from ..models import ReadingImportBatch, ReadingImportRow
from ..permissions import SupervisorOrAdminMixin, is_office_staff, is_supervisor_or_admin
from ..reports import ExportService
from ..services import ReadingImportService

logger = logging.getLogger(__name__)


class BoundedReadingImportRowFormSet(forms.BaseInlineFormSet):
    """Bound inline preview rows so large CSV batches do not overload the Admin page."""

    max_inline_rows = 100

    def get_queryset(self):
        if not hasattr(self, "_queryset"):
            qs = super().get_queryset()
            self._queryset = qs[: self.max_inline_rows]
        return self._queryset


class ReadingImportRowInline(admin.TabularInline):
    """Inline view of rows within a ReadingImportBatch (capped to first 100 rows)."""

    model = ReadingImportRow
    formset = BoundedReadingImportRowFormSet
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

    def has_view_permission(self, request, obj=None):
        return is_supervisor_or_admin(request.user)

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
    list_select_related = ("uploader",)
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
    actions = [
        "confirm_selected_batches",
        "export_batch_results_csv",
        "export_invalid_rows_csv",
        "export_abnormal_rows_csv",
    ]

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "<path:object_id>/confirm/",
                self.admin_site.admin_view(self.confirm_batch_view),
                name="billing_readingimportbatch_confirm",
            ),
            path(
                "<path:object_id>/export/",
                self.admin_site.admin_view(self.export_batch_csv_view),
                name="billing_readingimportbatch_export_csv",
            ),
            path(
                "<path:object_id>/export-invalid/",
                self.admin_site.admin_view(self.export_invalid_csv_view),
                name="billing_readingimportbatch_export_invalid",
            ),
            path(
                "<path:object_id>/export-abnormal/",
                self.admin_site.admin_view(self.export_abnormal_csv_view),
                name="billing_readingimportbatch_export_abnormal",
            ),
        ]
        return custom_urls + urls

    def export_batch_csv_view(self, request, object_id):
        """Export all rows (import results) for a reading import batch."""
        if not is_office_staff(request.user):
            raise PermissionDenied("Only office staff members can export batch results.")
        batch = get_object_or_404(ReadingImportBatch, pk=object_id)
        status_filter = request.GET.get("filter")
        return ExportService.export_import_batch_to_csv(batch, status_filter=status_filter)

    def export_invalid_csv_view(self, request, object_id):
        """Export invalid rows for a reading import batch."""
        if not is_office_staff(request.user):
            raise PermissionDenied("Only office staff members can export invalid rows.")
        batch = get_object_or_404(ReadingImportBatch, pk=object_id)
        return ExportService.export_import_batch_to_csv(batch, status_filter="invalid")

    def export_abnormal_csv_view(self, request, object_id):
        """Export abnormal rows for a reading import batch."""
        if not is_office_staff(request.user):
            raise PermissionDenied("Only office staff members can export abnormal rows.")
        batch = get_object_or_404(ReadingImportBatch, pk=object_id)
        return ExportService.export_import_batch_to_csv(batch, status_filter="abnormal")

    @admin.action(description="Export import results for selected batches (CSV)")
    def export_batch_results_csv(self, request, queryset):
        """Admin action to export all rows for selected batch(es)."""
        if not is_office_staff(request.user):
            self.message_user(request, "Permission denied.", messages.ERROR)
            return
        return ExportService.export_import_batch_to_csv(queryset)

    @admin.action(description="Export invalid rows for selected batches (CSV)")
    def export_invalid_rows_csv(self, request, queryset):
        """Admin action to export invalid rows for selected batch(es)."""
        if not is_office_staff(request.user):
            self.message_user(request, "Permission denied.", messages.ERROR)
            return
        return ExportService.export_import_batch_to_csv(queryset, status_filter="invalid")

    @admin.action(description="Export abnormal rows for selected batches (CSV)")
    def export_abnormal_rows_csv(self, request, queryset):
        """Admin action to export abnormal rows for selected batch(es)."""
        if not is_office_staff(request.user):
            self.message_user(request, "Permission denied.", messages.ERROR)
            return
        return ExportService.export_import_batch_to_csv(queryset, status_filter="abnormal")

    def add_view(self, request, form_url="", extra_context=None):
        if not is_supervisor_or_admin(request.user):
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
                except (ValidationError, PermissionDenied) as exc:
                    form.add_error(None, str(exc))
                except Exception as exc:
                    logger.exception("Unexpected error during CSV preview import")
                    form.add_error(None, f"Unexpected error during import: {exc}")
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
        if not is_supervisor_or_admin(request.user):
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
            except (ValidationError, PermissionDenied) as exc:
                self.message_user(
                    request,
                    f"Failed to confirm batch #{batch.pk}: {exc}",
                    messages.ERROR,
                )
            except Exception as exc:
                logger.exception("Unexpected error confirming batch #%s", batch.pk)
                self.message_user(
                    request,
                    f"Failed to confirm batch #{batch.pk}: {exc}",
                    messages.ERROR,
                )
            return redirect("admin:billing_readingimportbatch_change", batch.pk)

        context = {
            **self.admin_site.each_context(request),
            "title": f"Confirm Import Batch #{batch.pk}",
            "batch": batch,
            "opts": self.model._meta,
        }
        return TemplateResponse(
            request,
            "admin/billing/readingimportbatch/confirm_batch.html",
            context,
        )

    @admin.action(description="Confirm selected previewed batches")
    def confirm_selected_batches(self, request, queryset):
        if not is_supervisor_or_admin(request.user):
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
                except (ValidationError, PermissionDenied) as exc:
                    self.message_user(
                        request,
                        f"Batch #{batch.pk} confirmation error: {exc}",
                        messages.ERROR,
                    )
                except Exception as exc:
                    logger.exception("Unexpected error confirming batch #%s in action", batch.pk)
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
