"""Regression tests for Issue #50: assigned-stop enforcement and meter condition.

Dedicated coverage for the Issue #47 acceptance criteria that previously only
had backward-compat fixture patching:

- 403 authorization boundaries (other reader, unassigned, completed/cancelled
  assignment, inactive stop, wrong billing period)
- ``meter_condition`` validation, defaulting, and persistence
- idempotency: same-payload replay and condition-change conflict
- worklist exposure of the stored condition
- import-created readings keep ``route_stop=None`` / ``meter_condition='normal'``
- review/billing neutrality: condition never drives abnormal or billability
"""

import io
import uuid
from datetime import date
from decimal import Decimal

import pytest
from django.conf import settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.billing.models import MeterReading, RouteAssignment
from apps.billing.services import ReadingImportService, ReadingReviewService
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    AdministratorUserFactory,
    MeterFactory,
    PlumberUserFactory,
    RouteAssignmentFactory,
    RouteFactory,
    RouteStopFactory,
    SupervisorUserFactory,
    TariffBracketFactory,
    TariffFactory,
    WaterAccountFactory,
)


def _auth_client_for(username):
    client = APIClient()
    token_resp = client.post(
        reverse("token-obtain-pair"),
        {"username": username, "password": "testpass123"},
        format="json",
    )
    assert token_resp.status_code == status.HTTP_200_OK
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token_resp.json()['access']}")
    return client


def _payload(account, meter, period="2026-01", current="25.000", **overrides):
    payload = {
        "account_number": account.account_number,
        "meter_serial_number": meter.serial_number,
        "billing_period": period,
        "reading_date": f"{period}-15",
        "current_reading": str(current),
        "client_submission_id": str(uuid.uuid4()),
    }
    payload.update(overrides)
    return payload


def _serve(reader, account, meter, periods):
    """Create an active route + stop assigned to reader for the given periods."""
    route = RouteFactory()
    stop = RouteStopFactory(route=route, account=account, meter=meter, sequence=1)
    for period in periods:
        RouteAssignmentFactory(route=route, reader=reader, billing_period=period)
    return route, stop


@pytest.fixture
def plumber():
    return PlumberUserFactory(username="plumber_cond")


@pytest.fixture
def other_plumber():
    return PlumberUserFactory(username="plumber_other_cond")


@pytest.fixture
def plumber_client(plumber):
    return _auth_client_for("plumber_cond")


@pytest.fixture
def other_plumber_client(other_plumber):
    return _auth_client_for("plumber_other_cond")


@pytest.fixture
def admin_client(db):
    AdministratorUserFactory(username="admin_cond")
    return _auth_client_for("admin_cond")


@pytest.fixture
def billing_setup(db, plumber):
    """Classification, progressive tariff, account/meter, and active 2026 assignment."""
    classification = AccountClassificationFactory(name="Residential Condition")
    tariff = TariffFactory(
        classification=classification,
        name="Residential 2026 Condition",
        base_charge=Decimal("50.00"),
        effective_date=date(2026, 1, 1),
        end_date=None,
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
    account = WaterAccountFactory(
        account_number="ACC-COND-001",
        classification=classification,
        status="active",
    )
    meter = MeterFactory(
        serial_number="MTR-COND-001",
        account=account,
        initial_reading=Decimal("10.000"),
        is_active=True,
    )
    route, stop = _serve(plumber, account, meter, [f"2026-{m:02d}" for m in range(1, 13)])
    return {
        "classification": classification,
        "tariff": tariff,
        "account": account,
        "meter": meter,
        "route": route,
        "stop": stop,
    }


@pytest.mark.django_db
class TestAssignedStopEnforcement:
    def test_active_assignment_persists_route_stop_and_condition(
        self, plumber_client, billing_setup, plumber
    ):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        stop = billing_setup["stop"]

        resp = plumber_client.post(
            reverse("plumber-submission"),
            _payload(account, meter, meter_condition="damaged"),
            format="json",
        )

        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()
        assert data["route_stop_id"] == stop.pk
        assert data["meter_condition"] == "damaged"
        assert data["status"] == "pending"
        assert data["idempotent_replay"] is False
        assert Decimal(data["consumption"]) == Decimal("15.000")

        reading = MeterReading.objects.get(pk=data["reading_id"])
        assert reading.route_stop_id == stop.pk
        assert reading.meter_condition == MeterReading.MeterCondition.DAMAGED
        assert reading.submitting_user == plumber

    def test_omitted_condition_defaults_to_normal(self, plumber_client, billing_setup):
        resp = plumber_client.post(
            reverse("plumber-submission"),
            _payload(billing_setup["account"], billing_setup["meter"]),
            format="json",
        )

        assert resp.status_code == status.HTTP_201_CREATED
        assert resp.json()["meter_condition"] == "normal"
        reading = MeterReading.objects.get(pk=resp.json()["reading_id"])
        assert reading.meter_condition == MeterReading.MeterCondition.NORMAL

    @pytest.mark.parametrize("bad_condition", ["moldy", "", "Normal"])
    def test_invalid_condition_rejected(self, plumber_client, billing_setup, bad_condition):
        """API contract is lowercase-only: even 'Normal' is rejected by the ChoiceField."""
        resp = plumber_client.post(
            reverse("plumber-submission"),
            _payload(
                billing_setup["account"],
                billing_setup["meter"],
                meter_condition=bad_condition,
            ),
            format="json",
        )

        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert "meter_condition" in resp.json()
        assert MeterReading.objects.count() == 0

    def test_other_reader_cannot_submit_plumbers_stop(self, other_plumber_client, billing_setup):
        resp = other_plumber_client.post(
            reverse("plumber-submission"),
            _payload(billing_setup["account"], billing_setup["meter"]),
            format="json",
        )

        assert resp.status_code == status.HTTP_403_FORBIDDEN
        assert "detail" in resp.json()
        assert MeterReading.objects.count() == 0

    def test_unassigned_account_rejected(self, plumber_client):
        account = WaterAccountFactory(account_number="ACC-COND-999", status="active")
        meter = MeterFactory(serial_number="MTR-COND-999", account=account, is_active=True)

        resp = plumber_client.post(
            reverse("plumber-submission"), _payload(account, meter), format="json"
        )

        assert resp.status_code == status.HTTP_403_FORBIDDEN
        assert "detail" in resp.json()
        assert MeterReading.objects.count() == 0

    @pytest.mark.parametrize(
        "assignment_status",
        [RouteAssignment.Status.COMPLETED, RouteAssignment.Status.CANCELLED],
    )
    def test_non_active_assignment_rejected(
        self, plumber_client, billing_setup, assignment_status
    ):
        RouteAssignment.objects.filter(route=billing_setup["route"]).update(
            status=assignment_status
        )

        resp = plumber_client.post(
            reverse("plumber-submission"),
            _payload(billing_setup["account"], billing_setup["meter"]),
            format="json",
        )

        assert resp.status_code == status.HTTP_403_FORBIDDEN
        assert "detail" in resp.json()
        assert MeterReading.objects.count() == 0

    def test_inactive_stop_rejected(self, plumber_client, billing_setup):
        stop = billing_setup["stop"]
        stop.is_active = False
        stop.save()

        resp = plumber_client.post(
            reverse("plumber-submission"),
            _payload(billing_setup["account"], billing_setup["meter"]),
            format="json",
        )

        assert resp.status_code == status.HTTP_403_FORBIDDEN
        assert "detail" in resp.json()

    def test_wrong_billing_period_rejected(self, plumber_client, plumber):
        account = WaterAccountFactory(account_number="ACC-COND-777", status="active")
        meter = MeterFactory(serial_number="MTR-COND-777", account=account, is_active=True)
        _serve(plumber, account, meter, ["2026-02"])

        resp = plumber_client.post(
            reverse("plumber-submission"),
            _payload(account, meter, period="2026-01"),
            format="json",
        )

        assert resp.status_code == status.HTTP_403_FORBIDDEN
        assert "detail" in resp.json()

    def test_admin_without_matching_stop_submits_with_null_route_stop(
        self, admin_client, billing_setup
    ):
        resp = admin_client.post(
            reverse("plumber-submission"),
            _payload(billing_setup["account"], billing_setup["meter"]),
            format="json",
        )

        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()
        assert data["route_stop_id"] is None
        assert data["meter_condition"] == "normal"
        reading = MeterReading.objects.get(pk=data["reading_id"])
        assert reading.route_stop is None


@pytest.mark.django_db
class TestConditionIdempotency:
    def test_same_payload_replay_returns_200(self, plumber_client, billing_setup):
        payload = _payload(
            billing_setup["account"], billing_setup["meter"], meter_condition="leaking"
        )

        first = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert first.status_code == status.HTTP_201_CREATED

        second = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert second.status_code == status.HTTP_200_OK
        assert second.get("Idempotent-Replay") == "true"
        assert second.json()["reading_id"] == first.json()["reading_id"]
        assert second.json()["meter_condition"] == "leaking"
        assert MeterReading.objects.count() == 1

    def test_changed_condition_same_uuid_conflicts(self, plumber_client, billing_setup):
        payload = _payload(billing_setup["account"], billing_setup["meter"])

        first = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert first.status_code == status.HTTP_201_CREATED

        conflict = {**payload, "meter_condition": "damaged"}
        second = plumber_client.post(reverse("plumber-submission"), conflict, format="json")
        assert second.status_code == status.HTTP_409_CONFLICT
        error_data = second.json()
        assert "client_submission_id" in error_data or "detail" in error_data

        reading = MeterReading.objects.get(pk=first.json()["reading_id"])
        assert reading.meter_condition == MeterReading.MeterCondition.NORMAL

    def test_revoked_assignment_same_payload_retry_still_replays(
        self, plumber_client, billing_setup
    ):
        """Replay pre-check runs before assignment enforcement, so timeout retries stay safe."""
        payload = _payload(billing_setup["account"], billing_setup["meter"])

        first = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert first.status_code == status.HTTP_201_CREATED

        RouteAssignment.objects.filter(route=billing_setup["route"]).update(
            status=RouteAssignment.Status.CANCELLED
        )
        second = plumber_client.post(reverse("plumber-submission"), payload, format="json")

        assert second.status_code == status.HTTP_200_OK
        assert second.get("Idempotent-Replay") == "true"
        assert second.json()["reading_id"] == first.json()["reading_id"]


@pytest.mark.django_db
class TestWorklistCondition:
    def test_worklist_exposes_submitted_condition_and_none_when_not_started(
        self, plumber_client, plumber, billing_setup
    ):
        route = RouteFactory(name="Condition WL Route")
        account_a = WaterAccountFactory(
            account_number="ACC-WLC-101",
            classification=billing_setup["classification"],
            status="active",
        )
        stop_a = RouteStopFactory(
            route=route,
            account=account_a,
            meter=MeterFactory(account=account_a, serial_number="MTR-WLC-101"),
            sequence=1,
        )
        account_b = WaterAccountFactory(
            account_number="ACC-WLC-102",
            classification=billing_setup["classification"],
            status="active",
        )
        RouteStopFactory(
            route=route,
            account=account_b,
            meter=MeterFactory(account=account_b, serial_number="MTR-WLC-102"),
            sequence=2,
        )
        RouteAssignmentFactory(route=route, reader=plumber, billing_period="2026-01")

        submit = plumber_client.post(
            reverse("plumber-submission"),
            _payload(stop_a.account, stop_a.meter, meter_condition="damaged"),
            format="json",
        )
        assert submit.status_code == status.HTTP_201_CREATED

        data = plumber_client.get(reverse("plumber-worklist")).json()
        entry = next(e for e in data if e["route_name"] == "Condition WL Route")
        by_account = {s["account_number"]: s for s in entry["stops"]}
        assert by_account["ACC-WLC-101"]["reading_state"] == "pending"
        assert by_account["ACC-WLC-101"]["meter_condition"] == "damaged"
        assert by_account["ACC-WLC-102"]["reading_state"] == "not_started"
        assert by_account["ACC-WLC-102"]["meter_condition"] is None


@pytest.mark.django_db
class TestImportConditionDefaults:
    def test_confirmed_import_readings_default_to_normal_without_route_stop(self, db):
        supervisor = SupervisorUserFactory(username="supervisor_cond")
        account = WaterAccountFactory(account_number="ACC-IMP-001", status="active")
        meter = MeterFactory(
            serial_number="MTR-IMP-001",
            account=account,
            initial_reading=Decimal("10.000"),
        )
        row = f"{account.account_number},{meter.serial_number},2026-01,2026-01-15,25.000,\n"
        csv_bytes = (
            b"account_number,meter_serial_number,billing_period,"
            b"reading_date,current_reading,remarks\n" + row.encode()
        )

        batch = ReadingImportService.preview_import(
            io.BytesIO(csv_bytes), "condition.csv", supervisor
        )
        readings = ReadingImportService.confirm_import(batch, supervisor)

        (reading,) = readings
        assert reading.route_stop is None
        assert reading.meter_condition == MeterReading.MeterCondition.NORMAL


@pytest.mark.django_db
class TestConditionReviewAndBillingNeutrality:
    def test_damaged_condition_does_not_drive_abnormality_or_billability(
        self, plumber_client, billing_setup
    ):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        threshold = Decimal(str(getattr(settings, "ABNORMAL_CONSUMPTION_THRESHOLD", 50.0)))
        current = meter.initial_reading + threshold + Decimal("40.000")

        resp = plumber_client.post(
            reverse("plumber-submission"),
            _payload(account, meter, current=current, meter_condition="damaged"),
            format="json",
        )

        assert resp.status_code == status.HTTP_201_CREATED
        assert resp.json()["is_abnormal"] is True
        assert resp.json()["status"] == "pending"

        reading = MeterReading.objects.get(pk=resp.json()["reading_id"])
        supervisor = SupervisorUserFactory(username="supervisor_cond_review")
        ReadingReviewService.approve_reading(
            reading=reading, supervisor=supervisor, notes="Damaged meter verified"
        )

        reading.refresh_from_db()
        assert reading.status == MeterReading.Status.APPROVED
        assert reading.is_billable is True
        assert reading.meter_condition == MeterReading.MeterCondition.DAMAGED
        assert reading.route_stop_id == billing_setup["stop"].pk

    def test_damaged_condition_with_low_consumption_is_not_abnormal(
        self, plumber_client, billing_setup
    ):
        resp = plumber_client.post(
            reverse("plumber-submission"),
            _payload(
                billing_setup["account"],
                billing_setup["meter"],
                period="2026-02",
                current="20.000",
                meter_condition="damaged",
            ),
            format="json",
        )

        assert resp.status_code == status.HTTP_201_CREATED
        assert resp.json()["is_abnormal"] is False
        assert resp.json()["meter_condition"] == "damaged"
