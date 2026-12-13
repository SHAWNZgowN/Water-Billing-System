from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html

from ..models import WaterAccount
from ..permissions import AdminOnlyMixin, is_office_staff
from ..reports import ExportService
from ..services import WaterAccountService


@admin.register(WaterAccount)
class WaterAccountAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = (
        "account_number",
        "customer",
        "classification",
        "barangay",
        "balance_display",
        "unpaid_bills_link",
        "history_link",
        "status",
    )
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
    readonly_fields = (
        "balance_display",
        "unpaid_bills_link",
        "history_link",
        "created_at",
        "updated_at",
    )
    ordering = ("account_number",)
    date_hierarchy = "created_at"
    actions = ["export_accounts_with_outstanding_bills"]

    def get_queryset(self, request):
        return super().get_queryset(request).with_balances()

    @admin.display(description="Outstanding Balance")
    def balance_display(self, obj):
        return f"₱{obj.balance}"

    @admin.display(description="Unpaid Bills")
    def unpaid_bills_link(self, obj):
        if not obj.pk:
            return "-"
        unpaid_count = obj.get_unpaid_bills().count()
        if unpaid_count == 0:
            return format_html(
                '<span style="color: #15803d; font-weight: 600;">{}</span>', "0 unpaid"
            )
        url = reverse("admin:billing_payment_post")
        return format_html(
            '<a href="{}?account_id={}" class="button" '
            'style="background: #0284c7; color: white;">{} Unpaid (Pay)</a>',
            url,
            obj.pk,
            unpaid_count,
        )

    @admin.display(description="Account History")
    def history_link(self, obj):
        if not obj.pk:
            return "-"
        url = reverse("admin:billing_wateraccount_history", args=[obj.pk])
        return format_html(
            '<a href="{}" class="button" style="background: #0f766e; color: white;">History</a>',
            url,
        )

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "inquiry/",
                self.admin_site.admin_view(self.account_inquiry_view),
                name="billing_wateraccount_inquiry",
            ),
            path(
                "export-outstanding/",
                self.admin_site.admin_view(self.export_outstanding_csv_view),
                name="billing_wateraccount_export_outstanding",
            ),
            path(
                "<path:object_id>/history/",
                self.admin_site.admin_view(self.account_history_view),
                name="billing_wateraccount_history",
            ),
        ]
        return custom_urls + urls

    def account_history_view(self, request, object_id):
        """Unified staff customer inquiry and account history view."""
        if not is_office_staff(request.user):
            raise PermissionDenied("Only office staff members can view account history.")

        account = get_object_or_404(WaterAccount, pk=object_id)
        history_data = WaterAccountService.get_account_history_data(account)

        context = {
            **self.admin_site.each_context(request),
            "title": f"Account History: {account.account_number}",
            "opts": self.model._meta,
            **history_data,
        }
        return TemplateResponse(
            request,
            "admin/billing/wateraccount/account_history.html",
            context,
        )

    def account_inquiry_view(self, request):
        """Staff search and inquiry landing page."""
        if not is_office_staff(request.user):
            raise PermissionDenied("Only office staff members can access the inquiry workflow.")

        query = request.GET.get("q", "").strip()
        accounts = []
        if query:
            accounts = list(WaterAccountService.search_accounts(query))
            if len(accounts) == 1 and not request.GET.get("list"):
                return redirect("admin:billing_wateraccount_history", accounts[0].pk)

        context = {
            **self.admin_site.each_context(request),
            "title": "Customer Inquiry Workflow",
            "opts": self.model._meta,
            "query": query,
            "accounts": accounts,
        }
        return TemplateResponse(
            request,
            "admin/billing/wateraccount/inquiry.html",
            context,
        )

    def export_outstanding_csv_view(self, request):
        """Export all water accounts with outstanding bills/balances as CSV."""
        if not is_office_staff(request.user):
            raise PermissionDenied("Only office staff members can export reports.")

        classification = request.GET.get("classification")
        barangay = request.GET.get("barangay")
        return ExportService.export_outstanding_accounts_to_csv(
            classification=classification,
            barangay=barangay,
        )

    @admin.action(description="Export selected accounts with outstanding bills to CSV")
    def export_accounts_with_outstanding_bills(self, request, queryset):
        """Admin action to export selected accounts that have outstanding bills."""
        if not is_office_staff(request.user):
            self.message_user(request, "Permission denied.", messages.ERROR)
            return

        outstanding_qs = queryset.with_outstanding_bills()
        if not outstanding_qs.exists():
            outstanding_qs = queryset.with_outstanding_balance()

        return ExportService.export_outstanding_accounts_to_csv(queryset=outstanding_qs)
