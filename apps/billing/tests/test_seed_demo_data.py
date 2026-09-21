from io import StringIO

import pytest
from django.contrib.auth.models import Group, User
from django.core.management import call_command

from apps.billing.models import (
    Bill,
    Customer,
    Meter,
    MeterReading,
    Payment,
    ReadingImportBatch,
    ReadingImportRow,
    Tariff,
    WaterAccount,
)


@pytest.mark.django_db
class TestSeedDemoDataCommand:
    """Test suite for deterministic demo data seeding management command."""

    def test_seed_demo_data_clean_run(self):
        """Clean run creates ~100 accounts, meters, readings, bills, payments, tariffs."""
        out = StringIO()
        call_command("seed_demo_data", stdout=out)
        output = out.getvalue()

        assert "[OK] Deterministic demo seeding complete!" in output

        # 1. Staff users and groups
        assert Group.objects.filter(name="Administrator").exists()
        assert Group.objects.filter(name="Supervisor").exists()
        assert Group.objects.filter(name="Billing Clerk").exists()
        assert Group.objects.filter(name="Cashier").exists()

        for uname, gname in [
            ("admin", "Administrator"),
            ("supervisor", "Supervisor"),
            ("billing_clerk", "Billing Clerk"),
            ("cashier", "Cashier"),
        ]:
            user = User.objects.filter(username=uname).first()
            assert user is not None, f"User {uname} was not created."
            assert user.is_staff is True
            assert user.groups.filter(name=gname).exists()

        # 2. Sample tariffs visibly marked as sample data
        tariffs = Tariff.objects.all()
        assert tariffs.count() == 3
        for tariff in tariffs:
            assert "[SAMPLE DATA]" in tariff.name
            assert "[SAMPLE DATA]" in tariff.description or "SAMPLE TARIFF" in tariff.description
            assert tariff.brackets.count() >= 2

        # 3. Approximately 100 Customers and WaterAccounts
        customer_count = Customer.objects.count()
        account_count = WaterAccount.objects.count()
        assert 95 <= customer_count <= 105
        assert account_count == 100

        # Classifications represented
        res_count = WaterAccount.objects.filter(classification__name="Residential").count()
        com_count = WaterAccount.objects.filter(classification__name="Commercial").count()
        ins_count = WaterAccount.objects.filter(classification__name="Institutional").count()
        assert res_count == 80
        assert com_count == 15
        assert ins_count == 5

        # Account statuses represented
        assert WaterAccount.objects.filter(status=WaterAccount.Status.ACTIVE).count() >= 90
        assert WaterAccount.objects.filter(status=WaterAccount.Status.PENDING).count() >= 1
        assert WaterAccount.objects.filter(status=WaterAccount.Status.DISCONNECTED).count() >= 1

        # 4. Active and historical meters
        active_meters = Meter.objects.filter(is_active=True)
        retired_meters = Meter.objects.filter(is_active=False)
        assert active_meters.count() == 100
        assert retired_meters.count() >= 10
        for m in retired_meters:
            assert m.retired_at is not None
            assert bool(m.retirement_reason)

        # 5. Multiple months of readings
        periods = list(
            MeterReading.objects.values_list("billing_period", flat=True)
            .distinct()
            .order_by("billing_period")
        )
        assert len(periods) == 4
        assert periods == ["2026-06", "2026-07", "2026-08", "2026-09"]

        # 6. Normal reading that becomes a Bill
        acc1 = WaterAccount.objects.get(account_number="ACC-2026-0001")
        acc1_reading_08 = MeterReading.objects.get(account=acc1, billing_period="2026-08")
        assert acc1_reading_08.status == MeterReading.Status.APPROVED
        assert Bill.objects.filter(account=acc1, billing_period="2026-08").exists()

        # 7. Abnormal reading held from billing
        acc2 = WaterAccount.objects.get(account_number="ACC-2026-0002")
        acc2_reading_09 = MeterReading.objects.get(account=acc2, billing_period="2026-09")
        assert acc2_reading_09.is_abnormal is True
        assert acc2_reading_09.status == MeterReading.Status.HELD
        assert bool(acc2_reading_09.rejection_reason)
        # Verify abnormal held reading has NO Bill
        assert not Bill.objects.filter(account=acc2, billing_period="2026-09").exists()

        # 8. Bills and Payments
        bills = Bill.objects.all()
        assert bills.count() >= 200
        payments = Payment.objects.all()
        assert payments.count() >= 100

        # Verify payments change derived balance
        partially_paid_accs = WaterAccount.objects.with_balances().filter(
            _total_paid__gt=0, _balance__gt=0
        )
        assert partially_paid_accs.exists()
        sample_acc = partially_paid_accs.first()
        assert sample_acc.balance == sample_acc.total_billed - sample_acc.total_paid

        # 9. Invalid import examples
        batch = ReadingImportBatch.objects.filter(
            original_filename="demo_reading_import_exceptions.csv"
        ).first()
        assert batch is not None
        assert batch.status == ReadingImportBatch.Status.PREVIEWED
        assert batch.rows.count() == 6

        # Check invalid row examples
        invalid_rows = batch.rows.filter(status=ReadingImportRow.Status.INVALID)
        assert invalid_rows.count() >= 3
        duplicate_row = invalid_rows.filter(error_message__icontains="Duplicate reading").first()
        assert duplicate_row is not None
        negative_row = invalid_rows.filter(error_message__icontains="Negative consumption").first()
        assert negative_row is not None
        not_found_row = invalid_rows.filter(error_message__icontains="not found").first()
        assert not_found_row is not None

        # Check abnormal valid row example
        abnormal_row = batch.rows.filter(
            status=ReadingImportRow.Status.VALID, is_abnormal=True
        ).first()
        assert abnormal_row is not None

    def test_seed_demo_data_deterministic_rerun_idempotent(self):
        """Re-running seed_demo_data is deterministic and does not create duplicate records."""
        out1 = StringIO()
        call_command("seed_demo_data", stdout=out1)

        # Record counts after run 1
        users_count_1 = User.objects.count()
        groups_count_1 = Group.objects.count()
        tariffs_count_1 = Tariff.objects.count()
        customers_count_1 = Customer.objects.count()
        accounts_count_1 = WaterAccount.objects.count()
        meters_count_1 = Meter.objects.count()
        readings_count_1 = MeterReading.objects.count()
        bills_count_1 = Bill.objects.count()
        payments_count_1 = Payment.objects.count()
        batches_count_1 = ReadingImportBatch.objects.count()

        # Run 2
        out2 = StringIO()
        call_command("seed_demo_data", stdout=out2)

        # Record counts after run 2
        assert User.objects.count() == users_count_1
        assert Group.objects.count() == groups_count_1
        assert Tariff.objects.count() == tariffs_count_1
        assert Customer.objects.count() == customers_count_1
        assert WaterAccount.objects.count() == accounts_count_1
        assert Meter.objects.count() == meters_count_1
        assert MeterReading.objects.count() == readings_count_1
        assert Bill.objects.count() == bills_count_1
        assert Payment.objects.count() == payments_count_1
        assert ReadingImportBatch.objects.count() == batches_count_1

    def test_seed_demo_data_custom_seed(self):
        """Can supply a custom seed via --seed parameter."""
        out = StringIO()
        call_command("seed_demo_data", seed=99999, stdout=out)
        output = out.getvalue()
        assert "fixed seed: 99999" in output
        assert WaterAccount.objects.count() == 100
