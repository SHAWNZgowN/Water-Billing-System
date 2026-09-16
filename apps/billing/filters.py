from django.contrib import admin
from django.utils.translation import gettext_lazy as _


class ActiveStatusFilter(admin.SimpleListFilter):
    """Custom admin list filter for active/inactive records."""

    title = _('active status')
    parameter_name = 'is_active'

    def lookups(self, request, model_admin):
        return (
            ('1', _('Active')),
            ('0', _('Inactive')),
        )

    def queryset(self, request, queryset):
        if self.value() == '1':
            return queryset.filter(is_active=True)
        if self.value() == '0':
            return queryset.filter(is_active=False)
        return queryset
