from django.contrib import admin

from ..models import Tariff, TariffBracket
from ..permissions import AdminOnlyMixin


class TariffBracketInline(admin.TabularInline):
    """Inline editor for tiered consumption brackets on a tariff."""

    model = TariffBracket
    extra = 1
    fields = ("tier_order", "lower_bound", "upper_bound", "rate")
    ordering = ("tier_order", "lower_bound")


@admin.register(Tariff)
class TariffAdmin(AdminOnlyMixin, admin.ModelAdmin):
    """Admin interface for configuring versioned tariffs."""

    list_display = (
        "name",
        "classification",
        "effective_date",
        "end_date",
        "base_charge",
        "bracket_count",
        "created_at",
    )
    list_filter = ("classification", "effective_date")
    search_fields = ("name", "classification__name", "description")
    list_select_related = ("classification",)
    inlines = [TariffBracketInline]

    @admin.display(description="Brackets")
    def bracket_count(self, obj):
        return obj.brackets.count()

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        # Validate progression across saved brackets
        form.instance.validate_brackets()


@admin.register(TariffBracket)
class TariffBracketAdmin(AdminOnlyMixin, admin.ModelAdmin):
    """Admin interface for direct inspection of tariff brackets."""

    list_display = ("tariff", "tier_order", "lower_bound", "upper_bound", "rate")
    list_filter = ("tariff__classification", "tariff")
    search_fields = ("tariff__name",)
    list_select_related = ("tariff", "tariff__classification")
