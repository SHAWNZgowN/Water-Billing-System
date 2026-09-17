from django.contrib import admin

from ..models import WaterAccount
from ..permissions import AdminOnlyMixin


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
