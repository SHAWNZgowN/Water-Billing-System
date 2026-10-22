"""Worklist API tests for Issue #46.

Plumber route worklist: list/detail of the authenticated reader's active
assignments with ordered active stops, progress totals, and per-stop
current-period reading state.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.billing.models import MeterReading, RouteAssignment
from apps.billing.tests.factories import (
    AdministratorUserFactory,
    CashierUserFactory,
    MeterFactory,
    MeterReadingFactory,
    PlumberUserFactory,
    RouteAssignmentFactory,
    RouteFactory,
    RouteStopFactory,
    SupervisorUserFactory,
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


@pytest.fixture
def reader():
    return PlumberUserFactory(username="reader_wl")


@pytest.fixture
def reader_client(reader):
    return _auth_client_for("reader_wl")


@pytest.fixture
def other_reader():
    return PlumberUserFactory(username="other_wl")


@pytest.fixture
def admin_client(db):
    AdministratorUserFactory(username="admin_wl")
    return _auth_client_for("admin_wl")


def _make_stop(route, sequence, account_number=None, serial=None, **overrides):
    account_kwargs = {}
    if account_number:
        account_kwargs["account_number"] = account_number
    account = WaterAccountFactory(status="active", **account_kwargs)
    meter_kwargs = {"account": account}
    if serial:
        meter_kwargs["serial_number"] = serial
    meter = MeterFactory(**meter_kwargs)
    return RouteStopFactory(route=route, account=account, meter=meter, sequence=sequence)


@pytest.mark.django_db
class TestWorklistAuthentication:
    def test_anonymous_list_returns_401(self, db):
        resp = APIClient().get(reverse("plumber-worklist"))
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED
        assert resp["WWW-Authenticate"].startswith("Bearer")

    def test_anonymous_detail_returns_401(self, db):
        resp = APIClient().get(reverse("plumber-worklist-detail", kwargs={"assignment_id": 1}))
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED

    def test_malformed_access_token_returns_documented_401_shape(self, db):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer not-a-jwt")
        resp = client.get(reverse("plumber-worklist"))
        assert resp.status_code == status.HTTP_401_UNAUTHORIZED
        data = resp.json()
        assert data["code"] == "token_not_valid"
        assert data["messages"][0]["token_class"] == "AccessToken"

    def test_cashier_forbidden(self, db):
        CashierUserFactory(username="cashier_wl")
        client = _auth_client_for("cashier_wl")
        assert client.get(reverse("plumber-worklist")).status_code == status.HTTP_403_FORBIDDEN

    def test_supervisor_forbidden(self, db):
        SupervisorUserFactory(username="sup_wl")
        client = _auth_client_for("sup_wl")
        assert client.get(reverse("plumber-worklist")).status_code == status.HTTP_403_FORBIDDEN

    def test_cashier_and_supervisor_forbidden_on_detail(self, db, reader):
        route = RouteFactory(name="Role Route")
        _make_stop(route, 1)
        assignment = RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")
        url = reverse("plumber-worklist-detail", kwargs={"assignment_id": assignment.pk})

        CashierUserFactory(username="cashier_detail")
        SupervisorUserFactory(username="sup_detail")
        assert _auth_client_for("cashier_detail").get(url).status_code == status.HTTP_403_FORBIDDEN
        assert _auth_client_for("sup_detail").get(url).status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
class TestWorklistListing:
    def test_empty_worklist_returns_empty_list(self, reader_client):
        resp = reader_client.get(reverse("plumber-worklist"))
        assert resp.status_code == status.HTTP_200_OK
        assert resp.json() == []

    def test_lists_only_own_active_assignments(self, reader_client, reader, other_reader):
        route_own = RouteFactory(name="Own Route")
        _make_stop(route_own, 1)
        RouteAssignmentFactory(route=route_own, reader=reader, billing_period="2026-01")
        route_other = RouteFactory(name="Other Route")
        _make_stop(route_other, 1)
        RouteAssignmentFactory(route=route_other, reader=other_reader, billing_period="2026-01")

        resp = reader_client.get(reverse("plumber-worklist"))
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert len(data) == 1
        assert data[0]["route_name"] == "Own Route"

    def test_completed_and_cancelled_assignments_excluded(self, reader_client, reader):
        route_a = RouteFactory(name="Active R")
        _make_stop(route_a, 1)
        RouteAssignmentFactory(route=route_a, reader=reader, billing_period="2026-01")
        route_c = RouteFactory(name="Done R")
        _make_stop(route_c, 1)
        RouteAssignmentFactory(
            route=route_c,
            reader=reader,
            billing_period="2026-01",
            status=RouteAssignment.Status.COMPLETED,
        )
        route_x = RouteFactory(name="Cancelled R")
        _make_stop(route_x, 1)
        RouteAssignmentFactory(
            route=route_x,
            reader=reader,
            billing_period="2026-01",
            status=RouteAssignment.Status.CANCELLED,
        )

        data = reader_client.get(reverse("plumber-worklist")).json()
        assert [a["route_name"] for a in data] == ["Active R"]

    def test_billing_period_filter(self, reader_client, reader):
        for period, name in (("2026-01", "Jan Route"), ("2026-02", "Feb Route")):
            route = RouteFactory(name=name)
            _make_stop(route, 1)
            RouteAssignmentFactory(route=route, reader=reader, billing_period=period)

        resp = reader_client.get(reverse("plumber-worklist") + "?billing_period=2026-02")
        assert resp.status_code == status.HTTP_200_OK
        assert [a["route_name"] for a in resp.json()] == ["Feb Route"]

    def test_invalid_billing_period_rejected(self, reader_client):
        resp = reader_client.get(reverse("plumber-worklist") + "?billing_period=2026-13")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_assignment_payload_shape(self, reader_client, reader):
        route = RouteFactory(name="Shape Route")
        stop = _make_stop(route, 1, account_number="ACC-WL-001", serial="SN-WL-001")
        RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")

        (entry,) = reader_client.get(reverse("plumber-worklist")).json()
        assert entry["billing_period"] == "2026-01"
        assert entry["status"] == "active"
        assert entry["route_id"] == route.pk
        assert entry["route_name"] == "Shape Route"
        assert entry["route_code"] == route.code
        assert entry["total_stops"] == 1
        assert entry["completed_stops"] == 0
        assert entry["remaining_stops"] == 1
        (stop_data,) = entry["stops"]
        assert stop_data["account_number"] == "ACC-WL-001"
        assert stop_data["meter_serial_number"] == "SN-WL-001"
        assert stop_data["sequence"] == 1
        assert stop_data["customer_name"]
        assert stop_data["address"]
        assert stop_data["barangay"]
        assert stop_data["account_status"] == "active"
        assert stop_data["reading_state"] == "not_started"
        assert stop_data["reading_id"] is None
        assert stop_data["route_stop_id"] == stop.pk


@pytest.mark.django_db
class TestWorklistOrderingAndProgress:
    def test_stops_in_sequence_order(self, reader_client, reader):
        route = RouteFactory(name="Order Route")
        stop2 = _make_stop(route, 2, account_number="ACC-WL-102")
        stop1 = _make_stop(route, 1, account_number="ACC-WL-101")
        stop3 = _make_stop(route, 3, account_number="ACC-WL-103")
        RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")

        (entry,) = reader_client.get(reverse("plumber-worklist")).json()
        assert [s["account_number"] for s in entry["stops"]] == [
            "ACC-WL-101",
            "ACC-WL-102",
            "ACC-WL-103",
        ]
        assert [s["sequence"] for s in entry["stops"]] == [1, 2, 3]
        assert {stop1.pk, stop2.pk, stop3.pk} == {s["route_stop_id"] for s in entry["stops"]}

    def test_inactive_stops_excluded(self, reader_client, reader):
        route = RouteFactory(name="Active Only")
        active = _make_stop(route, 1, account_number="ACC-WL-201")
        inactive = _make_stop(route, 2, account_number="ACC-WL-202")
        inactive.is_active = False
        inactive.save()
        RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")

        (entry,) = reader_client.get(reverse("plumber-worklist")).json()
        assert entry["total_stops"] == 1
        assert [s["account_number"] for s in entry["stops"]] == ["ACC-WL-201"]
        assert active.pk == entry["stops"][0]["route_stop_id"]

    def test_progress_totals(self, reader_client, reader):
        route = RouteFactory(name="Progress Route")
        stop_done = _make_stop(route, 1, account_number="ACC-WL-301")
        _make_stop(route, 2, account_number="ACC-WL-302")
        RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")
        MeterReadingFactory(
            account=stop_done.account,
            meter=stop_done.meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("12.000"),
            previous_reading=Decimal("2.000"),
            consumption=Decimal("10.000"),
            submitting_user=reader,
            status=MeterReading.Status.PENDING,
        )

        (entry,) = reader_client.get(reverse("plumber-worklist")).json()
        assert entry["total_stops"] == 2
        assert entry["completed_stops"] == 1
        assert entry["remaining_stops"] == 1
        by_account = {s["account_number"]: s for s in entry["stops"]}
        assert by_account["ACC-WL-301"]["reading_state"] == "pending"
        assert by_account["ACC-WL-301"]["current_reading"] == "12.000"
        assert by_account["ACC-WL-301"]["consumption"] == "10.000"
        assert by_account["ACC-WL-301"]["reading_id"] is not None
        assert by_account["ACC-WL-302"]["reading_state"] == "not_started"


@pytest.mark.django_db
class TestWorklistReadingState:
    def test_all_reading_states_exposed(self, reader_client, reader):
        route = RouteFactory(name="States Route")
        states = [
            MeterReading.Status.PENDING,
            MeterReading.Status.HELD,
            MeterReading.Status.APPROVED,
            MeterReading.Status.REJECTED,
        ]
        for i, reading_status in enumerate(states, start=1):
            stop = _make_stop(route, i, account_number=f"ACC-WL-40{i}")
            kwargs = {}
            if reading_status == MeterReading.Status.REJECTED:
                kwargs["rejection_reason"] = "Blurry photo"
            MeterReadingFactory(
                account=stop.account,
                meter=stop.meter,
                billing_period="2026-01",
                reading_date=date(2026, 1, 15),
                current_reading=Decimal("15.000"),
                previous_reading=Decimal("5.000"),
                consumption=Decimal("10.000"),
                submitting_user=reader,
                status=reading_status,
                **kwargs,
            )
        RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")

        (entry,) = reader_client.get(reverse("plumber-worklist")).json()
        by_account = {s["account_number"]: s for s in entry["stops"]}
        assert by_account["ACC-WL-401"]["reading_state"] == "pending"
        assert by_account["ACC-WL-402"]["reading_state"] == "held"
        assert by_account["ACC-WL-403"]["reading_state"] == "approved"
        assert by_account["ACC-WL-404"]["reading_state"] == "rejected"
        for stop_data in by_account.values():
            assert stop_data["is_abnormal"] is False
            assert stop_data["has_image"] is False

    def test_previous_approved_reading_used(self, reader_client, reader):
        route = RouteFactory(name="Prev Route")
        stop = _make_stop(route, 1, account_number="ACC-WL-501")
        stop.meter.initial_reading = Decimal("7.000")
        stop.meter.save()
        MeterReadingFactory(
            account=stop.account,
            meter=stop.meter,
            billing_period="2025-12",
            reading_date=date(2025, 12, 15),
            current_reading=Decimal("20.000"),
            previous_reading=Decimal("7.000"),
            consumption=Decimal("13.000"),
            submitting_user=reader,
            status=MeterReading.Status.APPROVED,
        )
        RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")

        (entry,) = reader_client.get(reverse("plumber-worklist")).json()
        assert entry["stops"][0]["previous_reading"] == "20.000"

    def test_meter_initial_reading_fallback(self, reader_client, reader):
        route = RouteFactory(name="Fallback Route")
        stop = _make_stop(route, 1, account_number="ACC-WL-502")
        stop.meter.initial_reading = Decimal("3.500")
        stop.meter.save()
        RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")

        (entry,) = reader_client.get(reverse("plumber-worklist")).json()
        assert entry["stops"][0]["previous_reading"] == "3.500"

    def test_inactive_account_and_meter_explainable_not_writable(self, reader_client, reader):
        route = RouteFactory(name="Inactive Explain")
        closed_account = WaterAccountFactory(account_number="ACC-WL-601", status="closed")
        active_meter = MeterFactory(account=closed_account, serial_number="SN-WL-601")
        RouteStopFactory(route=route, account=closed_account, meter=active_meter, sequence=1)
        open_account = WaterAccountFactory(account_number="ACC-WL-602", status="active")
        # RouteStop.clean rejects inactive meters, so create the stop first then retire.
        stop2 = RouteStopFactory(
            route=route,
            account=open_account,
            meter=MeterFactory(account=open_account, serial_number="SN-WL-602"),
            sequence=2,
        )
        stop2.meter.is_active = False
        stop2.meter.save()
        stop2.meter.refresh_from_db()
        RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")

        (entry,) = reader_client.get(reverse("plumber-worklist")).json()
        by_account = {s["account_number"]: s for s in entry["stops"]}
        assert by_account["ACC-WL-601"]["account_status"] == "closed"
        assert by_account["ACC-WL-601"]["is_writable"] is False
        assert by_account["ACC-WL-602"]["meter_is_active"] is False
        assert by_account["ACC-WL-602"]["is_writable"] is False

    def test_current_period_reading_is_not_writable(self, reader_client, reader):
        route = RouteFactory(name="Writable Route")
        pending_stop = _make_stop(route, 1, account_number="ACC-WL-611")
        rejected_stop = _make_stop(route, 2, account_number="ACC-WL-612")
        open_stop = _make_stop(route, 3, account_number="ACC-WL-613")
        RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")

        MeterReadingFactory(
            account=pending_stop.account,
            meter=pending_stop.meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("15.000"),
            previous_reading=Decimal("5.000"),
            consumption=Decimal("10.000"),
            submitting_user=reader,
            status=MeterReading.Status.PENDING,
        )
        MeterReadingFactory(
            account=rejected_stop.account,
            meter=rejected_stop.meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 16),
            current_reading=Decimal("16.000"),
            previous_reading=Decimal("6.000"),
            consumption=Decimal("10.000"),
            submitting_user=reader,
            status=MeterReading.Status.REJECTED,
            rejection_reason="Wrong meter",
        )

        (entry,) = reader_client.get(reverse("plumber-worklist")).json()
        by_account = {s["account_number"]: s for s in entry["stops"]}
        assert by_account["ACC-WL-611"]["reading_state"] == "pending"
        assert by_account["ACC-WL-611"]["is_writable"] is False
        assert by_account["ACC-WL-612"]["reading_state"] == "rejected"
        assert by_account["ACC-WL-612"]["is_writable"] is False
        assert by_account["ACC-WL-613"]["reading_state"] == "not_started"
        assert by_account["ACC-WL-613"]["is_writable"] is True
        assert open_stop.pk == by_account["ACC-WL-613"]["route_stop_id"]


@pytest.mark.django_db
class TestWorklistIsolation:
    def test_cannot_retrieve_other_reader_assignment(self, reader_client, reader, other_reader):
        route = RouteFactory(name="Private Route")
        _make_stop(route, 1)
        foreign = RouteAssignmentFactory(
            route=route, reader=other_reader, billing_period="2026-01"
        )
        url = reverse("plumber-worklist-detail", kwargs={"assignment_id": foreign.pk})
        assert reader_client.get(url).status_code == status.HTTP_404_NOT_FOUND

    def test_detail_returns_ordered_stops(self, reader_client, reader):
        route = RouteFactory(name="Detail Route")
        _make_stop(route, 2, account_number="ACC-WL-702")
        _make_stop(route, 1, account_number="ACC-WL-701")
        assignment = RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")
        url = reverse("plumber-worklist-detail", kwargs={"assignment_id": assignment.pk})
        resp = reader_client.get(url)
        assert resp.status_code == status.HTTP_200_OK
        assert [s["sequence"] for s in resp.json()["stops"]] == [1, 2]

    def test_other_period_does_not_leak(self, reader_client, reader, other_reader):
        route = RouteFactory(name="Leak Route")
        _make_stop(route, 1)
        RouteAssignmentFactory(route=route, reader=other_reader, billing_period="2026-02")
        resp = reader_client.get(reverse("plumber-worklist") + "?billing_period=2026-02")
        assert resp.status_code == status.HTTP_200_OK
        assert resp.json() == []

    def test_detail_period_guard_mismatch_is_404(self, reader_client, reader):
        route = RouteFactory(name="Guard Route")
        _make_stop(route, 1)
        assignment = RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")
        url = reverse("plumber-worklist-detail", kwargs={"assignment_id": assignment.pk})
        resp = reader_client.get(url + "?billing_period=2026-02")
        assert resp.status_code == status.HTTP_404_NOT_FOUND
        assert resp.json() == {"detail": "Not found."}

    def test_detail_invalid_period_is_400(self, reader_client, reader):
        route = RouteFactory(name="Guard Format Route")
        _make_stop(route, 1)
        assignment = RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")
        url = reverse("plumber-worklist-detail", kwargs={"assignment_id": assignment.pk})
        resp = reader_client.get(url + "?billing_period=2026-13")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_detail_completed_assignment_is_404_for_reader(self, reader_client, reader):
        route = RouteFactory(name="Completed Detail Route")
        _make_stop(route, 1)
        assignment = RouteAssignmentFactory(
            route=route,
            reader=reader,
            billing_period="2026-01",
            status=RouteAssignment.Status.COMPLETED,
        )
        url = reverse("plumber-worklist-detail", kwargs={"assignment_id": assignment.pk})
        assert reader_client.get(url).status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
class TestWorklistAdminVisibility:
    def test_admin_sees_assignments_and_detail(self, admin_client, reader, other_reader):
        route = RouteFactory(name="Support Route")
        _make_stop(route, 1)
        assignment = RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")
        route2 = RouteFactory(name="Support Route 2")
        _make_stop(route2, 1)
        RouteAssignmentFactory(route=route2, reader=other_reader, billing_period="2026-01")

        data = admin_client.get(reverse("plumber-worklist")).json()
        assert {a["route_name"] for a in data} == {"Support Route", "Support Route 2"}
        url = reverse("plumber-worklist-detail", kwargs={"assignment_id": assignment.pk})
        assert admin_client.get(url).status_code == status.HTTP_200_OK

    def test_admin_can_filter_by_reader(self, admin_client, reader, other_reader):
        for user, name in ((reader, "R1 Route"), (other_reader, "R2 Route")):
            route = RouteFactory(name=name)
            _make_stop(route, 1)
            RouteAssignmentFactory(route=route, reader=user, billing_period="2026-01")
        resp = admin_client.get(reverse("plumber-worklist") + f"?reader_id={reader.pk}")
        assert resp.status_code == status.HTTP_200_OK
        assert [a["route_name"] for a in resp.json()] == ["R1 Route"]

    def test_plumber_reader_filter_ignored(self, reader_client, reader, other_reader):
        route = RouteFactory(name="Mine Only")
        _make_stop(route, 1)
        RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")
        route2 = RouteFactory(name="Theirs")
        _make_stop(route2, 1)
        RouteAssignmentFactory(route=route2, reader=other_reader, billing_period="2026-01")
        resp = reader_client.get(reverse("plumber-worklist") + f"?reader_id={other_reader.pk}")
        assert resp.status_code == status.HTTP_200_OK
        assert [a["route_name"] for a in resp.json()] == ["Mine Only"]


@pytest.mark.django_db
class TestWorklistQueryEfficiency:
    def test_normal_route_avoids_per_stop_queries(self, reader_client, reader):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        route = RouteFactory(name="Efficient Route")
        stops = [_make_stop(route, i + 1) for i in range(5)]
        for stop in stops:
            MeterReadingFactory(
                account=stop.account,
                meter=stop.meter,
                billing_period="2025-12",
                reading_date=date(2025, 12, 15),
                current_reading=Decimal("10.000"),
                previous_reading=Decimal("0.000"),
                consumption=Decimal("10.000"),
                submitting_user=reader,
                status=MeterReading.Status.APPROVED,
            )
        RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")

        with CaptureQueriesContext(connection) as ctx:
            resp = reader_client.get(reverse("plumber-worklist"))
        assert resp.status_code == status.HTTP_200_OK
        assert len(resp.json()[0]["stops"]) == 5
        # 5 stops must not cost 5+ extra queries: budget covers auth,
        # assignments, stops prefetch, current + previous readings.
        assert len(ctx.captured_queries) <= 10


@pytest.mark.django_db
class TestWorklistRouteCode:
    def test_route_code_matches_model_code(self, reader_client, reader):
        route = RouteFactory(name="Coded Route", code="R-777")
        _make_stop(route, 1)
        RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")

        (entry,) = reader_client.get(reverse("plumber-worklist")).json()
        assert entry["route_code"] == "R-777"
        assert entry["route_code"] != entry["route_name"]
        assert entry["route_code"] == route.code

    def test_route_code_auto_generated_when_missing(self):
        from apps.billing.models import Route

        route = Route.objects.create(name="Auto Code Route")
        assert route.code
        assert route.code != route.name

    def test_duplicate_route_code_rejected(self):
        from django.core.exceptions import ValidationError

        from apps.billing.models import Route

        Route.objects.create(name="Code One", code="R-DUP")
        with pytest.raises(ValidationError):
            Route.objects.create(name="Code Two", code="R-DUP")


@pytest.mark.django_db
class TestWorklistAdminStatusFilter:
    def _make_assignment(self, reader, period, name, code, svc_status):
        route = RouteFactory(name=name, code=code)
        _make_stop(route, 1)
        return RouteAssignmentFactory(
            route=route, reader=reader, billing_period=period, status=svc_status
        )

    def test_admin_defaults_to_active_with_and_without_period(self, admin_client, reader):
        self._make_assignment(reader, "2026-01", "Bug2 Active", "R-B2A", "active")
        self._make_assignment(reader, "2026-01", "Bug2 Completed", "R-B2C", "completed")
        self._make_assignment(reader, "2026-01", "Bug2 Cancelled", "R-B2X", "cancelled")

        default_names = {
            a["route_name"] for a in admin_client.get(reverse("plumber-worklist")).json()
        }
        assert default_names == {"Bug2 Active"}

        period_names = {
            a["route_name"]
            for a in admin_client.get(
                reverse("plumber-worklist") + "?billing_period=2026-01"
            ).json()
        }
        assert period_names == {"Bug2 Active"}

    def test_admin_can_filter_by_status(self, admin_client, reader):
        self._make_assignment(reader, "2026-01", "Status Active", "R-SA", "active")
        self._make_assignment(reader, "2026-01", "Status Done", "R-SD", "completed")

        resp = admin_client.get(reverse("plumber-worklist") + "?status=completed")
        assert resp.status_code == status.HTTP_200_OK
        assert [a["route_name"] for a in resp.json()] == ["Status Done"]

        resp = admin_client.get(
            reverse("plumber-worklist") + "?billing_period=2026-01&status=completed"
        )
        assert [a["route_name"] for a in resp.json()] == ["Status Done"]

    def test_admin_invalid_status_rejected(self, admin_client):
        resp = admin_client.get(reverse("plumber-worklist") + "?status=bogus")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_admin_detail_allows_completed(self, admin_client, reader):
        assignment = self._make_assignment(reader, "2026-01", "Detail Done", "R-DD", "completed")
        url = reverse("plumber-worklist-detail", kwargs={"assignment_id": assignment.pk})
        assert admin_client.get(url).status_code == status.HTTP_200_OK

    def test_plumber_status_filter_ignored(self, reader_client, reader):
        route = RouteFactory(name="Plumber Active", code="R-PA")
        _make_stop(route, 1)
        RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")
        resp = reader_client.get(reverse("plumber-worklist") + "?status=completed")
        assert resp.status_code == status.HTTP_200_OK
        assert [a["route_name"] for a in resp.json()] == ["Plumber Active"]


@pytest.mark.django_db
class TestWorklistPreviousReadingBound:
    def test_future_approved_reading_not_used_as_previous(self, reader_client, reader):
        route = RouteFactory(name="Bound Route", code="R-BND")
        stop = _make_stop(route, 1, account_number="ACC-WL-901")
        stop.meter.initial_reading = Decimal("0.000")
        stop.meter.save()
        MeterReadingFactory(
            account=stop.account,
            meter=stop.meter,
            billing_period="2025-12",
            reading_date=date(2025, 12, 15),
            current_reading=Decimal("20.000"),
            previous_reading=Decimal("0.000"),
            consumption=Decimal("20.000"),
            submitting_user=reader,
            status=MeterReading.Status.APPROVED,
        )
        MeterReadingFactory(
            account=stop.account,
            meter=stop.meter,
            billing_period="2026-02",
            reading_date=date(2026, 2, 15),
            current_reading=Decimal("99.000"),
            previous_reading=Decimal("20.000"),
            consumption=Decimal("79.000"),
            submitting_user=reader,
            status=MeterReading.Status.APPROVED,
        )
        RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")

        (entry,) = reader_client.get(reverse("plumber-worklist")).json()
        assert entry["stops"][0]["previous_reading"] == "20.000"

    def test_latest_past_approved_wins(self, reader_client, reader):
        route = RouteFactory(name="Past Wins", code="R-PW")
        stop = _make_stop(route, 1, account_number="ACC-WL-902")
        for period, day, value in (
            ("2025-10", 15, "10.000"),
            ("2025-12", 15, "20.000"),
        ):
            MeterReadingFactory(
                account=stop.account,
                meter=stop.meter,
                billing_period=period,
                reading_date=date(2025, int(period.split("-")[1]), day),
                current_reading=Decimal(value),
                previous_reading=Decimal("0.000"),
                consumption=Decimal(value),
                submitting_user=reader,
                status=MeterReading.Status.APPROVED,
            )
        RouteAssignmentFactory(route=route, reader=reader, billing_period="2026-01")

        (entry,) = reader_client.get(reverse("plumber-worklist")).json()
        assert entry["stops"][0]["previous_reading"] == "20.000"
