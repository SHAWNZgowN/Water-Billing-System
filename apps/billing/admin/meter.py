from django.contrib import admin

from ..models import Meter
from ..permissions import AdminOnlyMixin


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
