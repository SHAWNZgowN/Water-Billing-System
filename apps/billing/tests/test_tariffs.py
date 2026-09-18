from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from apps.billing.models import Tariff, TariffBracket
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    TariffBracketFactory,
    TariffFactory,
)


@pytest.mark.django_db
class TestTariffVersioningAndOverlaps:
    def test_create_versioned_tariff_with_effective_dates(self):
        classification = AccountClassificationFactory(name="Residential")
        tariff = Tariff.objects.create(
            classification=classification,
            name="Residential 2026-Q1",
            effective_date=date(2026, 1, 1),
            end_date=date(2026, 6, 30),
            base_charge=Decimal("50.00"),
        )
        assert tariff.pk is not None
        assert tariff.valid_from == date(2026, 1, 1)
        assert tariff.valid_to == date(2026, 6, 30)
        assert tariff.base_charge == Decimal("50.00")

    def test_end_date_before_effective_date_rejected(self):
        classification = AccountClassificationFactory()
        tariff = Tariff(
            classification=classification,
            name="Invalid Dates",
            effective_date=date(2026, 6, 1),
            end_date=date(2026, 5, 31),
        )
        with pytest.raises(ValidationError) as exc:
            tariff.save()
        assert "end_date" in exc.value.message_dict

    def test_overlapping_open_ended_tariffs_rejected(self):
        classification = AccountClassificationFactory()
        TariffFactory(
            classification=classification,
            effective_date=date(2026, 1, 1),
            end_date=None,
        )

        overlapping = Tariff(
            classification=classification,
            name="Overlapping Tariff",
            effective_date=date(2026, 3, 1),
            end_date=None,
        )
        with pytest.raises(ValidationError) as exc:
            overlapping.save()
        assert "overlapping dates" in str(exc.value)

    def test_overlapping_bounded_tariffs_rejected(self):
        classification = AccountClassificationFactory()
        TariffFactory(
            classification=classification,
            effective_date=date(2026, 1, 1),
            end_date=date(2026, 6, 30),
        )

        overlapping = Tariff(
            classification=classification,
            name="Overlapping Tariff",
            effective_date=date(2026, 5, 1),
            end_date=date(2026, 12, 31),
        )
        with pytest.raises(ValidationError) as exc:
            overlapping.save()
        assert "overlapping dates" in str(exc.value)

    def test_adjacent_non_overlapping_tariffs_allowed(self):
        classification = AccountClassificationFactory()
        t1 = TariffFactory(
            classification=classification,
            effective_date=date(2026, 1, 1),
            end_date=date(2026, 6, 30),
        )
        t2 = TariffFactory(
            classification=classification,
            effective_date=date(2026, 7, 1),
            end_date=date(2026, 12, 31),
        )
        assert t1.pk is not None
        assert t2.pk is not None

    def test_same_dates_different_classifications_allowed(self):
        c1 = AccountClassificationFactory(name="Residential")
        c2 = AccountClassificationFactory(name="Commercial")

        t1 = TariffFactory(
            classification=c1,
            effective_date=date(2026, 1, 1),
            end_date=None,
        )
        t2 = TariffFactory(
            classification=c2,
            effective_date=date(2026, 1, 1),
            end_date=None,
        )
        assert t1.pk is not None
        assert t2.pk is not None


@pytest.mark.django_db
class TestTariffBracketsValidation:
    def test_bracket_must_start_at_zero(self):
        tariff = TariffFactory()
        TariffBracketFactory(
            tariff=tariff,
            tier_order=1,
            lower_bound=Decimal("5.000"),
            upper_bound=Decimal("10.000"),
            rate=Decimal("15.00"),
        )
        with pytest.raises(ValidationError) as exc:
            tariff.validate_brackets()
        assert "First bracket must start at 0.000 m³" in str(exc.value)

    def test_bracket_progression_gap_rejected(self):
        tariff = TariffFactory()
        TariffBracketFactory(
            tariff=tariff,
            tier_order=1,
            lower_bound=Decimal("0.000"),
            upper_bound=Decimal("10.000"),
            rate=Decimal("15.00"),
        )
        TariffBracketFactory(
            tariff=tariff,
            tier_order=2,
            lower_bound=Decimal("12.000"),  # Gap between 10 and 12
            upper_bound=None,
            rate=Decimal("20.00"),
        )
        with pytest.raises(ValidationError) as exc:
            tariff.validate_brackets()
        assert "Bracket progression gap" in str(exc.value)

    def test_unbounded_bracket_must_be_final(self):
        tariff = TariffFactory()
        TariffBracketFactory(
            tariff=tariff,
            tier_order=1,
            lower_bound=Decimal("0.000"),
            upper_bound=None,  # Unbounded in tier 1
            rate=Decimal("15.00"),
        )
        TariffBracketFactory(
            tariff=tariff,
            tier_order=2,
            lower_bound=Decimal("10.000"),
            upper_bound=Decimal("20.000"),
            rate=Decimal("20.00"),
        )
        with pytest.raises(ValidationError) as exc:
            tariff.validate_brackets()
        assert "Only the final bracket can have an unbounded upper limit" in str(exc.value)

    def test_upper_bound_less_than_lower_bound_rejected(self):
        tariff = TariffFactory()
        bracket = TariffBracket(
            tariff=tariff,
            tier_order=1,
            lower_bound=Decimal("10.000"),
            upper_bound=Decimal("5.000"),
            rate=Decimal("15.00"),
        )
        with pytest.raises(ValidationError) as exc:
            bracket.save()
        assert "upper_bound" in exc.value.message_dict

    def test_negative_rate_rejected(self):
        tariff = TariffFactory()
        bracket = TariffBracket(
            tariff=tariff,
            tier_order=1,
            lower_bound=Decimal("0.000"),
            upper_bound=Decimal("10.000"),
            rate=Decimal("-5.00"),
        )
        with pytest.raises(ValidationError):
            bracket.save()


@pytest.mark.django_db
class TestTariffChargeCalculations:
    @pytest.fixture
    def tiered_tariff(self):
        tariff = TariffFactory(base_charge=Decimal("25.00"))
        # Tier 1: 0 - 10 @ 15.00
        TariffBracketFactory(
            tariff=tariff,
            tier_order=1,
            lower_bound=Decimal("0.000"),
            upper_bound=Decimal("10.000"),
            rate=Decimal("15.00"),
        )
        # Tier 2: 10 - 20 @ 20.00
        TariffBracketFactory(
            tariff=tariff,
            tier_order=2,
            lower_bound=Decimal("10.000"),
            upper_bound=Decimal("20.000"),
            rate=Decimal("20.00"),
        )
        # Tier 3: > 20 @ 25.00
        TariffBracketFactory(
            tariff=tariff,
            tier_order=3,
            lower_bound=Decimal("20.000"),
            upper_bound=None,
            rate=Decimal("25.00"),
        )
        return tariff

    def test_zero_usage_calculation(self, tiered_tariff):
        """At zero usage, only the base charge is assessed and all tier usages are zero."""
        result = tiered_tariff.calculate_charges(Decimal("0.000"))
        assert result["base_charge"] == Decimal("25.00")
        assert result["bracket_amount"] == Decimal("0.00")
        assert result["total_amount"] == Decimal("25.00")
        for tier in result["breakdown"]:
            assert tier["consumption"] == "0.000"
            assert tier["amount"] == "0.00"

    def test_within_tier_one_calculation(self, tiered_tariff):
        result = tiered_tariff.calculate_charges(Decimal("7.000"))
        # 25.00 base + (7 * 15.00 = 105.00) = 130.00
        assert result["bracket_amount"] == Decimal("105.00")
        assert result["total_amount"] == Decimal("130.00")
        assert result["breakdown"][0]["consumption"] == "7.000"
        assert result["breakdown"][0]["amount"] == "105.00"
        assert result["breakdown"][1]["consumption"] == "0.000"

    def test_exact_tier_one_boundary(self, tiered_tariff):
        result = tiered_tariff.calculate_charges(Decimal("10.000"))
        # 25.00 base + (10 * 15.00 = 150.00) = 175.00
        assert result["bracket_amount"] == Decimal("150.00")
        assert result["total_amount"] == Decimal("175.00")
        assert result["breakdown"][0]["consumption"] == "10.000"
        assert result["breakdown"][1]["consumption"] == "0.000"

    def test_exact_tier_two_boundary(self, tiered_tariff):
        result = tiered_tariff.calculate_charges(Decimal("20.000"))
        # 25.00 base + 150.00 (T1) + (10 * 20.00 = 200.00 T2) = 375.00
        assert result["bracket_amount"] == Decimal("350.00")
        assert result["total_amount"] == Decimal("375.00")
        assert result["breakdown"][0]["consumption"] == "10.000"
        assert result["breakdown"][1]["consumption"] == "10.000"
        assert result["breakdown"][2]["consumption"] == "0.000"

    def test_above_final_tier_calculation(self, tiered_tariff):
        result = tiered_tariff.calculate_charges(Decimal("25.500"))
        # T1: 10 * 15 = 150.00
        # T2: 10 * 20 = 200.00
        # T3: 5.5 * 25 = 137.50
        # Base: 25.00
        # Total = 25.00 + 150.00 + 200.00 + 137.50 = 512.50
        assert result["bracket_amount"] == Decimal("487.50")
        assert result["total_amount"] == Decimal("512.50")
        assert result["breakdown"][2]["consumption"] == "5.500"
        assert result["breakdown"][2]["amount"] == "137.50"

    def test_rounding_boundary_deterministic(self):
        """Verify ROUND_HALF_UP behavior on fractional cent values."""
        tariff = TariffFactory(base_charge=Decimal("0.00"))
        TariffBracketFactory(
            tariff=tariff,
            tier_order=1,
            lower_bound=Decimal("0.000"),
            upper_bound=None,
            rate=Decimal("15.55"),
        )
        # 3.333 * 15.55 = 51.82815 -> rounds to 51.83
        result = tariff.calculate_charges(Decimal("3.333"))
        assert result["total_amount"] == Decimal("51.83")

        # 1.001 * 10.05 = 10.06005 -> rounds to 10.06
        tariff2 = TariffFactory(base_charge=Decimal("0.00"))
        TariffBracketFactory(
            tariff=tariff2,
            tier_order=1,
            lower_bound=Decimal("0.000"),
            upper_bound=None,
            rate=Decimal("10.05"),
        )
        result2 = tariff2.calculate_charges(Decimal("1.001"))
        assert result2["total_amount"] == Decimal("10.06")
