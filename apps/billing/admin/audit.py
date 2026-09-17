from django.contrib import admin

from ..models import AuditLog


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
