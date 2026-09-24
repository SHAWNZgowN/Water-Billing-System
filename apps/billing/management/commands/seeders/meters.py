from datetime import date
from decimal import Decimal

from apps.billing.models import Meter, WaterAccount


def provision_meters(
    accounts: list[WaterAccount], stdout=None
) -> tuple[dict[str, Meter], list[Meter]]:
    """Create 100 active meters and 15 retired historical meters."""
    active_meters = {}
    retired_meters = []

    for idx, acc in enumerate(accounts, start=1):
        active_sn = f"MTR-2026-{idx:04d}"
        active_mtr = Meter.objects.filter(serial_number=active_sn).first()

        # For the first 15 accounts, create a retired historical meter first
        if idx <= 15:
            hist_sn = f"MTR-HIST-{idx:04d}"
            hist_mtr = Meter.objects.filter(serial_number=hist_sn).first()
            if not hist_mtr:
                hist_mtr = Meter(
                    serial_number=hist_sn,
                    account=acc,
                    size="1/2 inch",
                    installation_date=date(2023, 6, 1),
                    initial_reading=Decimal("0.000"),
                    is_active=False,
                    retired_at=date(2026, 1, 10),
                    retirement_reason="Dial mechanism clouded; replaced in annual upgrade.",
                )
                hist_mtr.save()
            retired_meters.append(hist_mtr)

        if not active_mtr:
            active_mtr = Meter(
                serial_number=active_sn,
                account=acc,
                size="1/2 inch",
                installation_date=date(2026, 1, 15),
                initial_reading=Decimal("10.000"),
                is_active=True,
            )
            active_mtr.save()
        active_meters[acc.account_number] = active_mtr

    return active_meters, retired_meters
