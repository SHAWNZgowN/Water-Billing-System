import random
from datetime import date, datetime, timezone
from decimal import Decimal

from django.contrib.auth.models import User

from apps.billing.models import Meter, MeterReading, WaterAccount


def provision_readings(
    rng: random.Random,
    accounts: list[WaterAccount],
    active_meters: dict[str, Meter],
    staff_users: dict[str, User],
    stdout=None,
) -> list[MeterReading]:
    """Create meter readings across multiple months (2026-06 to 2026-09)."""
    supervisor = staff_users["supervisor"]
    readings = []

    periods = [
        ("2026-06", date(2026, 6, 20)),
        ("2026-07", date(2026, 7, 20)),
        ("2026-08", date(2026, 8, 20)),
        ("2026-09", date(2026, 9, 18)),
    ]

    account_indices = {
        acc.account_number: active_meters[acc.account_number].initial_reading
        for acc in accounts
    }

    for p_idx, (period, rdate) in enumerate(periods):
        for acc in accounts:
            if acc.status == WaterAccount.Status.DISCONNECTED and p_idx >= 2:
                continue  # Disconnected accounts stop accumulating readings

            meter = active_meters[acc.account_number]
            prev_reading = account_indices[acc.account_number]

            existing_rd = MeterReading.objects.filter(
                account=acc, billing_period=period
            ).first()
            if existing_rd:
                account_indices[acc.account_number] = existing_rd.current_reading
                readings.append(existing_rd)
                continue

            # Account ACC-2026-0002 has an abnormal reading in 2026-09 held from billing
            if acc.account_number == "ACC-2026-0002" and period == "2026-09":
                consumption = Decimal("350.000")  # > 50.000 threshold
                curr_reading = prev_reading + consumption
                is_abnormal = True
                status = MeterReading.Status.HELD
                notes = "High usage spike (350 m³). Held from billing for site pipe check."
                reviewed_by = supervisor
                reviewed_at = datetime(2026, 9, 19, 9, 30, tzinfo=timezone.utc)
            else:
                # Normal consumption based on classification
                if acc.classification.name == "Residential":
                    raw_c = rng.randint(8, 22) + (rng.randint(100, 900) / 1000.0)
                elif acc.classification.name == "Commercial":
                    raw_c = rng.randint(20, 45) + (rng.randint(100, 900) / 1000.0)
                else:
                    raw_c = rng.randint(30, 48) + (rng.randint(100, 900) / 1000.0)

                consumption = Decimal(f"{raw_c:.3f}")
                curr_reading = (prev_reading + consumption).quantize(Decimal("0.001"))
                is_abnormal = False
                notes = "Regular analog meter reading."

                # Status rules
                if period in ["2026-06", "2026-07", "2026-08"]:
                    status = MeterReading.Status.APPROVED
                    reviewed_by = supervisor
                    reviewed_at = datetime(
                        rdate.year, rdate.month, rdate.day, 16, 0, tzinfo=timezone.utc
                    )
                else:  # 2026-09
                    # Accounts 1..20 are approved; 21..100 are pending
                    acc_idx = int(acc.account_number.split("-")[-1])
                    if acc_idx <= 20:
                        status = MeterReading.Status.APPROVED
                        reviewed_by = supervisor
                        reviewed_at = datetime(
                            rdate.year, rdate.month, rdate.day, 16, 0, tzinfo=timezone.utc
                        )
                    else:
                        status = MeterReading.Status.PENDING
                        reviewed_by = None
                        reviewed_at = None

            rd = MeterReading(
                account=acc,
                meter=meter,
                billing_period=period,
                reading_date=rdate,
                current_reading=curr_reading,
                previous_reading=prev_reading,
                consumption=consumption,
                remarks=notes,
                submitting_user=supervisor,
                is_abnormal=is_abnormal,
                status=status,
                reviewed_by=reviewed_by,
                reviewed_at=reviewed_at,
                rejection_reason=notes if status == MeterReading.Status.HELD else "",
            )
            rd.save()
            account_indices[acc.account_number] = curr_reading
            readings.append(rd)

    return readings
