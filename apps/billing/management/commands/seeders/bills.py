from datetime import timedelta

from django.contrib.auth.models import User

from apps.billing.models import Bill, MeterReading, WaterAccount
from apps.billing.services.tariff import TariffService


def provision_bills(
    accounts: list[WaterAccount],
    readings: list[MeterReading],
    staff_users: dict[str, User],
    stdout=None,
) -> list[Bill]:
    """Generate bills for approved readings across billing periods."""
    billing_clerk = staff_users["billing_clerk"]
    bills = []

    # Index approved readings by (account_number, billing_period)
    approved_readings = {
        (r.account.account_number, r.billing_period): r
        for r in readings
        if r.status == MeterReading.Status.APPROVED
    }

    # Bills to generate:
    # 2026-06: All accounts with approved reading
    # 2026-07: All accounts with approved reading
    # 2026-08: Accounts 1..50 with approved reading
    # 2026-09: Account ACC-2026-0001 only (ACC-2026-0003 approved but unbilled for admin demo)
    target_bill_pairs = []
    for acc in accounts:
        acc_no = acc.account_number
        acc_idx = int(acc_no.split("-")[-1])

        if (acc_no, "2026-06") in approved_readings:
            target_bill_pairs.append((acc, "2026-06"))
        if (acc_no, "2026-07") in approved_readings:
            target_bill_pairs.append((acc, "2026-07"))
        if acc_idx <= 50 and (acc_no, "2026-08") in approved_readings:
            target_bill_pairs.append((acc, "2026-08"))
        if acc_idx == 1 and (acc_no, "2026-09") in approved_readings:
            target_bill_pairs.append((acc, "2026-09"))

    for acc, period in target_bill_pairs:
        existing_bill = Bill.objects.filter(account=acc, billing_period=period).first()
        if existing_bill:
            bills.append(existing_bill)
            continue

        reading = approved_readings[(acc.account_number, period)]
        tariff = TariffService.get_tariff_for_period(acc.classification, period)
        calc_result = TariffService.calculate_bill_amount(tariff, reading.consumption)

        bill_number = f"BIL-{period.replace('-', '')}-{acc.account_number}"
        bill = Bill.objects.create(
            bill_number=bill_number,
            account=acc,
            reading=reading,
            tariff=tariff,
            billing_period=period,
            current_reading=reading.current_reading,
            previous_reading=reading.previous_reading,
            consumption=reading.consumption,
            amount=calc_result["total_amount"],
            tariff_snapshot=calc_result["snapshot"],
            issuing_user=billing_clerk,
            payment_status=Bill.PaymentStatus.UNPAID,
            issue_date=reading.reading_date + timedelta(days=2),
            due_date=reading.reading_date + timedelta(days=17),
        )
        bills.append(bill)

    return bills
