from django.contrib import admin

from ..models import AccountClassification
from ..permissions import AdminOnlyMixin


@admin.register(AccountClassification)
class AccountClassificationAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = ("name", "is_active", "description")
    list_filter = ("is_active",)
    search_fields = ("name", "description")
