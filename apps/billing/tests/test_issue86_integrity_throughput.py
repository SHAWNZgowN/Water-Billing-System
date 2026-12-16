from datetime import date
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from apps.billing.models import (
    AccountClassification,
    AuditLog,
    Bill,
    Customer,
    Meter,
    MeterReading,
    Tariff,
    TariffBracket,
    WaterAccount,
)
from apps.billing.services import (
    BillingService,
    PaymentService,
    ReadingImportService,
    ReadingReviewService,
)

User = get_user_model()
pytestmark = pytest.mark.django_db


def _make_jpeg_upload(name: str = "meter.jpg") -> SimpleUploadedFile:
    buf = BytesIO()
    Image.new("RGB", (8, 8), color=(10, 120, 200)).save(buf, format="JPEG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


def _make_staff_user(username: str, group_name: str | None = None, is_superuser: bool = False):
    user = User.objects.create_user(
        username=username,
        password="test-password-123!",
        is_staff=True,
        is_superuser=is_superuser,
    )
    if group_name:
        group, _ = Group.objects.get_or_create(name=group_name)
        user.groups.add(group)
    return user


def _make_tariff(classification, name="Res 2026", unbounded=True):
    tariff = Tariff.objects.create(
        classification=classification,
        name=name,
        effective_date=date(2026, 1, 1),
        base_charge=Decimal("100.00"),
    )
    TariffBracket.objects.create(
        tariff=tariff,
        tier_order=1,
        lower_bound=Decimal("0.000"),
        upper_bound=Decimal("10.000"),
        rate=Decimal("15.00"),
    )
    TariffBracket.objects.create(
        tariff=tariff,
        tier_order=2,
        lower_bound=Decimal("10.000"),
        upper_bound=None if unbounded else Decimal("30.000"),
        rate=Decimal("20.00"),
    )
    return tariff


def _seed_approved_readings(classification, billing_period: str, count: int, user, prefix: str):
    readings = []
    for idx in range(count):
        customer = Customer.objects.create(
            first_name=f"Cust{prefix}{idx}",
            last_name="Test",
            address="123 Main St",
        )
        account = WaterAccount.objects.create(
            account_number=f"{prefix}-{idx:04d}",
            customer=customer,
            classification=classification,
            status=WaterAccount.Status.ACTIVE,
        )
        meter = Meter.objects.create(
            serial_number=f"MTR-{prefix}-{idx:04d}",
            account=account,
            initial_reading=Decimal("0.000"),
            size="1/2 inch",
            installation_date=date(2025, 1, 1),
            is_active=True,
        )
        readings.append(
            MeterReading.objects.create(
                account=account,
                meter=meter,
                billing_period=billing_period,
                reading_date=date(2026, 3, 25),
                current_reading=Decimal("15.000"),
                previous_reading=Decimal("0.000"),
                consumption=Decimal("15.000"),
                submitting_user=user,
                status=MeterReading.Status.APPROVED,
            )
        )
    return readings


class TestUnboundedFinalTariffBracket:
    def test_model_rejects_bounded_final_bracket(self):
        cls = AccountClassification.objects.create(name="Residential-Bounded")
        tariff = _make_tariff(cls, name="Bounded Tariff", unbounded=False)

        with pytest.raises(ValidationError, match="unbounded upper limit"):
            tariff.validate_brackets()

        with pytest.raises(ValidationError, match="unbounded upper limit"):
            tariff.calculate_charges(Decimal("50.000"))

    def test_admin_inline_formset_returns_clean_validation_error(self, client):
        admin_user = _make_staff_user("tariff_admin", is_superuser=True)
        cls = AccountClassification.objects.create(name="Residential-Admin")
        client.force_login(admin_user)

        add_url = reverse("admin:billing_tariff_add")
        payload = {
            "classification": str(cls.pk),
            "name": "Bounded Admin Tariff",
            "effective_date": "2026-01-01",
            "end_date": "",
            "base_charge": "100.00",
            "description": "",
            "brackets-TOTAL_FORMS": "1",
            "brackets-INITIAL_FORMS": "0",
            "brackets-MIN_NUM_FORMS": "0",
            "brackets-MAX_NUM_FORMS": "1000",
            "brackets-0-tier_order": "1",
            "brackets-0-lower_bound": "0.000",
            "brackets-0-upper_bound": "20.000",
            "brackets-0-rate": "15.00",
        }
        response = client.post(add_url, data=payload)
        assert response.status_code == 200
        assert not Tariff.objects.filter(name="Bounded Admin Tariff").exists()
        assert b"unbounded upper limit" in response.content


class TestHighThroughputBillGeneration:
    def test_query_count_is_constant_between_n10_and_n40(self):
        clerk = _make_staff_user("bill_clerk", group_name="Billing Clerk")
        cls = AccountClassification.objects.create(name="Residential-Scale")
        _make_tariff(cls, name="Scale Tariff", unbounded=True)

        _seed_approved_readings(cls, "2026-03", 10, clerk, prefix="A")
        with CaptureQueriesContext(connection) as ctx_10:
            res_10 = BillingService.generate_bills_for_period("2026-03", clerk)
        assert res_10.created_count == 10
        assert AuditLog.objects.filter(action="generate_bill").count() == 10

        _seed_approved_readings(cls, "2026-04", 40, clerk, prefix="B")
        with CaptureQueriesContext(connection) as ctx_40:
            res_40 = BillingService.generate_bills_for_period("2026-04", clerk)
        assert res_40.created_count == 40
        assert AuditLog.objects.filter(action="generate_bill").count() == 50

        # O(1) queries per classification regardless of account count
        assert len(ctx_40) == len(ctx_10)


class TestStatusOnlySaveAndBulkReview:
    def test_meter_reading_status_update_skips_image_disk_read(self, tmp_path, settings):
        settings.MEDIA_ROOT = str(tmp_path)
        supervisor = _make_staff_user("sup_img", group_name="Supervisor")
        cls = AccountClassification.objects.create(name="Residential-Img")
        customer = Customer.objects.create(first_name="Img", last_name="User", address="1 St")
        account = WaterAccount.objects.create(
            account_number="IMG-0001",
            customer=customer,
            classification=cls,
            status=WaterAccount.Status.ACTIVE,
        )
        meter = Meter.objects.create(
            serial_number="MTR-IMG-0001",
            account=account,
            initial_reading=Decimal("0.000"),
            size="1/2 inch",
            installation_date=date(2025, 1, 1),
            is_active=True,
        )
        reading = MeterReading.objects.create(
            account=account,
            meter=meter,
            billing_period="2026-03",
            reading_date=date(2026, 3, 25),
            current_reading=Decimal("10.000"),
            previous_reading=Decimal("0.000"),
            consumption=Decimal("10.000"),
            submitting_user=supervisor,
            meter_image=_make_jpeg_upload(),
            status=MeterReading.Status.PENDING,
        )

        with patch("apps.billing.validators.Image.open") as mock_open:
            ReadingReviewService.approve_reading(reading, supervisor)
            mock_open.assert_not_called()

    def test_bulk_review_methods_zero_image_disk_reads(self, tmp_path, settings):
        settings.MEDIA_ROOT = str(tmp_path)
        supervisor = _make_staff_user("sup_bulk", group_name="Supervisor")
        cls = AccountClassification.objects.create(name="Residential-Bulk")
        readings = []
        for idx in range(3):
            customer = Customer.objects.create(
                first_name=f"Bulk{idx}", last_name="User", address="1 St"
            )
            account = WaterAccount.objects.create(
                account_number=f"BLK-{idx:04d}",
                customer=customer,
                classification=cls,
                status=WaterAccount.Status.ACTIVE,
            )
            meter = Meter.objects.create(
                serial_number=f"MTR-BLK-{idx:04d}",
                account=account,
                initial_reading=Decimal("0.000"),
                size="1/2 inch",
                installation_date=date(2025, 1, 1),
                is_active=True,
            )
            readings.append(
                MeterReading.objects.create(
                    account=account,
                    meter=meter,
                    billing_period="2026-03",
                    reading_date=date(2026, 3, 25),
                    current_reading=Decimal("10.000"),
                    previous_reading=Decimal("0.000"),
                    consumption=Decimal("10.000"),
                    submitting_user=supervisor,
                    meter_image=_make_jpeg_upload(f"m{idx}.jpg"),
                    status=MeterReading.Status.PENDING,
                )
            )

        with patch("apps.billing.validators.Image.open") as mock_open:
            hold_res = ReadingReviewService.bulk_hold_readings([readings[0]], supervisor)
            assert hold_res.updated_count == 1

            approve_res = ReadingReviewService.bulk_approve_readings(
                [readings[0], readings[1]], supervisor
            )
            assert approve_res.updated_count == 2

            reject_res = ReadingReviewService.bulk_reject_readings(
                [readings[2]], supervisor, reason="Blurry photo"
            )
            assert reject_res.updated_count == 1
            mock_open.assert_not_called()

    def test_bill_status_only_save_skips_full_clean_but_full_save_enforces_immutability(self):
        clerk = _make_staff_user("bill_imm", group_name="Billing Clerk")
        cls = AccountClassification.objects.create(name="Residential-Imm")
        _make_tariff(cls, name="Imm Tariff", unbounded=True)
        _seed_approved_readings(cls, "2026-05", 1, clerk, prefix="IMM")
        bill = BillingService.generate_bills_for_period("2026-05", clerk).bills[0]

        with patch.object(Bill, "full_clean") as mock_clean:
            bill.payment_status = Bill.PaymentStatus.PAID
            bill.save(update_fields=["payment_status", "updated_at"])
            mock_clean.assert_not_called()

        bill.amount = Decimal("9999.99")
        with pytest.raises(ValidationError, match="immutable"):
            bill.save()


class TestConcurrencyRaceHandling:
    def test_bill_generation_integrity_error_raises_validation_error(self):
        clerk = _make_staff_user("bill_race", group_name="Billing Clerk")
        cls = AccountClassification.objects.create(name="Residential-Race")
        _make_tariff(cls, name="Race Tariff", unbounded=True)
        _seed_approved_readings(cls, "2026-06", 1, clerk, prefix="RC")

        with patch.object(Bill.objects, "bulk_create", side_effect=IntegrityError("dup")):
            with pytest.raises(ValidationError, match="Concurrent bill generation conflict"):
                BillingService.generate_bills_for_period("2026-06", clerk)

    def test_payment_posting_integrity_error_raises_validation_error(self):
        user = _make_staff_user("cashier_race", is_superuser=True)
        cls = AccountClassification.objects.create(name="Residential-PayRace")
        _make_tariff(cls, name="PayRace Tariff", unbounded=True)
        _seed_approved_readings(cls, "2026-07", 1, user, prefix="PR")
        bill = BillingService.generate_bills_for_period("2026-07", user).bills[0]

        with patch(
            "apps.billing.services.payment.Payment.objects.create",
            side_effect=IntegrityError("unique receipt"),
        ):
            with pytest.raises(ValidationError, match="already exists"):
                PaymentService.post_payment(
                    bill=bill,
                    amount=Decimal("50.00"),
                    receipt_number="OR-RACE-001",
                    user=user,
                )

    def test_confirm_import_integrity_error_raises_validation_error(self):
        supervisor = _make_staff_user("sup_imp_race", group_name="Supervisor")
        cls = AccountClassification.objects.create(name="Residential-ImpRace")
        customer = Customer.objects.create(first_name="Imp", last_name="Race", address="1 St")
        account = WaterAccount.objects.create(
            account_number="IMP-0001",
            customer=customer,
            classification=cls,
            status=WaterAccount.Status.ACTIVE,
        )
        Meter.objects.create(
            serial_number="MTR-IMP-0001",
            account=account,
            initial_reading=Decimal("0.000"),
            size="1/2 inch",
            installation_date=date(2025, 1, 1),
            is_active=True,
        )
        csv_content = (
            b"account_number,meter_serial_number,billing_period,reading_date,current_reading\n"
            b"IMP-0001,MTR-IMP-0001,2026-08,2026-08-25,12.000\n"
        )
        batch = ReadingImportService.preview_import(BytesIO(csv_content), "race.csv", supervisor)

        with patch.object(MeterReading, "save", side_effect=IntegrityError("dup reading")):
            with pytest.raises(ValidationError, match="already exists"):
                ReadingImportService.confirm_import(batch, supervisor)
