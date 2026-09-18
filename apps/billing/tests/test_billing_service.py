from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError

from apps.billing.models import AuditLog, Bill, MeterReading
from apps.billing.services import BillingService
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    AdministratorUserFactory,
    BillingClerkUserFactory,
    MeterFactory,
    MeterReadingFactory,
    SupervisorUserFactory,
    TariffBracketFactory,
    TariffFactory,
    UserFactory,
    WaterAccountFactory,
)


@pytest.mark.django_db
class TestBillingServiceGeneration:
    @pytest.fixture
    def billing_clerk(self):
        return BillingClerkUserFactory()

    @pytest.fixture
    def setup_data(self):
        classification = AccountClassificationFactory(name="Residential")
        account = WaterAccountFactory(classification=classification)
        meter = MeterFactory(account=account, initial_reading=Decimal("0.000"))

        tariff = TariffFactory(
            classification=classification,
            name="Residential 2026",
            effective_date=date(2026, 1, 1),
            end_date=None,
            base_charge=Decimal("20.00"),
        )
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
            lower_bound=Decimal("10.000"),
            upper_bound=None,
            rate=Decimal("25.00"),
        )

        reading = MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-01",
            current_reading=Decimal("15.000"),
            previous_reading=Decimal("0.000"),
            consumption=Decimal("15.000"),
            status=MeterReading.Status.APPROVED,
        )
        return {
            "classification": classification,
            "account": account,
            "meter": meter,
            "tariff": tariff,
            "reading": reading,
        }

    def test_bill_generation_successful_and_reproducible(self, billing_clerk, setup_data):
        result = BillingService.generate_bills_for_period("2026-01", billing_clerk)
        assert result.created_count == 1
        assert result.skipped_count == 0

        bill = Bill.objects.get(account=setup_data["account"], billing_period="2026-01")
        assert bill.bill_number == f"BIL-202601-{setup_data['account'].account_number}"
        assert bill.consumption == Decimal("15.000")
        assert bill.current_reading == Decimal("15.000")
        assert bill.previous_reading == Decimal("0.000")
        assert bill.issuing_user == billing_clerk
        assert bill.payment_status == Bill.PaymentStatus.UNPAID

        # T1: 10 * 15 = 150; T2: 5 * 25 = 125; Base: 20 -> 295.00
        assert bill.amount == Decimal("295.00")
        assert bill.tariff_snapshot["total_amount"] == "295.00"
        assert len(bill.tariff_snapshot["brackets"]) == 2

    def test_consumption_calculated_from_current_minus_previous_snapshot(
        self, billing_clerk, setup_data
    ):
        account2 = WaterAccountFactory(classification=setup_data["classification"])
        meter2 = MeterFactory(account=account2, initial_reading=Decimal("10.000"))
        MeterReadingFactory(
            account=account2,
            meter=meter2,
            billing_period="2026-01",
            current_reading=Decimal("30.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("20.000"),
            status=MeterReading.Status.APPROVED,
        )

        res = BillingService.generate_bills_for_period(
            "2026-01", billing_clerk, account_ids=[account2.pk]
        )
        bill = res.bills[0]
        # Current (30) - Previous (10) = 20
        assert bill.consumption == Decimal("20.000")
        assert bill.previous_reading == Decimal("10.000")
        assert bill.current_reading == Decimal("30.000")

    def test_bill_generation_fails_clearly_when_no_tariff_covers_period(
        self, billing_clerk, setup_data
    ):
        setup_data["tariff"].effective_date = date(2026, 2, 1)
        setup_data["tariff"].save()

        with pytest.raises(ValidationError) as exc:
            BillingService.generate_bills_for_period("2026-01", billing_clerk)
        assert "No active tariff covers billing period '2026-01'" in str(exc.value)
        assert Bill.objects.count() == 0

    def test_only_approved_meter_readings_are_eligible(self, billing_clerk, setup_data):
        # Pending reading
        a_pending = WaterAccountFactory(classification=setup_data["classification"])
        m_pending = MeterFactory(account=a_pending)
        MeterReadingFactory(
            account=a_pending,
            meter=m_pending,
            billing_period="2026-01",
            status=MeterReading.Status.PENDING,
        )

        # Held reading
        a_held = WaterAccountFactory(classification=setup_data["classification"])
        m_held = MeterFactory(account=a_held)
        MeterReadingFactory(
            account=a_held,
            meter=m_held,
            billing_period="2026-01",
            status=MeterReading.Status.HELD,
        )

        # Rejected reading
        a_rejected = WaterAccountFactory(classification=setup_data["classification"])
        m_rejected = MeterFactory(account=a_rejected)
        MeterReadingFactory(
            account=a_rejected,
            meter=m_rejected,
            billing_period="2026-01",
            status=MeterReading.Status.REJECTED,
            rejection_reason="Unusable reading",
        )

        result = BillingService.generate_bills_for_period(
            "2026-01", billing_clerk, account_ids=[a_pending.pk, a_held.pk, a_rejected.pk]
        )
        assert result.created_count == 0
        assert Bill.objects.filter(account__in=[a_pending, a_held, a_rejected]).count() == 0

    def test_account_cannot_receive_more_than_one_bill_per_period(self, billing_clerk, setup_data):
        BillingService.generate_bills_for_period("2026-01", billing_clerk)
        assert Bill.objects.count() == 1

        # Attempt to create duplicate bill directly violates database constraint
        with pytest.raises(Exception):
            Bill.objects.create(
                bill_number="BIL-DUPLICATE-001",
                account=setup_data["account"],
                reading=setup_data["reading"],
                tariff=setup_data["tariff"],
                billing_period="2026-01",
                current_reading=Decimal("15.000"),
                previous_reading=Decimal("0.000"),
                consumption=Decimal("15.000"),
                amount=Decimal("295.00"),
                tariff_snapshot={},
                issuing_user=billing_clerk,
            )

    def test_bill_generation_is_idempotent(self, billing_clerk, setup_data):
        res1 = BillingService.generate_bills_for_period("2026-01", billing_clerk)
        assert res1.created_count == 1
        assert res1.skipped_count == 0
        assert Bill.objects.count() == 1

        # Rerunning does not duplicate bills or alter existing
        res2 = BillingService.generate_bills_for_period("2026-01", billing_clerk)
        assert res2.created_count == 0
        assert res2.skipped_count == 1
        assert Bill.objects.count() == 1

    def test_bill_generation_is_atomic_on_failure(self, billing_clerk):
        """If any account fails in a multi-account batch, the entire generation rolls back."""
        c1 = AccountClassificationFactory(name="Residential")
        c2 = AccountClassificationFactory(name="Commercial")

        a1 = WaterAccountFactory(classification=c1)
        a2 = WaterAccountFactory(classification=c2)

        m1 = MeterFactory(account=a1)
        m2 = MeterFactory(account=a2)

        # c1 has tariff, c2 has no tariff
        t1 = TariffFactory(classification=c1, effective_date=date(2026, 1, 1))
        TariffBracketFactory(tariff=t1)

        MeterReadingFactory(
            account=a1, meter=m1, billing_period="2026-01", status=MeterReading.Status.APPROVED
        )
        MeterReadingFactory(
            account=a2, meter=m2, billing_period="2026-01", status=MeterReading.Status.APPROVED
        )

        with pytest.raises(ValidationError):
            BillingService.generate_bills_for_period("2026-01", billing_clerk)

        # Atomicity: neither bill was created
        assert Bill.objects.count() == 0

    def test_editing_tariff_later_does_not_change_existing_bill(self, billing_clerk, setup_data):
        BillingService.generate_bills_for_period("2026-01", billing_clerk)
        bill = Bill.objects.get(account=setup_data["account"], billing_period="2026-01")
        original_amount = bill.amount
        original_snapshot = dict(bill.tariff_snapshot)

        # Modify the tariff and its brackets later
        tariff = setup_data["tariff"]
        tariff.base_charge = Decimal("500.00")
        tariff.save()

        bracket = tariff.brackets.first()
        bracket.rate = Decimal("99.99")
        bracket.save()

        # Bill remains completely unchanged
        bill.refresh_from_db()
        assert bill.amount == original_amount
        assert bill.tariff_snapshot == original_snapshot
        assert bill.tariff_snapshot["base_charge"] == "20.00"

    def test_existing_bill_is_immutable_against_core_edits(self, billing_clerk, setup_data):
        BillingService.generate_bills_for_period("2026-01", billing_clerk)
        bill = Bill.objects.get(account=setup_data["account"], billing_period="2026-01")

        bill.amount = Decimal("10.00")
        with pytest.raises(ValidationError) as exc:
            bill.save()
        assert "Generated bills are immutable" in str(exc.value)

    def test_bill_generation_creates_audit_event(self, billing_clerk, setup_data):
        BillingService.generate_bills_for_period("2026-01", billing_clerk)
        bill = Bill.objects.get(account=setup_data["account"], billing_period="2026-01")

        audit = AuditLog.objects.filter(
            action="generate_bill",
            target_type="billing.Bill",
            target_id=bill.pk,
        ).first()
        assert audit is not None
        assert audit.actor == billing_clerk
        assert audit.new_snapshot["bill_number"] == bill.bill_number
        assert audit.new_snapshot["account_number"] == setup_data["account"].account_number
        assert audit.new_snapshot["amount"] == str(bill.amount)


@pytest.mark.django_db
class TestBillingRolePermissions:
    @pytest.fixture
    def setup_reading(self):
        classification = AccountClassificationFactory()
        account = WaterAccountFactory(classification=classification)
        meter = MeterFactory(account=account)
        tariff = TariffFactory(classification=classification, effective_date=date(2026, 1, 1))
        TariffBracketFactory(tariff=tariff)
        reading = MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-01",
            status=MeterReading.Status.APPROVED,
        )
        return reading

    def test_billing_clerk_can_generate_bills(self, setup_reading):
        clerk = BillingClerkUserFactory()
        result = BillingService.generate_bills_for_period("2026-01", clerk)
        assert result.created_count == 1

    def test_administrator_can_generate_bills(self, setup_reading):
        admin_user = AdministratorUserFactory()
        result = BillingService.generate_bills_for_period("2026-01", admin_user)
        assert result.created_count == 1

    def test_supervisor_cannot_generate_bills(self, setup_reading):
        supervisor = SupervisorUserFactory()
        with pytest.raises(PermissionDenied) as exc:
            BillingService.generate_bills_for_period("2026-01", supervisor)
        assert "Only billing clerks or administrators" in str(exc.value)
        assert Bill.objects.count() == 0

    def test_cashier_cannot_generate_bills(self, setup_reading):
        cashier = UserFactory()
        cashier_group, _ = Group.objects.get_or_create(name="Cashier")
        cashier.groups.add(cashier_group)

        with pytest.raises(PermissionDenied) as exc:
            BillingService.generate_bills_for_period("2026-01", cashier)
        assert "Only billing clerks or administrators" in str(exc.value)
        assert Bill.objects.count() == 0

    def test_unprivileged_staff_cannot_generate_bills(self, setup_reading):
        plain_user = UserFactory()
        with pytest.raises(PermissionDenied):
            BillingService.generate_bills_for_period("2026-01", plain_user)
        assert Bill.objects.count() == 0
