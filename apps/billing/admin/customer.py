from django.contrib import admin

from ..models import Customer
from ..permissions import AdminOnlyMixin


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
