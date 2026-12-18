"""Tests for Issue #85: unified Reading Evaluation, post-rejection re-submission,
active account enforcement, clean rejection_reason history, pre-auth enumeration
protection, and CSV preview/confirmation hardening.
"""

import uuid
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.billing.billing_period import is_valid_billing_period, parse_billing_period
from apps.billing.models import Meter, MeterReading, ReadingImportRow, WaterAccount
from apps.billing.services import (
    BillingService,
    ReadingImportService,
    ReadingReviewService,
    ReadingSubmissionInput,
    ReadingSubmissionService,
)
from apps.billing.services.reading_evaluation import (
    bulk_previous_approved_readings,
    previous_approved_reading_for,
)
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    AdministratorUserFactory,
    BillingClerkUserFactory,
    MeterFactory,
    MeterReadingFactory,
    PlumberUserFactory,
    RouteAssignmentFactory,
    RouteFactory,
    RouteStopFactory,
    SupervisorUserFactory,
    TariffBracketFactory,
    TariffFactory,
    WaterAccountFactory,
)


def _setup_tariff(classification):
    tariff = TariffFactory(
        classification=classification,
        name=f"Tariff-{classification.name}",
        base_charge=Decimal("50.00"),
        effective_date=date(2025, 1, 1),
        end_date=None,
    )
    TariffBracketFactory(
        tariff=tariff,
        tier_order=1,
        lower_bound=Decimal("0.000"),
        upper_bound=None,
        rate=Decimal("15.00"),
    )
    return tariff


def _assign(plumber, account, meter, period="2026-02"):
    route = RouteFactory()
    stop = RouteStopFactory(route=route, account=account, meter=meter, sequence=1)
    RouteAssignmentFactory(route=route, reader=plumber, billing_period=period)
    return stop


def _auth_client(user):
    client = APIClient()
    resp = client.post(
        reverse("token-obtain-pair"),
        {"username": user.username, "password": "testpass123"},
        format="json",
    )
    assert resp.status_code == 200
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {resp.json()['access']}")
    return client


@pytest.mark.django_db
class TestBillingPeriodAndReadingEvaluation:
    def test_billing_period_utility(self):
        assert is_valid_billing_period("2026-02") is True
        assert is_valid_billing_period("2026-13") is False
        year, month, start, end = parse_billing_period("2026-02")
        assert (year, month, start, end) == (2026, 2, date(2026, 2, 1), date(2026, 2, 28))

    def test_prior_approved_reading_strictly_filters_billing_period_lt_target(self):
        account = WaterAccountFactory(status=WaterAccount.Status.ACTIVE)
        meter = MeterFactory(account=account, initial_reading=Decimal("10.000"))
        # Approved reading in a LATER period (2026-03) must NOT be used as baseline for 2026-02
        MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-03",
            reading_date=date(2026, 3, 15),
            current_reading=Decimal("80.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("70.000"),
            status=MeterReading.Status.APPROVED,
        )
        assert previous_approved_reading_for(
            account.id, meter.id, "2026-02", meter.initial_reading
        ) == Decimal("10.000")
        assert bulk_previous_approved_readings([account.id], "2026-02") == {}


@pytest.mark.django_db
class TestPostRejectionResubmission:
    def test_mobile_resubmission_after_rejection_and_billing(self):
        classification = AccountClassificationFactory()
        _setup_tariff(classification)
        account = WaterAccountFactory(
            classification=classification, status=WaterAccount.Status.ACTIVE
        )
        meter = MeterFactory(account=account, initial_reading=Decimal("10.000"))
        plumber = PlumberUserFactory()
        supervisor = SupervisorUserFactory()
        clerk = BillingClerkUserFactory()
        _assign(plumber, account, meter, "2026-02")

        first = ReadingSubmissionService.submit_reading(
            ReadingSubmissionInput(
                submitting_user=plumber,
                account_number=account.account_number,
                meter_serial_number=meter.serial_number,
                billing_period="2026-02",
                reading_date=date(2026, 2, 10),
                current_reading=Decimal("30.000"),
                client_submission_id=uuid.uuid4(),
            )
        ).reading

        ReadingReviewService.reject_reading(first, supervisor, reason="Blurry photo")
        first.refresh_from_db()
        assert first.status == MeterReading.Status.REJECTED

        # Replacement reading for same account and billing period succeeds
        replacement = ReadingSubmissionService.submit_reading(
            ReadingSubmissionInput(
                submitting_user=plumber,
                account_number=account.account_number,
                meter_serial_number=meter.serial_number,
                billing_period="2026-02",
                reading_date=date(2026, 2, 11),
                current_reading=Decimal("25.000"),
                client_submission_id=uuid.uuid4(),
            )
        ).reading

        assert MeterReading.objects.filter(account=account, billing_period="2026-02").count() == 2
        ReadingReviewService.approve_reading(replacement, supervisor)
        bill = BillingService.generate_bill_for_reading(replacement, clerk)
        assert bill.reading_id == replacement.pk
        assert bill.consumption == Decimal("15.000")

    def test_csv_resubmission_after_rejection(self):
        account = WaterAccountFactory(status=WaterAccount.Status.ACTIVE)
        meter = MeterFactory(account=account, initial_reading=Decimal("10.000"))
        supervisor = SupervisorUserFactory()

        rejected = MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-02",
            reading_date=date(2026, 2, 10),
            current_reading=Decimal("30.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("20.000"),
            status=MeterReading.Status.REJECTED,
            rejection_reason="Wrong reading",
        )
        assert rejected.status == MeterReading.Status.REJECTED

        csv_data = (
            "account_number,meter_serial_number,billing_period,reading_date,current_reading\n"
            f"{account.account_number},{meter.serial_number},2026-02,2026-02-12,22.000\n"
        )
        batch = ReadingImportService.preview_import(csv_data, "reimport.csv", supervisor)
        assert batch.valid_rows_count == 1
        created = ReadingImportService.confirm_import(batch, supervisor)
        assert len(created) == 1
        assert created[0].consumption == Decimal("12.000")


@pytest.mark.django_db
class TestActiveAccountEnforcement:
    @pytest.mark.parametrize(
        "acct_status",
        [
            WaterAccount.Status.PENDING,
            WaterAccount.Status.DISCONNECTED,
            WaterAccount.Status.CLOSED,
        ],
    )
    def test_mobile_and_csv_reject_non_active_accounts(self, acct_status):
        classification = AccountClassificationFactory()
        _setup_tariff(classification)
        account = WaterAccountFactory(classification=classification, status=acct_status)
        meter = MeterFactory(account=account, initial_reading=Decimal("10.000"))
        plumber = PlumberUserFactory()
        supervisor = SupervisorUserFactory()
        _assign(plumber, account, meter, "2026-02")

        with pytest.raises(ValidationError, match=acct_status):
            ReadingSubmissionService.submit_reading(
                ReadingSubmissionInput(
                    submitting_user=plumber,
                    account_number=account.account_number,
                    meter_serial_number=meter.serial_number,
                    billing_period="2026-02",
                    reading_date=date(2026, 2, 10),
                    current_reading=Decimal("20.000"),
                    client_submission_id=uuid.uuid4(),
                )
            )

        csv_data = (
            "account_number,meter_serial_number,billing_period,reading_date,current_reading\n"
            f"{account.account_number},{meter.serial_number},2026-02,2026-02-10,20.000\n"
        )
        batch = ReadingImportService.preview_import(csv_data, "inactive_acct.csv", supervisor)
        assert batch.valid_rows_count == 0
        assert batch.error_rows_count == 1
        assert acct_status in batch.rows.first().error_message


@pytest.mark.django_db
class TestCleanRejectionReasonHistory:
    def test_history_returns_rejection_reason_strictly_when_rejected(self):
        account = WaterAccountFactory(status=WaterAccount.Status.ACTIVE)
        meter = MeterFactory(account=account, initial_reading=Decimal("10.000"))
        plumber = PlumberUserFactory()
        supervisor = SupervisorUserFactory()

        held = MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 10),
            current_reading=Decimal("80.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("70.000"),
            is_abnormal=True,
            submitting_user=plumber,
            status=MeterReading.Status.PENDING,
        )
        ReadingReviewService.hold_reading(held, supervisor, reason="Internal hold note")
        assert held.rejection_reason == ""

        ReadingReviewService.approve_reading(held, supervisor, notes="Verified leak")
        assert held.rejection_reason == ""

        # Even if a legacy row had text in rejection_reason while approved, history masks it
        MeterReading.objects.filter(pk=held.pk).update(rejection_reason="Legacy note")

        client = _auth_client(plumber)
        resp = client.get(reverse("plumber-reading-detail", kwargs={"reading_id": held.pk}))
        assert resp.status_code == status.HTTP_200_OK
        assert resp.json()["rejection_reason"] == ""


@pytest.mark.django_db
class TestEnumerationProtectionAndConcurrency:
    def test_non_admin_plumber_gets_403_before_account_or_meter_existence(self):
        plumber = PlumberUserFactory()
        with pytest.raises(PermissionDenied):
            ReadingSubmissionService.submit_reading(
                ReadingSubmissionInput(
                    submitting_user=plumber,
                    account_number="ACC-DOES-NOT-EXIST",
                    meter_serial_number="MTR-DOES-NOT-EXIST",
                    billing_period="2026-02",
                    reading_date=date(2026, 2, 10),
                    current_reading=Decimal("20.000"),
                    client_submission_id=uuid.uuid4(),
                )
            )

    def test_concurrent_duplicate_account_period_returns_400_not_500(self):
        classification = AccountClassificationFactory()
        _setup_tariff(classification)
        account = WaterAccountFactory(
            classification=classification, status=WaterAccount.Status.ACTIVE
        )
        meter = MeterFactory(account=account, initial_reading=Decimal("10.000"))
        admin = AdministratorUserFactory()

        def simulate_race(reading, submitting_user, client_submission_id=None):
            # Another concurrent request won the active slot
            MeterReadingFactory(
                account=account,
                meter=meter,
                billing_period="2026-02",
                reading_date=date(2026, 2, 10),
                current_reading=Decimal("20.000"),
                previous_reading=Decimal("10.000"),
                consumption=Decimal("10.000"),
                status=MeterReading.Status.PENDING,
            )
            raise IntegrityError("UNIQUE constraint failed")

        with patch.object(
            ReadingSubmissionService, "_persist_pending_reading", side_effect=simulate_race
        ):
            with pytest.raises(ValidationError) as exc_info:
                ReadingSubmissionService.submit_reading(
                    ReadingSubmissionInput(
                        submitting_user=admin,
                        account_number=account.account_number,
                        meter_serial_number=meter.serial_number,
                        billing_period="2026-02",
                        reading_date=date(2026, 2, 10),
                        current_reading=Decimal("25.000"),
                        client_submission_id=uuid.uuid4(),
                    )
                )
        assert "billing_period" in exc_info.value.message_dict


@pytest.mark.django_db
class TestCsvImportHardening:
    def test_preview_checks_file_size_before_reading_bytes(self):
        supervisor = SupervisorUserFactory()

        class OversizedStream:
            size = 10 * 1024 * 1024

            def read(self, *args, **kwargs):
                raise AssertionError("read() must not be called when file.size exceeds limit")

        with pytest.raises(ValidationError, match="exceeds limit"):
            ReadingImportService.preview_import(OversizedStream(), "big.csv", supervisor)

    def test_preview_validates_field_lengths_and_decimal_precision(self):
        supervisor = SupervisorUserFactory()
        long_acct = "A" * 60
        long_meter = "M" * 60
        csv_data = (
            "account_number,meter_serial_number,billing_period,reading_date,current_reading\n"
            f"{long_acct},{long_meter},2026-02,2026-02-10,12.3456\n"
        )
        batch = ReadingImportService.preview_import(csv_data, "bad_fields.csv", supervisor)
        assert batch.error_rows_count == 1
        row = batch.rows.first()
        assert row.status == ReadingImportRow.Status.INVALID
        assert "maximum length" in row.error_message
        assert "decimal places" in row.error_message

    def test_confirm_re_verifies_meter_active_and_prior_baseline(self):
        account = WaterAccountFactory(status=WaterAccount.Status.ACTIVE)
        meter = MeterFactory(account=account, initial_reading=Decimal("10.000"))
        supervisor = SupervisorUserFactory()

        csv_data = (
            "account_number,meter_serial_number,billing_period,reading_date,current_reading\n"
            f"{account.account_number},{meter.serial_number},2026-02,2026-02-10,25.000\n"
        )
        batch = ReadingImportService.preview_import(csv_data, "confirm_check.csv", supervisor)
        assert batch.valid_rows_count == 1

        # Deactivate meter between preview and confirmation
        Meter.objects.filter(pk=meter.pk).update(is_active=False)
        with pytest.raises(ValidationError, match="inactive"):
            ReadingImportService.confirm_import(batch, supervisor)

        # Reactivate meter, then add a prior approved reading higher than 25.000
        Meter.objects.filter(pk=meter.pk).update(is_active=True)
        MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("30.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("20.000"),
            status=MeterReading.Status.APPROVED,
        )
        with pytest.raises(ValidationError, match="cannot be less than"):
            ReadingImportService.confirm_import(batch, supervisor)
