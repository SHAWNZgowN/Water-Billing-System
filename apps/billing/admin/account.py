from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html

from ..models import WaterAccount
from ..permissions import AdminOnlyMixin


@admin.register(WaterAccount)
class WaterAccountAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = (
        "account_number",
        "customer",
        "classification",
        "barangay",
        "balance_display",
        "unpaid_bills_link",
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
    readonly_fields = ("balance_display", "unpaid_bills_link", "created_at", "updated_at")
    ordering = ("account_number",)
    date_hierarchy = "created_at"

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
