from django import forms
from django.contrib import admin
from django.db.models import Count

from ..models import Tariff, TariffBracket
from ..permissions import AdminOnlyMixin


class TariffBracketInlineFormSet(forms.BaseInlineFormSet):
    """Validate bracket progression before saving so errors render cleanly in Admin."""

    def clean(self):
        super().clean()
        if any(self.errors):
            return

        active_brackets = [
            form.instance
            for form in self.forms
            if form.cleaned_data and not form.cleaned_data.get("DELETE", False)
        ]
        self.instance.validate_brackets(brackets=active_brackets)


class TariffBracketInline(admin.TabularInline):
    """Inline editor for tiered consumption brackets on a tariff."""

    model = TariffBracket
    formset = TariffBracketInlineFormSet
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

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_bracket_count=Count("brackets"))

    @admin.display(description="Brackets")
    def bracket_count(self, obj):
        if hasattr(obj, "_bracket_count"):
            return obj._bracket_count
        return obj.brackets.count()


@admin.register(TariffBracket)
class TariffBracketAdmin(AdminOnlyMixin, admin.ModelAdmin):
    """Admin interface for direct inspection of tariff brackets."""

    list_display = ("tariff", "tier_order", "lower_bound", "upper_bound", "rate")
    list_filter = ("tariff__classification", "tariff")
    search_fields = ("tariff__name",)
    list_select_related = ("tariff", "tariff__classification")
