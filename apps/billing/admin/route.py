from django.contrib import admin
from django.db.models import Count

from ..models import Route, RouteAssignment, RouteStop
from ..permissions import SupervisorOrAdminMixin


class RouteStopInline(admin.TabularInline):
    model = RouteStop
    extra = 0
    fields = ("sequence", "account", "meter", "is_active")
    ordering = ("sequence",)
    autocomplete_fields = ("account", "meter")


@admin.register(Route)
class RouteAdmin(SupervisorOrAdminMixin, admin.ModelAdmin):
    list_display = ("code", "name", "is_active", "stop_count", "created_at", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("code", "name", "description")
    readonly_fields = ("created_at", "updated_at")
    inlines = [RouteStopInline]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_stop_count=Count("stops"))

    @admin.display(description="Stops")
    def stop_count(self, obj):
        if hasattr(obj, "_stop_count"):
            return obj._stop_count
        return obj.stops.count()


@admin.register(RouteStop)
class RouteStopAdmin(SupervisorOrAdminMixin, admin.ModelAdmin):
    list_display = ("route", "sequence", "account", "meter", "is_active")
    list_filter = ("is_active", "route")
    search_fields = (
        "route__name",
        "account__account_number",
        "meter__serial_number",
    )
    list_select_related = (
        "route",
        "account",
        "account__customer",
        "meter",
        "meter__account",
        "meter__account__customer",
    )
    ordering = ("route", "sequence")
    autocomplete_fields = ("route", "account", "meter")


@admin.register(RouteAssignment)
class RouteAssignmentAdmin(SupervisorOrAdminMixin, admin.ModelAdmin):
    list_display = ("route", "reader", "billing_period", "status", "updated_at")
    list_filter = ("status", "billing_period", "route")
    search_fields = (
        "route__name",
        "reader__username",
        "billing_period",
    )
    list_select_related = ("route", "reader")
    ordering = ("-billing_period", "route__name")
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("route", "reader")
