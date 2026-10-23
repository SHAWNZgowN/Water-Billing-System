import io
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient

from apps.billing.models import (
    AuditLog,
    Bill,
    MeterReading,
)
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    AdministratorUserFactory,
    CashierUserFactory,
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


def _assign_reader(plumber, account, meter, periods):
    route = RouteFactory()
    RouteStopFactory(route=route, account=account, meter=meter, sequence=1)
    for period in periods:
        RouteAssignmentFactory(route=route, reader=plumber, billing_period=period)
    return route


@pytest.fixture
def plumber():
    return PlumberUserFactory(username="plumber_bob")


@pytest.fixture
def plumber_client(plumber):
    client = APIClient()
    token_resp = client.post(
        reverse("token-obtain-pair"),
        {"username": "plumber_bob", "password": "testpass123"},
        format="json",
    )
    assert token_resp.status_code == status.HTTP_200_OK
    access_token = token_resp.json()["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
    return client


@pytest.fixture
def admin_client():
    AdministratorUserFactory(username="admin_alice")
    client = APIClient()
    token_resp = client.post(
        reverse("token-obtain-pair"),
        {"username": "admin_alice", "password": "testpass123"},
        format="json",
    )
    assert token_resp.status_code == status.HTTP_200_OK
    access_token = token_resp.json()["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
    return client


@pytest.fixture
def billing_setup(db, plumber):
    """Sets up classification, tariff with progressive brackets, account, and meter."""
    classification = AccountClassificationFactory(name="Residential Standard")
    tariff = TariffFactory(
        classification=classification,
        name="Residential 2026-Q1",
        base_charge=Decimal("50.00"),
        effective_date=date(2026, 1, 1),
        end_date=None,
    )
    # Tier 1: 0 - 10 m3 @ 15.00
    TariffBracketFactory(
        tariff=tariff,
        tier_order=1,
        lower_bound=Decimal("0.000"),
        upper_bound=Decimal("10.000"),
        rate=Decimal("15.00"),
    )
    # Tier 2: 10+ m3 @ 25.00
    TariffBracketFactory(
        tariff=tariff,
        tier_order=2,
        lower_bound=Decimal("10.000"),
        upper_bound=None,
        rate=Decimal("25.00"),
    )

    account = WaterAccountFactory(
        account_number="ACC-2026-001",
        classification=classification,
    )
    meter = MeterFactory(
        serial_number="MTR-2026-001",
        account=account,
        initial_reading=Decimal("10.000"),
        is_active=True,
    )
    _assign_reader(plumber, account, meter, [f"2026-{m:02d}" for m in range(1, 13)])
    return {
        "classification": classification,
        "tariff": tariff,
        "account": account,
        "meter": meter,
    }


@pytest.mark.django_db
class TestPlumberMeterReadingSubmissionAPI:
    """Test suite for Issue #17: Plumber meter reading submission and server calculation API."""

    def test_authenticated_plumber_submits_valid_reading(
        self, plumber_client, billing_setup, plumber
    ):
        """Plumber submits a valid reading and receives server calculation preview."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        tariff = billing_setup["tariff"]
        sub_uuid = str(uuid.uuid4())

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "remarks": "Clean meter box",
            "client_submission_id": sub_uuid,
        }

        url = reverse("plumber-submission")
        response = plumber_client.post(url, payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()

        # Check returned identifiers and status
        assert "reading_id" in data
        reading_id = data["reading_id"]
        assert data["status"] == "pending"
        assert Decimal(data["previous_reading"]) == Decimal("10.000")
        assert Decimal(data["consumption"]) == Decimal("15.000")

        # Check tariff information and estimated amount
        # Base: 50.00, Tier 1 (10 m3 * 15.00), Tier 2 (5 m3 * 25.00) => Total: 325.00
        assert Decimal(data["estimated_amount"]) == Decimal("325.00")
        assert data.get("tariff", {}).get("id") == tariff.pk

        # Verify exactly one MeterReading created linked to submitting plumber
        reading = MeterReading.objects.get(pk=reading_id)
        assert reading.account == account
        assert reading.meter == meter
        assert reading.billing_period == "2026-01"
        assert reading.reading_date == date(2026, 1, 15)
        assert reading.current_reading == Decimal("25.000")
        assert reading.previous_reading == Decimal("10.000")
        assert reading.consumption == Decimal("15.000")
        assert reading.remarks == "Clean meter box"
        assert reading.submitting_user == plumber
        assert reading.status == MeterReading.Status.PENDING
        assert reading.batch is None

        # Verify NO Bill was created
        assert Bill.objects.count() == 0

    def test_meter_condition_is_returned_and_does_not_bypass_review(
        self, plumber_client, billing_setup
    ):
        """Meter Condition is persisted as observation while review remains pending."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "meter_condition": "leaking",
            "client_submission_id": str(uuid.uuid4()),
        }

        response = plumber_client.post(reverse("plumber-submission"), payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["meter_condition"] == "leaking"
        reading = MeterReading.objects.get(pk=response.json()["reading_id"])
        assert reading.meter_condition == "leaking"
        assert reading.status == MeterReading.Status.PENDING
        assert reading.is_billable is False

    def test_both_submission_and_readings_urls_work(self, plumber_client, billing_setup):
        """Both submission and readings endpoints accept plumber submissions."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]

        url_readings = reverse("plumber-readings")
        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-02",
            "reading_date": "2026-02-15",
            "current_reading": "20.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(url_readings, payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED

    def test_client_submission_uuid_aliases_accepted(self, plumber_client, billing_setup):
        """Accepts submission UUID via client_submission_id, uuid alias, or submission_uuid."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]

        # Case 1: client_submission_uuid
        payload1 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-03",
            "reading_date": "2026-03-15",
            "current_reading": "15.000",
            "client_submission_uuid": str(uuid.uuid4()),
        }
        resp1 = plumber_client.post(reverse("plumber-submission"), payload1, format="json")
        assert resp1.status_code == status.HTTP_201_CREATED

        # Case 2: submission_uuid
        payload2 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-04",
            "reading_date": "2026-04-15",
            "current_reading": "20.000",
            "submission_uuid": str(uuid.uuid4()),
        }
        resp2 = plumber_client.post(reverse("plumber-submission"), payload2, format="json")
        assert resp2.status_code == status.HTTP_201_CREATED

    def test_missing_client_submission_uuid_rejected(self, plumber_client, billing_setup):
        """Request without client submission UUID is rejected with field error."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "client_submission_id" in resp.json() or "submission_uuid" in resp.json()

    def test_invalid_client_submission_uuid_format_rejected(self, plumber_client, billing_setup):
        """Invalid UUID format string is rejected."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": "not-a-valid-uuid",
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "client_submission_id" in resp.json()

    def test_remarks_optional(self, plumber_client, billing_setup):
        """Remarks field is optional and defaults safely to empty string."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "20.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        reading_id = resp.json()["reading_id"]
        reading = MeterReading.objects.get(pk=reading_id)
        assert reading.remarks == ""

    def test_account_not_found_rejected(self, plumber_client, billing_setup):
        """Non-existent account number is rejected with field error."""
        meter = billing_setup["meter"]

        payload = {
            "account_number": "ACC-NONEXISTENT",
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "account_number" in resp.json()

    def test_meter_not_found_rejected(self, plumber_client, billing_setup):
        """Non-existent meter serial number is rejected with field error."""
        account = billing_setup["account"]

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": "MTR-UNKNOWN",
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "meter_serial_number" in resp.json()

    def test_meter_does_not_belong_to_account_rejected(self, plumber_client, billing_setup):
        """Meter belonging to a different account is rejected."""
        account = billing_setup["account"]
        other_account = WaterAccountFactory(account_number="ACC-OTHER-999")
        other_meter = MeterFactory(serial_number="MTR-OTHER-999", account=other_account)

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": other_meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "meter_serial_number" in resp.json()

    def test_inactive_meter_rejected(self, plumber_client, billing_setup):
        """Submissions on retired/inactive meters are rejected."""
        account = billing_setup["account"]
        inactive_meter = MeterFactory(
            serial_number="MTR-INACTIVE-01",
            account=account,
            is_active=False,
        )

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": inactive_meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "meter_serial_number" in resp.json()

    def test_malformed_billing_period_rejected(self, plumber_client, billing_setup):
        """Malformed billing periods (non-YYYY-MM format) are rejected."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]

        for invalid_period in ["2026-13", "2026/01", "2026-1", "Jan-2026", "invalid"]:
            payload = {
                "account_number": account.account_number,
                "meter_serial_number": meter.serial_number,
                "billing_period": invalid_period,
                "reading_date": "2026-01-15",
                "current_reading": "25.000",
                "client_submission_id": str(uuid.uuid4()),
            }
            resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
            assert resp.status_code == status.HTTP_400_BAD_REQUEST
            assert "billing_period" in resp.json()

    def test_future_reading_date_rejected(self, plumber_client, billing_setup):
        """Reading dates in the future are rejected."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        future_date = (date.today() + timedelta(days=2)).isoformat()

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": future_date,
            "current_reading": "25.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "reading_date" in resp.json()

    def test_negative_current_reading_rejected(self, plumber_client, billing_setup):
        """Negative current readings are rejected."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "-5.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "current_reading" in resp.json()

    def test_current_reading_with_more_than_three_decimal_places_rejected(
        self, plumber_client, billing_setup
    ):
        """The transport contract permits at most three fractional digits."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.0001",
            "client_submission_id": str(uuid.uuid4()),
        }

        response = plumber_client.post(reverse("plumber-submission"), payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "current_reading" in response.json()

    def test_reading_below_meter_initial_reading_rejected(self, plumber_client, billing_setup):
        """Current reading below meter initial reading is rejected."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]  # initial reading is 10.000

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "9.999",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "current_reading" in resp.json()

    def test_reading_below_previous_approved_reading_rejected(
        self, plumber_client, billing_setup, plumber
    ):
        """Current reading below the previous Approved reading is rejected."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]

        # Create previous approved reading
        MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("40.000"),
            status=MeterReading.Status.APPROVED,
        )

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-02",
            "reading_date": "2026-02-15",
            "current_reading": "39.500",  # Below 40.000
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "current_reading" in resp.json()

    def test_uses_latest_approved_reading_for_previous_reading(
        self, plumber_client, billing_setup
    ):
        """Uses latest Approved reading for consumption, ignoring Pending/Held/Rejected."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]

        # Approved reading in Jan
        MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("30.000"),
            status=MeterReading.Status.APPROVED,
        )
        # Pending reading in Feb (should NOT be used as previous reading for March)
        MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-02",
            reading_date=date(2026, 2, 15),
            current_reading=Decimal("45.000"),
            status=MeterReading.Status.PENDING,
        )

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-03",
            "reading_date": "2026-03-15",
            "current_reading": "50.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()
        assert Decimal(data["previous_reading"]) == Decimal("30.000")
        assert Decimal(data["consumption"]) == Decimal("20.000")

    def test_abnormal_consumption_flagged_and_remains_pending(self, plumber_client, billing_setup):
        """Consumption exceeding threshold is flagged is_abnormal=True but remains Pending."""
        threshold = Decimal(str(getattr(settings, "ABNORMAL_CONSUMPTION_THRESHOLD", 50.0)))
        account = billing_setup["account"]
        meter = billing_setup["meter"]  # initial reading is 10.000

        # Consumption = 100.000 - 10.000 = 90.000 > threshold (50.0)
        current = Decimal("10.000") + threshold + Decimal("40.000")

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": str(current),
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()
        assert data["is_abnormal"] is True
        assert data["status"] == "pending"

        reading_id = data["reading_id"]
        reading = MeterReading.objects.get(pk=reading_id)
        assert reading.is_abnormal is True
        assert reading.status == MeterReading.Status.PENDING

    def test_duplicate_account_and_period_rejected(self, plumber_client, billing_setup):
        """Duplicate submission for the same account and billing period is rejected."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]

        # First reading exists
        orig_reading = MeterReadingFactory(
            account=account,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("20.000"),
            status=MeterReading.Status.PENDING,
        )

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-16",
            "current_reading": "25.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "billing_period" in resp.json()

        # Verify original reading was not modified
        orig_reading.refresh_from_db()
        assert orig_reading.current_reading == Decimal("20.000")
        assert orig_reading.reading_date == date(2026, 1, 15)

    def test_missing_tariff_for_period_rejected(self, plumber_client, plumber):
        """Submission with no applicable tariff returns 400 with billing_period error.

        Closes #32 – testing gap identified during verification of #30.
        The service wraps TariffService.get_tariff_for_period and re-raises
        any ValidationError under the billing_period key (reading.py:543–550).
        """
        classification = AccountClassificationFactory(name="Unrated Class")
        account = WaterAccountFactory(
            account_number="ACC-NOTARIFF-001", classification=classification
        )
        meter = MeterFactory(serial_number="MTR-NOTARIFF-001", account=account, is_active=True)
        _assign_reader(plumber, account, meter, ["2026-01"])

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "20.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "billing_period" in resp.json()

    def test_administrator_can_submit_reading(self, admin_client, billing_setup):
        """Administrators are permitted to submit readings for operational support."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "20.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = admin_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED

    def test_cashier_and_clerk_forbidden(self, billing_setup):
        """Cashier and Billing Clerk are denied access with 403 Forbidden."""
        client = APIClient()
        CashierUserFactory(username="cashier_user")
        token_resp = client.post(
            reverse("token-obtain-pair"),
            {"username": "cashier_user", "password": "testpass123"},
            format="json",
        )
        access_token = token_resp.json()["access"]
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")

        payload = {
            "account_number": billing_setup["account"].account_number,
            "meter_serial_number": billing_setup["meter"].serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "20.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    def test_anonymous_denied(self, billing_setup):
        """Anonymous requests are denied with 401 Unauthorized."""
        client = APIClient()
        payload = {
            "account_number": billing_setup["account"].account_number,
            "meter_serial_number": billing_setup["meter"].serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "20.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code in [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN]

    def test_response_does_not_expose_sensitive_customer_fields(
        self, plumber_client, billing_setup
    ):
        """Response is sanitized: customer PII, account balance, credentials are not exposed."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "20.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()

        # Sensitive customer/account fields must NOT be exposed
        assert "password" not in data
        assert "balance" not in data
        assert "email" not in data
        assert "phone" not in data
        assert "address" not in data
        assert "customer" not in data

    def test_audit_log_created_for_submission(self, plumber_client, billing_setup, plumber):
        """Submission creates an audit log entry referencing the submitted reading and plumber."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = str(uuid.uuid4())

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "20.000",
            "client_submission_id": sub_uuid,
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        reading_id = resp.json()["reading_id"]

        audit = AuditLog.objects.filter(
            action="submit_reading",
            target_id=reading_id,
        ).first()
        assert audit is not None
        assert audit.actor == plumber

    def test_created_reading_visible_to_supervisor_workflow(self, plumber_client, billing_setup):
        """Created reading is visible in Pending queue and can be approved by supervisor."""
        from apps.billing.services import ReadingReviewService

        account = billing_setup["account"]
        meter = billing_setup["meter"]

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "20.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        reading_id = resp.json()["reading_id"]

        pending_readings = MeterReading.objects.pending()
        assert pending_readings.filter(pk=reading_id).exists()

        # Supervisor can disposition the reading
        supervisor = SupervisorUserFactory()
        reading = MeterReading.objects.get(pk=reading_id)
        approved = ReadingReviewService.approve_reading(reading=reading, supervisor=supervisor)
        assert approved.status == MeterReading.Status.APPROVED
        assert approved.reviewed_by == supervisor


def _image_bytes(content: bytes | None = None) -> bytes:
    """Deterministic PNG bytes so idempotent retries hash identically."""
    if content is None:
        buffer = io.BytesIO()
        Image.new("RGB", (100, 100), color="blue").save(buffer, format="PNG")
        content = buffer.getvalue()
    return content


def _image_upload(content: bytes) -> SimpleUploadedFile:
    return SimpleUploadedFile("meter.png", content, content_type="image/png")


def _image_submission_payload(billing_setup, sub_uuid: str, image_bytes: bytes | None) -> dict:
    account = billing_setup["account"]
    meter = billing_setup["meter"]
    payload = {
        "account_number": account.account_number,
        "meter_serial_number": meter.serial_number,
        "billing_period": "2026-06",
        "reading_date": "2026-06-15",
        "current_reading": "25.000",
        "client_submission_id": sub_uuid,
    }
    if image_bytes is not None:
        payload["meter_image"] = _image_upload(image_bytes)
    return payload


@pytest.mark.django_db
class TestSubmissionImageReference:
    """Issue #51: submission response references the permission-checked image endpoint."""

    @pytest.fixture(autouse=True)
    def _isolated_media_root(self, tmp_path, settings):
        """Keep images uploaded by these tests out of the repo ``media/`` directory."""
        settings.MEDIA_ROOT = tmp_path

    def test_with_image_returns_permission_checked_endpoint_not_storage_url(
        self, plumber_client, billing_setup
    ):
        payload = _image_submission_payload(billing_setup, str(uuid.uuid4()), _image_bytes())
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="multipart")
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()
        expected = reverse("plumber-reading-image", kwargs={"reading_id": data["reading_id"]})
        assert data["meter_image"] == expected
        assert "/media/" not in data["meter_image"]

    def test_reference_is_fetchable_through_image_endpoint(self, plumber_client, billing_setup):
        payload = _image_submission_payload(billing_setup, str(uuid.uuid4()), _image_bytes())
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="multipart")
        assert resp.status_code == status.HTTP_201_CREATED
        image_url = resp.json()["meter_image"]
        assert image_url
        image_resp = plumber_client.get(image_url)
        assert image_resp.status_code == status.HTTP_200_OK
        image_resp.close()

    def test_without_image_returns_null_reference(self, plumber_client, billing_setup):
        payload = _image_submission_payload(billing_setup, str(uuid.uuid4()), None)
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        assert resp.json()["meter_image"] is None

    def test_identical_idempotent_retry_returns_same_reference(
        self, plumber_client, billing_setup
    ):
        image_bytes = _image_bytes()
        sub_uuid = str(uuid.uuid4())
        payload = _image_submission_payload(billing_setup, sub_uuid, image_bytes)
        resp1 = plumber_client.post(reverse("plumber-submission"), payload, format="multipart")
        assert resp1.status_code == status.HTTP_201_CREATED

        retry_payload = _image_submission_payload(billing_setup, sub_uuid, image_bytes)
        resp2 = plumber_client.post(
            reverse("plumber-submission"), retry_payload, format="multipart"
        )
        assert resp2.status_code == status.HTTP_200_OK
        assert resp2.headers.get("Idempotent-Replay") == "true"
        assert resp2.json()["meter_image"] == resp1.json()["meter_image"]
