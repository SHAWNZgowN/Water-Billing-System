import logging
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from .classification import AccountClassification

logger = logging.getLogger(__name__)


class TariffQuerySet(models.QuerySet):
    def for_classification(self, classification):
        return self.filter(classification=classification)

    def active_at(self, check_date: date):
        return self.filter(effective_date__lte=check_date).filter(
            models.Q(end_date__isnull=True) | models.Q(end_date__gte=check_date)
        )


class TariffManager(models.Manager.from_queryset(TariffQuerySet)):
    def get_queryset(self):
        return super().get_queryset().select_related("classification")


class Tariff(models.Model):
    """Versioned tariff definition for an AccountClassification with effective dates."""

    classification = models.ForeignKey(
        AccountClassification,
        on_delete=models.PROTECT,
        related_name="tariffs",
        help_text="Account classification this tariff applies to.",
    )
    name = models.CharField(
        max_length=150,
        help_text="Descriptive tariff name or version label (e.g. 'Residential 2026-Q1').",
    )
    effective_date = models.DateField(
        help_text="Start date when this tariff version becomes effective.",
    )
    end_date = models.DateField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Optional end date when this tariff ceases to be effective. Null if open-ended.",
    )
    base_charge = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Fixed minimum base fee applied regardless of consumption.",
    )
    description = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TariffManager()

    class Meta:
        db_table = "tariff"
        ordering = ["classification", "-effective_date"]
        verbose_name = "Tariff"
        verbose_name_plural = "Tariffs"
        indexes = [
            models.Index(fields=["classification", "effective_date"]),
            models.Index(fields=["effective_date"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(base_charge__gte=0),
                name="tariff_base_charge_non_negative",
            ),
        ]

    @property
    def valid_from(self):
        return self.effective_date

    @valid_from.setter
    def valid_from(self, value):
        self.effective_date = value

    @property
    def valid_to(self):
        return self.end_date

    @valid_to.setter
    def valid_to(self, value):
        self.end_date = value

    def __str__(self):
        end_display = str(self.end_date) if self.end_date else "present"
        return f"{self.classification.name} - {self.name} ({self.effective_date} to {end_display})"

    def clean(self):
        super().clean()

        if self.effective_date and self.end_date and self.end_date < self.effective_date:
            raise ValidationError({"end_date": "End date cannot be earlier than effective date."})

        if self.classification_id and self.effective_date:
            target_end = self.end_date or date.max
            overlapping = Tariff.objects.filter(
                classification_id=self.classification_id,
                effective_date__lte=target_end,
            ).filter(models.Q(end_date__isnull=True) | models.Q(end_date__gte=self.effective_date))
            if self.pk:
                overlapping = overlapping.exclude(pk=self.pk)

            if overlapping.exists():
                raise ValidationError(
                    "Tariff versions for the same classification cannot have overlapping dates."
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def _get_ordered_brackets(self):
        if (
            hasattr(self, "_prefetched_objects_cache")
            and "brackets" in self._prefetched_objects_cache
        ):
            return sorted(
                self._prefetched_objects_cache["brackets"],
                key=lambda b: (b.lower_bound, b.tier_order),
            )
        return list(self.brackets.order_by("lower_bound", "tier_order"))

    def validate_brackets(self, brackets=None):
        """Verify that brackets form a continuous, non-overlapping progression starting at 0."""
        if brackets is None:
            brackets = self._get_ordered_brackets()
        else:
            brackets = sorted(brackets, key=lambda b: (b.lower_bound, b.tier_order))

        if not brackets:
            raise ValidationError(
                f"Tariff '{self.name}' must have at least one consumption bracket."
            )

        if brackets[0].lower_bound != Decimal("0.000"):
            raise ValidationError(
                f"First bracket must start at 0.000 m³, but starts at {brackets[0].lower_bound}."
            )

        for i, bracket in enumerate(brackets):
            if bracket.upper_bound is None:
                if i != len(brackets) - 1:
                    raise ValidationError(
                        "Only the final bracket can have an unbounded upper limit (null)."
                    )
            else:
                if i < len(brackets) - 1:
                    next_bracket = brackets[i + 1]
                    if next_bracket.lower_bound != bracket.upper_bound:
                        raise ValidationError(
                            f"Bracket progression gap: tier ending at {bracket.upper_bound} "
                            f"does not match next tier starting at {next_bracket.lower_bound}."
                        )

        if brackets[-1].upper_bound is not None:
            raise ValidationError(
                "Final consumption bracket must have an unbounded upper limit (null)."
            )

    def calculate_charges(self, consumption: Decimal, brackets=None) -> dict:
        """Deterministically calculate billing charges for consumption under this tariff."""
        consumption_dec = Decimal(str(consumption)).quantize(Decimal("0.001"))
        if consumption_dec < Decimal("0.000"):
            raise ValidationError("Consumption cannot be negative.")

        if brackets is None:
            brackets = self._get_ordered_brackets()
        else:
            brackets = sorted(brackets, key=lambda b: (b.lower_bound, b.tier_order))
        self.validate_brackets(brackets=brackets)

        total_bracket_amount = Decimal("0.00")
        breakdown = []

        for idx, bracket in enumerate(brackets, start=1):
            lower = bracket.lower_bound
            upper = bracket.upper_bound

            if consumption_dec <= lower:
                usage_in_bracket = Decimal("0.000")
            elif upper is not None:
                usage_in_bracket = min(consumption_dec, upper) - lower
            else:
                usage_in_bracket = consumption_dec - lower

            usage_in_bracket = usage_in_bracket.quantize(Decimal("0.001"))
            tier_amount = (usage_in_bracket * bracket.rate).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            total_bracket_amount += tier_amount

            breakdown.append(
                {
                    "tier": idx,
                    "lower_bound": str(bracket.lower_bound),
                    "upper_bound": str(bracket.upper_bound)
                    if bracket.upper_bound is not None
                    else None,
                    "rate": str(bracket.rate),
                    "consumption": str(usage_in_bracket),
                    "amount": str(tier_amount),
                }
            )

        base_charge_amount = self.base_charge.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total_amount = (base_charge_amount + total_bracket_amount).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        snapshot = {
            "tariff_id": self.pk,
            "tariff_name": self.name,
            "classification": self.classification.name,
            "effective_date": self.effective_date.isoformat(),
            "end_date": self.end_date.isoformat() if self.end_date else None,
            "base_charge": str(base_charge_amount),
            "brackets": breakdown,
            "total_amount": str(total_amount),
        }

        return {
            "base_charge": base_charge_amount,
            "bracket_amount": total_bracket_amount,
            "total_amount": total_amount,
            "breakdown": breakdown,
            "snapshot": snapshot,
        }


class TariffBracket(models.Model):
    """Tiered consumption bracket within a versioned Tariff."""

    tariff = models.ForeignKey(
        Tariff,
        on_delete=models.CASCADE,
        related_name="brackets",
    )
    tier_order = models.PositiveIntegerField(
        default=1,
        help_text="Sequential tier number (e.g. 1, 2, 3).",
    )
    lower_bound = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        default=Decimal("0.000"),
        validators=[MinValueValidator(Decimal("0.000"))],
        help_text="Lower consumption boundary in cubic meters (inclusive).",
    )
    upper_bound = models.DecimalField(
        max_digits=10,
        decimal_places=3,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.000"))],
        help_text=(
            "Upper consumption boundary in m³ (inclusive). Null indicates unbounded upper tier."
        ),
    )
    rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Rate per cubic meter in this bracket.",
    )

    class Meta:
        db_table = "tariff_bracket"
        ordering = ["tier_order", "lower_bound"]
        verbose_name = "Tariff Bracket"
        verbose_name_plural = "Tariff Brackets"
        indexes = [
            models.Index(fields=["tariff", "tier_order"]),
            models.Index(fields=["tariff", "lower_bound"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(lower_bound__gte=0),
                name="tariff_bracket_lower_bound_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(rate__gte=0),
                name="tariff_bracket_rate_non_negative",
            ),
        ]

    def __str__(self):
        upper_display = f"{self.upper_bound} m³" if self.upper_bound is not None else "∞"
        return f"Tier {self.tier_order}: {self.lower_bound} - {upper_display} @ ₱{self.rate}/m³"

    def clean(self):
        super().clean()
        if self.lower_bound is not None and self.lower_bound < Decimal("0.000"):
            raise ValidationError({"lower_bound": "Lower bound cannot be negative."})
        if self.upper_bound is not None and self.lower_bound is not None:
            if self.upper_bound <= self.lower_bound:
                raise ValidationError(
                    {"upper_bound": "Upper bound must be strictly greater than lower bound."}
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
