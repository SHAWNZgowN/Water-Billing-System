from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.billing.models import (
    AccountClassification,
    AuditLog,
    Bill,
    Customer,
    Meter,
    MeterReading,
    ReadingImportBatch,
    ReadingImportRow,
    Tariff,
    TariffBracket,
    WaterAccount,
)


@pytest.mark.django_db
class TestE2EMonthlyBillingWorkflow:
    """Comprehensive end-to-end acceptance test for the full monthly billing workflow.

    Verifies Admin-facing behavior across:
      1. Master data setup
      2. CSV reading import preview (valid, abnormal, duplicate, invalid rows)
      3. Import confirmation into pending readings
      4. Supervisor disposition (approve normal, hold abnormal)
      5. Billing Clerk bill generation (bills approved, ignores held)
      6. Cashier payment posting (partial and full settlement)
      7. Dynamic derived balance calculation
      8. Immutable audit log traceability across all stages
    """

    @pytest.fixture
    def setup_data(self):
        # 1. Provision staff groups and users
        admin_group, _ = Group.objects.get_or_create(name="Administrator")
        sup_group, _ = Group.objects.get_or_create(name="Supervisor")
        clerk_group, _ = Group.objects.get_or_create(name="Billing Clerk")
        cashier_group, _ = Group.objects.get_or_create(name="Cashier")

        supervisor = User.objects.create_user(
            username="e2e_supervisor",
            password="testpass123",
            is_staff=True,
        )
        supervisor.groups.add(sup_group)

        billing_clerk = User.objects.create_user(
            username="e2e_clerk",
            password="testpass123",
            is_staff=True,
        )
        billing_clerk.groups.add(clerk_group)

        cashier = User.objects.create_user(
            username="e2e_cashier",
            password="testpass123",
            is_staff=True,
        )
        cashier.groups.add(cashier_group)

        # 2. Master data: Classification and Tariff
        classification = AccountClassification.objects.create(
            name="Residential",
            description="Standard residential domestic water connection",
        )

        tariff = Tariff.objects.create(
            classification=classification,
            name="[SAMPLE DATA] Residential E2E Tariff",
            description="Sample tariff for E2E testing",
            base_charge=Decimal("50.00"),
            effective_date=date(2026, 1, 1),
        )
        # Tier 1: 0 - 10 m³ @ 15.00
        TariffBracket.objects.create(
            tariff=tariff,
            tier_order=1,
            lower_bound=Decimal("0.000"),
            upper_bound=Decimal("10.000"),
            rate=Decimal("15.00"),
        )
        # Tier 2: 10 - 20 m³ @ 20.00
        TariffBracket.objects.create(
            tariff=tariff,
            tier_order=2,
            lower_bound=Decimal("10.000"),
            upper_bound=Decimal("20.000"),
            rate=Decimal("20.00"),
        )
        # Tier 3: 20+ m³ @ 30.00
        TariffBracket.objects.create(
            tariff=tariff,
            tier_order=3,
            lower_bound=Decimal("20.000"),
            upper_bound=None,
            rate=Decimal("30.00"),
        )

        # 3. Two accounts: Account 1 (normal) and Account 2 (abnormal usage)
        cust1 = Customer.objects.create(
            first_name="Juan",
            last_name="Dela Cruz",
            address="Poblacion, Cortes, Bohol",
        )
        acc1 = WaterAccount.objects.create(
            account_number="ACC-E2E-001",
            customer=cust1,
            classification=classification,
            address="Poblacion, Cortes, Bohol",
            barangay="Poblacion",
            status=WaterAccount.Status.ACTIVE,
        )
        mtr1 = Meter.objects.create(
            serial_number="MTR-E2E-001",
            account=acc1,
            size="1/2 inch",
            installation_date=date(2026, 1, 15),
            initial_reading=Decimal("10.000"),
            is_active=True,
        )

        cust2 = Customer.objects.create(
            first_name="Maria",
            last_name="Santos",
            address="De la Paz, Cortes, Bohol",
        )
        acc2 = WaterAccount.objects.create(
            account_number="ACC-E2E-002",
            customer=cust2,
            classification=classification,
            address="De la Paz, Cortes, Bohol",
            barangay="De la Paz",
            status=WaterAccount.Status.ACTIVE,
        )
        mtr2 = Meter.objects.create(
            serial_number="MTR-E2E-002",
            account=acc2,
            size="1/2 inch",
            installation_date=date(2026, 1, 15),
            initial_reading=Decimal("20.000"),
            is_active=True,
        )

        cust3 = Customer.objects.create(
            first_name="Pedro",
            last_name="Penduko",
            address="Salvador, Cortes, Bohol",
        )
        acc3 = WaterAccount.objects.create(
            account_number="ACC-E2E-003",
            customer=cust3,
            classification=classification,
            address="Salvador, Cortes, Bohol",
            barangay="Salvador",
            status=WaterAccount.Status.ACTIVE,
        )
        mtr3 = Meter.objects.create(
            serial_number="MTR-E2E-003",
            account=acc3,
            size="1/2 inch",
            installation_date=date(2026, 1, 15),
            initial_reading=Decimal("30.000"),
            is_active=True,
        )

        return {
            "supervisor": supervisor,
            "billing_clerk": billing_clerk,
            "cashier": cashier,
            "tariff": tariff,
            "acc1": acc1,
            "mtr1": mtr1,
            "acc2": acc2,
            "mtr2": mtr2,
            "acc3": acc3,
            "mtr3": mtr3,
        }

    def test_full_monthly_billing_workflow_admin(self, client, setup_data):
        """Execute complete monthly billing workflow via Django admin-facing actions."""
        supervisor = setup_data["supervisor"]
        billing_clerk = setup_data["billing_clerk"]
        cashier = setup_data["cashier"]
        acc1 = setup_data["acc1"]
        acc2 = setup_data["acc2"]

        # =====================================================================
        # STEP 1: CSV Reading Import Preview (Supervisor)
        # =====================================================================
        client.force_login(supervisor)

        csv_content = (
            "account_number,meter_serial_number,billing_period,reading_date,current_reading,remarks\n"
            "ACC-E2E-001,MTR-E2E-001,2026-09,2026-09-18,25.000,Normal reading 15 m3\n"
            "ACC-E2E-002,MTR-E2E-002,2026-09,2026-09-18,120.000,Abnormal spike reading 100 m3\n"
            "ACC-E2E-001,MTR-E2E-001,2026-09,2026-09-18,25.000,Duplicate row in batch\n"
            "ACC-E2E-003,MTR-E2E-003,2026-09,2026-09-18,5.000,Negative consumption vs prior\n"
            "ACC-NONEXISTENT,MTR-999,2026-09,2026-09-18,50.000,Account does not exist\n"
        )
        csv_file = SimpleUploadedFile(
            name="monthly_readings_2026_09.csv",
            content=csv_content.encode("utf-8"),
            content_type="text/csv",
        )

        upload_url = reverse("admin:billing_readingimportbatch_add")
        response = client.post(
            upload_url,
            {"file": csv_file, "notes": "September 2026 reading batch"},
            follow=True,
        )
        assert response.status_code == 200

        batch = ReadingImportBatch.objects.first()
        assert batch is not None
        assert batch.status == ReadingImportBatch.Status.PREVIEWED
        assert batch.total_rows == 5
        assert batch.valid_rows_count == 2
        assert batch.error_rows_count == 3

        # Verify preview row details
        rows = list(batch.rows.order_by("row_number"))
        assert rows[0].status == ReadingImportRow.Status.VALID
        assert rows[0].consumption == Decimal("15.000")
        assert rows[0].is_abnormal is False

        assert rows[1].status == ReadingImportRow.Status.VALID
        assert rows[1].consumption == Decimal("100.000")
        assert rows[1].is_abnormal is True

        assert rows[2].status == ReadingImportRow.Status.INVALID
        assert "Duplicate reading" in rows[2].error_message

        assert rows[3].status == ReadingImportRow.Status.INVALID
        assert "Negative consumption" in rows[3].error_message

        assert rows[4].status == ReadingImportRow.Status.INVALID
        assert "not found" in rows[4].error_message

        # No MeterReadings should exist before confirmation
        assert MeterReading.objects.count() == 0

        # =====================================================================
        # STEP 2: Batch Confirmation (Supervisor)
        # =====================================================================
        confirm_url = reverse("admin:billing_readingimportbatch_confirm", args=[batch.pk])
        confirm_resp = client.post(confirm_url, follow=True)
        assert confirm_resp.status_code == 200

        batch.refresh_from_db()
        assert batch.status == ReadingImportBatch.Status.CONFIRMED

        # Only the 2 valid rows must become pending readings
        assert MeterReading.objects.count() == 2
        rd1 = MeterReading.objects.get(account=acc1, billing_period="2026-09")
        rd2 = MeterReading.objects.get(account=acc2, billing_period="2026-09")

        assert rd1.status == MeterReading.Status.PENDING
        assert rd1.is_abnormal is False
        assert rd1.consumption == Decimal("15.000")

        assert rd2.status == MeterReading.Status.PENDING
        assert rd2.is_abnormal is True
        assert rd2.consumption == Decimal("100.000")

        # Verify audit log recorded confirm_import
        assert AuditLog.objects.filter(
            action="confirm_import",
            target_type="billing.ReadingImportBatch",
            target_id=batch.pk,
            actor=supervisor,
        ).exists()

        # =====================================================================
        # STEP 3: Supervisor Review Decisions (Approve Normal, Hold Abnormal)
        # =====================================================================
        reading_changelist = reverse("admin:billing_meterreading_changelist")

        # 3a. Approve normal reading (rd1)
        resp_approve = client.post(
            reading_changelist,
            {
                "action": "approve_selected_readings",
                "_selected_action": [rd1.pk],
            },
            follow=True,
        )
        assert resp_approve.status_code == 200
        rd1.refresh_from_db()
        assert rd1.status == MeterReading.Status.APPROVED
        assert rd1.reviewed_by == supervisor

        # 3b. Hold abnormal reading (rd2)
        resp_hold = client.post(
            reading_changelist,
            {
                "action": "hold_selected_readings",
                "_selected_action": [rd2.pk],
            },
            follow=True,
        )
        assert resp_hold.status_code == 200
        rd2.refresh_from_db()
        assert rd2.status == MeterReading.Status.HELD
        assert rd2.reviewed_by == supervisor

        # Verify audit entries for reading disposition
        assert AuditLog.objects.filter(
            action="approve_reading", target_id=rd1.pk, actor=supervisor
        ).exists()
        assert AuditLog.objects.filter(
            action="hold_reading", target_id=rd2.pk, actor=supervisor
        ).exists()

        # =====================================================================
        # STEP 4: Bill Generation (Billing Clerk)
        # =====================================================================
        client.force_login(billing_clerk)

        generate_url = reverse("admin:billing_bill_generate")
        gen_resp = client.post(
            generate_url,
            {"billing_period": "2026-09"},
            follow=True,
        )
        assert gen_resp.status_code == 200

        # Bill must be created for approved reading rd1
        bill = Bill.objects.filter(account=acc1, billing_period="2026-09").first()
        assert bill is not None
        assert bill.reading == rd1
        assert bill.issuing_user == billing_clerk
        assert bill.payment_status == Bill.PaymentStatus.UNPAID

        # Calculation check:
        # Base: 50.00
        # Tier 1 (10 m³ @ 15.00): 150.00
        # Tier 2 (5 m³ @ 20.00): 100.00
        # Total = 50 + 150 + 100 = 300.00
        assert bill.amount == Decimal("300.00")
        assert bill.consumption == Decimal("15.000")

        # Held reading rd2 must NOT be billed
        assert not Bill.objects.filter(account=acc2, billing_period="2026-09").exists()

        # Verify audit log for bill generation
        assert AuditLog.objects.filter(
            action="generate_bill", target_id=bill.pk, actor=billing_clerk
        ).exists()

        # Verify account balance before payments
        acc1.refresh_from_db()
        assert acc1.balance == Decimal("300.00")

        # =====================================================================
        # STEP 5: Payment Posting & Derived Balance Verification (Cashier)
        # =====================================================================
        client.force_login(cashier)
        post_payment_url = reverse("admin:billing_payment_post")

        # 5a. Post Partial Payment: 100.00 PHP out of 300.00 PHP
        pay_partial_resp = client.post(
            post_payment_url,
            {
                "bill": bill.pk,
                "amount": "100.00",
                "receipt_number": "OR-E2E-0001",
                "payment_date": "2026-09-20",
                "remarks": "Partial payment at municipal counter",
            },
            follow=True,
        )
        assert pay_partial_resp.status_code == 200

        bill.refresh_from_db()
        assert bill.payment_status == Bill.PaymentStatus.PARTIALLY_PAID
        assert bill.total_paid == Decimal("100.00")
        assert bill.remaining_balance == Decimal("200.00")

        # Derived account balance check
        acc1.refresh_from_db()
        assert acc1.total_billed == Decimal("300.00")
        assert acc1.total_paid == Decimal("100.00")
        assert acc1.balance == Decimal("200.00")

        # Verify audit log for partial payment
        assert AuditLog.objects.filter(
            action="post_payment",
            actor=cashier,
            reason__icontains="OR-E2E-0001",
        ).exists()

        # 5b. Post Remaining Payment: 200.00 PHP (Full Settlement)
        pay_full_resp = client.post(
            post_payment_url,
            {
                "bill": bill.pk,
                "amount": "200.00",
                "receipt_number": "OR-E2E-0002",
                "payment_date": "2026-09-21",
                "remarks": "Final payment clearing balance",
            },
            follow=True,
        )
        assert pay_full_resp.status_code == 200

        bill.refresh_from_db()
        assert bill.payment_status == Bill.PaymentStatus.PAID
        assert bill.total_paid == Decimal("300.00")
        assert bill.remaining_balance == Decimal("0.00")

        # Derived account balance check
        acc1.refresh_from_db()
        assert acc1.total_billed == Decimal("300.00")
        assert acc1.total_paid == Decimal("300.00")
        assert acc1.balance == Decimal("0.00")

        # =====================================================================
        # STEP 6: Audit Events Completeness Verification
        # =====================================================================
        logged_actions = list(AuditLog.objects.values_list("action", flat=True))
        expected_actions = [
            "confirm_import",
            "approve_reading",
            "hold_reading",
            "generate_bill",
            "post_payment",
        ]
        for act in expected_actions:
            assert act in logged_actions, f"Expected action '{act}' not found in audit trail."

        # Verify every audit log entry has essential attributes
        for entry in AuditLog.objects.all():
            assert entry.actor is not None
            assert bool(entry.reason)
            assert bool(entry.target_type)
            assert entry.target_id is not None
            assert entry.timestamp is not None
