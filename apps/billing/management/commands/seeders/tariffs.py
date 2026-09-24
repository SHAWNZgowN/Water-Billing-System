from datetime import date
from decimal import Decimal

from apps.billing.models import (
    AccountClassification,
    Tariff,
    TariffBracket,
)


def provision_tariffs(stdout=None) -> tuple[dict[str, AccountClassification], dict[str, Tariff]]:
    """Create standard classifications and versioned sample tariffs marked as sample data."""
    class_names = ["Residential", "Commercial", "Institutional"]
    classifications = {}
    for cname in class_names:
        cls_obj, _ = AccountClassification.objects.get_or_create(
            name=cname,
            defaults={"is_active": True, "description": f"{cname} water service connection."},
        )
        classifications[cname] = cls_obj

    sample_desc = (
        "SAMPLE TARIFF - For demonstration purposes only. Cortes WaterWorks MVP sample rates."
    )
    tariffs = {}
    tariff_configs = [
        (
            "Residential",
            "[SAMPLE DATA] Residential 2026",
            sample_desc,
            Decimal("50.00"),
            [
                (1, Decimal("0.000"), Decimal("10.000"), Decimal("15.00")),
                (2, Decimal("10.000"), Decimal("20.000"), Decimal("20.00")),
                (3, Decimal("20.000"), Decimal("30.000"), Decimal("25.00")),
                (4, Decimal("30.000"), None, Decimal("35.00")),
            ],
        ),
        (
            "Commercial",
            "[SAMPLE DATA] Commercial 2026",
            sample_desc,
            Decimal("100.00"),
            [
                (1, Decimal("0.000"), Decimal("15.000"), Decimal("25.00")),
                (2, Decimal("15.000"), Decimal("30.000"), Decimal("35.00")),
                (3, Decimal("30.000"), None, Decimal("50.00")),
            ],
        ),
        (
            "Institutional",
            "[SAMPLE DATA] Institutional 2026",
            sample_desc,
            Decimal("75.00"),
            [
                (1, Decimal("0.000"), Decimal("20.000"), Decimal("20.00")),
                (2, Decimal("20.000"), None, Decimal("30.00")),
            ],
        ),
    ]

    for cls_name, tname, desc, base_fee, brackets in tariff_configs:
        cls_inst = classifications[cls_name]
        tariff = Tariff.objects.filter(name=tname).first()
        if not tariff:
            tariff = Tariff.objects.create(
                classification=cls_inst,
                name=tname,
                description=desc,
                base_charge=base_fee,
                effective_date=date(2026, 1, 1),
                end_date=None,
            )
            for tier, low, high, rate in brackets:
                TariffBracket.objects.create(
                    tariff=tariff,
                    tier_order=tier,
                    lower_bound=low,
                    upper_bound=high,
                    rate=rate,
                )
        tariffs[cls_name] = tariff

    return classifications, tariffs
