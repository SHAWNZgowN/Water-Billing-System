from django.contrib import admin

from .models import AccountClassification, AuditLog, Customer, Meter, WaterAccount
from .permissions import AdminOnlyMixin


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    """Read-only admin for audit trail."""

    list_display = ('timestamp', 'actor', 'action', 'target_type', 'target_id')
    list_filter = ('action', 'target_type', 'timestamp')
    search_fields = ('actor__username', 'action', 'target_type', 'reason')
    readonly_fields = (
        'actor', 'action', 'target_type', 'target_id',
        'timestamp', 'reason', 'old_snapshot', 'new_snapshot',
    )
    date_hierarchy = 'timestamp'
    ordering = ('-timestamp',)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AccountClassification)
class AccountClassificationAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = ('name', 'is_active', 'description')
    list_filter = ('is_active',)
    search_fields = ('name', 'description')


@admin.register(Customer)
class CustomerAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = ('full_name', 'phone', 'email', 'address')
    search_fields = (
        'first_name',
        'last_name',
        'organization_name',
        'email',
        'phone',
        'address',
    )
    ordering = ('last_name', 'first_name')


@admin.register(WaterAccount)
class WaterAccountAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = ('account_number', 'customer', 'classification', 'barangay', 'status')
    list_filter = ('status', 'classification', 'barangay')
    list_select_related = ('customer', 'classification')
    search_fields = (
        'account_number',
        'customer__first_name',
        'customer__last_name',
        'customer__organization_name',
        'address',
        'meters__serial_number',
    )
    ordering = ('account_number',)
    date_hierarchy = 'created_at'


@admin.register(Meter)
class MeterAdmin(AdminOnlyMixin, admin.ModelAdmin):
    list_display = ('serial_number', 'account', 'size', 'installation_date', 'is_active')
    list_filter = ('is_active', 'size')
    list_select_related = ('account', 'account__customer')
    search_fields = (
        'serial_number',
        'account__account_number',
        'account__customer__first_name',
        'account__customer__last_name',
        'account__customer__organization_name',
    )
    ordering = ('serial_number',)
    readonly_fields = ('created_at',)
