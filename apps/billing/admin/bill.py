import logging

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponseBadRequest, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html

from ..forms import GenerateBillsForm
from ..models import Bill
from ..permissions import BillingClerkOrAdminMixin, is_billing_clerk_or_admin, is_office_staff
from ..reports import ExportService
from ..services import BillingService

logger = logging.getLogger(__name__)


@admin.register(Bill)
class BillAdmin(BillingClerkOrAdminMixin, admin.ModelAdmin):
    """Admin interface for managing and reviewing generated utility bills."""

    list_display = (
        "bill_number",
        "account",
        "billing_period",
        "consumption_display",
        "amount_display",
        "total_paid_display",
        "balance_display",
        "payment_status",
        "issue_date",
        "post_payment_link",
        "statement_link",
    )
    list_filter = ("billing_period", "account__classification", "payment_status", "tariff")
    actions = ["export_selected_bills_csv"]
    search_fields = (
        "bill_number",
        "account__account_number",
        "account__customer__first_name",
        "account__customer__last_name",
        "account__customer__organization_name",
    )
    list_select_related = (
        "account",
        "account__customer",
        "tariff",
        "reading",
        "issuing_user",
    )
    readonly_fields = (
        "bill_number",
        "account",
        "reading",
        "tariff",
        "billing_period",
        "current_reading",
        "previous_reading",
        "consumption",
        "amount",
        "total_paid_display",
        "balance_display",
        "tariff_snapshot",
        "issuing_user",
        "payment_status",
        "issue_date",
        "due_date",
        "created_at",
        "updated_at",
        "post_payment_link",
        "statement_link",
    )
    ordering = ("-billing_period", "account__account_number")
    date_hierarchy = "created_at"

    def get_queryset(self, request):
        return super().get_queryset(request).with_balance()

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="Consumption")
    def consumption_display(self, obj):
        return f"{obj.consumption} m³"

    @admin.display(description="Amount Due")
    def amount_display(self, obj):
        return f"₱{obj.amount}"

    @admin.display(description="Paid")
    def total_paid_display(self, obj):
        return f"₱{obj.total_paid}"

    @admin.display(description="Remaining Balance")
    def balance_display(self, obj):
        return f"₱{obj.remaining_balance}"

    @admin.display(description="Payment")
    def post_payment_link(self, obj):
        if not obj.pk:
            return "-"
        if obj.payment_status == Bill.PaymentStatus.PAID:
            return format_html('<span style="color: #15803d; font-weight: 600;">{}</span>', "Paid")
        url = reverse("admin:billing_payment_post")
        return format_html(
            '<a href="{}?bill_id={}" class="button" '
            'style="background: #0284c7; color: white;">Post Payment</a>',
            url,
            obj.pk,
        )

    @admin.display(description="Statement")
    def statement_link(self, obj):
        if not obj.pk:
            return "-"
        url = reverse("bill-statement", kwargs={"pk": obj.pk})
        return format_html('<a href="{}" target="_blank" class="button">Print Statement</a>', url)

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "generate/",
                self.admin_site.admin_view(self.generate_bills_view),
                name="billing_bill_generate",
            ),
            path(
                "export/",
                self.admin_site.admin_view(self.export_bills_csv_view),
                name="billing_bill_export_csv",
            ),
        ]
        return custom_urls + urls

    def export_bills_csv_view(self, request):
        """Export utility bills filtered by billing period and classification as CSV."""
        if not is_office_staff(request.user):
            raise PermissionDenied("Only office staff members can export bills.")

        billing_period = request.GET.get("billing_period")
        classification = request.GET.get("classification") or request.GET.get(
            "account__classification"
        )
        try:
            return ExportService.export_bills_to_csv(
                billing_period=billing_period,
                classification=classification,
            )
        except ValidationError as exc:
            detail = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
            return HttpResponseBadRequest(detail)

    @admin.action(description="Export selected bills to CSV")
    def export_selected_bills_csv(self, request, queryset):
        """Admin action to export selected bills to CSV."""
        if not is_office_staff(request.user):
            self.message_user(request, "Permission denied.", messages.ERROR)
            return
        return ExportService.export_bills_to_csv(queryset=queryset)

    def generate_bills_view(self, request):
        """Explicit admin action view to generate bills for a chosen monthly billing period."""
        if not is_billing_clerk_or_admin(request.user):
            raise PermissionDenied("Only billing clerks or administrators can generate bills.")

        if request.method == "POST":
            form = GenerateBillsForm(request.POST)
            if form.is_valid():
                period = form.cleaned_data["billing_period"]
                try:
                    res = BillingService.generate_bills_for_period(
                        billing_period=period,
                        user=request.user,
                    )
                    self.message_user(
                        request,
                        f"Generated {res.created_count} bill(s) for period {period}. "
                        f"({res.skipped_count} account(s) skipped as already billed).",
                        messages.SUCCESS,
                    )
                    return HttpResponseRedirect(
                        f"{reverse('admin:billing_bill_changelist')}?billing_period={period}"
                    )
                except ValidationError as exc:
                    self.message_user(request, f"Billing generation failed: {exc}", messages.ERROR)
                except Exception as exc:
                    logger.exception(
                        "Unexpected error during bill generation for period %s", period
                    )
                    self.message_user(
                        request,
                        f"Unexpected error during bill generation: {exc}",
                        messages.ERROR,
                    )
        else:
            form = GenerateBillsForm()

        context = {
            **self.admin_site.each_context(request),
            "title": "Generate Monthly Utility Bills",
            "form": form,
            "opts": self.model._meta,
        }
        return TemplateResponse(
            request,
            "admin/billing/bill/generate_bills.html",
            context,
        )
