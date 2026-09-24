import random
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User

from apps.billing.models import AuditLog, Bill, Payment


def provision_payments(
    rng: random.Random,
    bills: list[Bill],
    staff_users: dict[str, User],
    stdout=None,
) -> list[Payment]:
    """Post full and partial cashier payments against bills to establish derived balances."""
    cashier = staff_users["cashier"]
    payments = []

    payment_counter = 1

    for bill in bills:
        period = bill.billing_period
        acc_idx = int(bill.account.account_number.split("-")[-1])

        existing_payments = list(bill.payments.all())
        if existing_payments:
            payments.extend(existing_payments)
            continue

        # Payment distribution strategy:
        # 2026-06 bills: 100% fully paid
        # 2026-07 bills:
        #   Accounts 1..30: fully paid
        #   Accounts 31..60: partially paid (changing derived balance)
        #   Accounts 61..100: unpaid
        # 2026-08 bills:
        #   Accounts 1..10: partially paid
        #   Accounts 11..50: unpaid
        # 2026-09 bill (ACC-2026-0001): unpaid
        if period == "2026-06":
            pay_amount = bill.amount
            status = Bill.PaymentStatus.PAID
        elif period == "2026-07":
            if acc_idx <= 30:
                pay_amount = bill.amount
                status = Bill.PaymentStatus.PAID
            elif acc_idx <= 60:
                # Partial payment of 60% of bill rounded to 2 decimals
                pay_amount = (bill.amount * Decimal("0.60")).quantize(Decimal("0.01"))
                status = Bill.PaymentStatus.PARTIALLY_PAID
            else:
                continue  # Unpaid
        elif period == "2026-08":
            if acc_idx <= 10:
                # Partial payment of 50%
                pay_amount = (bill.amount * Decimal("0.50")).quantize(Decimal("0.01"))
                status = Bill.PaymentStatus.PARTIALLY_PAID
            else:
                continue  # Unpaid
        else:
            continue  # 2026-09 remains unpaid

        receipt_sn = f"OR-2026-{payment_counter:05d}"
        payment_counter += 1

        p = Payment.objects.filter(receipt_number=receipt_sn).first()
        if not p:
            p = Payment.objects.create(
                bill=bill,
                amount=pay_amount,
                receipt_number=receipt_sn,
                payment_date=bill.issue_date + timedelta(days=5),
                posting_user=cashier,
                remarks=f"Official receipt for bill {bill.bill_number}.",
            )
            bill.payment_status = status
            bill.save(update_fields=["payment_status"])

            AuditLog.objects.create(
                actor=cashier,
                action="post_payment",
                target_type="billing.Payment",
                target_id=p.pk,
                reason=f"Posted {status} payment OR#{receipt_sn} for {bill.bill_number}.",
                new_snapshot={
                    "receipt_number": p.receipt_number,
                    "amount": str(p.amount),
                    "bill_number": bill.bill_number,
                    "account_number": bill.account.account_number,
                },
            )
        payments.append(p)

    return payments
