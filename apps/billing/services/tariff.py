from datetime import date

from django.core.exceptions import ValidationError

from ..billing_period import parse_billing_period as _parse_billing_period
from ..models import AccountClassification, Tariff


class TariffService:
    """Service layer for tariff resolution and calculation logic."""

    @staticmethod
    def parse_billing_period(billing_period: str) -> tuple[int, int, date, date]:
        """Validate YYYY-MM format and return year, month, period_start, period_end dates."""
        return _parse_billing_period(billing_period)

    @classmethod
    def get_tariff_for_period(
        cls, classification: AccountClassification, billing_period: str
    ) -> Tariff:
        """Find the active non-overlapping tariff covering the specified billing period.

        Fails clearly when no tariff covers the selected period.
        """
        from django.db.models import Q

        _, _, period_start, period_end = cls.parse_billing_period(billing_period)

        candidate_tariffs = (
            Tariff.objects.filter(classification=classification)
            .filter(effective_date__lte=period_end)
            .filter(Q(end_date__isnull=True) | Q(end_date__gte=period_start))
            .prefetch_related("brackets")
        )

        if not candidate_tariffs.exists():
            raise ValidationError(
                f"No active tariff covers billing period '{billing_period}' "
                f"for classification '{classification.name}'."
            )

        if candidate_tariffs.count() > 1:
            raise ValidationError(
                f"Multiple tariffs configured for billing period '{billing_period}' "
                f"and classification '{classification.name}'."
            )

        tariff = candidate_tariffs.first()
        tariff.validate_brackets()
        return tariff
