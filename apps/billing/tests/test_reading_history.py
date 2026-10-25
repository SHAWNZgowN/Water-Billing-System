"""Reading-history API tests for Issue #48.

Read-only history/detail of a Meter Reader's own submitted readings with
billing-period and review-status filters, ownership isolation, administrator
support visibility, secure image references, offline-safe retry contract
regression, and review/billing compatibility.
"""

import io
import uuid
from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import NoReverseMatch, reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient

from apps.billing.models import Bill, MeterReading, RouteStop
from apps.billing.services import BillingService, ReadingReviewService
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    AdministratorUserFactory,
    BillingClerkUserFactory,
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


def create_test_image(filename="history_proof.jpg"):
    buffer = io.BytesIO()
    Image.new("RGB", (100, 100), color="blue").save(buffer, format="JPEG")
    buffer.seek(0)
    return SimpleUploadedFile(filename, buffer.getvalue(), content_type="image/jpeg")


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


def _assign_reader(plumber, account, meter, periods):
    route = RouteFactory()
    RouteStopFactory(route=route, account=account, meter=meter, sequence=1)
    for period in periods:
        RouteAssignmentFactory(route=route, reader=plumber, billing_period=period)
    return route


@pytest.fixture
def reader():
    return PlumberUserFactory(username="reader_hist")


@pytest.fixture
def reader_client(reader):
    return _auth_client_for("reader_hist")


@pytest.fixture
def other_reader():
    return PlumberUserFactory(username="other_hist")


@pytest.fixture
def other_client(other_reader):
    return _auth_client_for("other_hist")


@pytest.fixture
def admin_client(db):
    AdministratorUserFactory(username="admin_hist")
    return _auth_client_for("admin_hist")


@pytest.fixture
def supervisor_client(db):
    SupervisorUserFactory(username="sup_hist_all")
    return _auth_client_for("sup_hist_all")


@pytest.fixture
def billing_setup(db, reader):
    """Tariff plus one assigned account/meter covering all 2026 periods."""
    classification = AccountClassificationFactory(name="Residential History")
    tariff = TariffFactory(
        classification=classification,
        name="Residential 2026-Q1",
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
    account = WaterAccountFactory(account_number="ACC-HIST-001", classification=classification)
    meter = MeterFactory(
        serial_number="MTR-HIST-001",
        account=account,
        initial_reading=Decimal("10.000"),
        is_active=True,
    )
    _assign_reader(reader, account, meter, [f"2026-{m:02d}" for m in range(1, 13)])
    return {"account": account, "meter": meter}


def _make_reading(owner, period="2026-01", reading_status="pending", **overrides):
    account = WaterAccountFactory(status="active")
    meter = MeterFactory(account=account)
    kwargs = {}
    if reading_status == MeterReading.Status.REJECTED:
        kwargs["rejection_reason"] = "Blurry photo"
    kwargs.update(overrides)
    return MeterReadingFactory(
        account=account,
        meter=meter,
        billing_period=period,
        reading_date=date(2026, 1, 15),
        current_reading=Decimal("15.000"),
        previous_reading=Decimal("5.000"),
        consumption=Decimal("10.000"),
        submitting_user=owner,
        status=reading_status,
        **kwargs,
    )


def _submit_payload(account, meter, period="2026-02", sub_uuid=None, **extra):
    payload = {
        "account_number": account.account_number,
        "meter_serial_number": meter.serial_number,
        "billing_period": period,
        "reading_date": f"{period}-15",
        "current_reading": "25.000",
        "client_submission_id": str(sub_uuid or uuid.uuid4()),
    }
    payload.update(extra)
    return payload


@pytest.mark.django_db
class TestReadingHistoryAuthentication:
    def test_anonymous_list_denied(self, db):
        resp = APIClient().get(reverse("plumber-readings"))
        assert resp.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)

    def test_anonymous_detail_denied(self, db):
        url = reverse("plumber-reading-detail", kwargs={"reading_id": 1})
        resp = APIClient().get(url)
        assert resp.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)

    def test_cashier_forbidden(self, db):
        CashierUserFactory(username="cashier_hist")
        client = _auth_client_for("cashier_hist")
        assert client.get(reverse("plumber-readings")).status_code == status.HTTP_403_FORBIDDEN

    def test_supervisor_can_read_history_for_support(self, db):
        SupervisorUserFactory(username="sup_hist")
        client = _auth_client_for("sup_hist")
        assert client.get(reverse("plumber-readings")).status_code == status.HTTP_200_OK

    def test_supervisor_cannot_submit_through_history_alias(self, db):
        SupervisorUserFactory(username="sup_hist_submit")
        client = _auth_client_for("sup_hist_submit")
        resp = client.post(reverse("plumber-readings"), {}, format="json")
        assert resp.status_code == status.HTTP_403_FORBIDDEN

    def test_detail_route_name_and_path(self, db):
        assert reverse("plumber-readings") == "/api/v1/plumber/readings/"
        assert (
            reverse("plumber-reading-detail", kwargs={"reading_id": 7})
            == "/api/v1/plumber/readings/7/"
        )

    def test_unsupported_methods_rejected(self, reader_client):
        url = reverse("plumber-reading-detail", kwargs={"reading_id": 1})
        assert reader_client.put(url, {}, format="json").status_code == (
            status.HTTP_405_METHOD_NOT_ALLOWED
        )
        assert reader_client.delete(url).status_code == status.HTTP_405_METHOD_NOT_ALLOWED


@pytest.mark.django_db
class TestReadingHistoryListing:
    def test_empty_history_returns_empty_list(self, reader_client):
        assert reader_client.get(reverse("plumber-readings")).json() == []

    def test_lists_only_own_readings(self, reader_client, reader, other_reader):
        _make_reading(reader, period="2026-01")
        _make_reading(other_reader, period="2026-01")

        data = reader_client.get(reverse("plumber-readings")).json()
        assert len(data) == 1
        assert data[0]["billing_period"] == "2026-01"

    def test_reader_id_filter_ignored_for_plumber(
        self, reader_client, reader, other_reader, other_client
    ):
        own = _make_reading(reader, period="2026-01")
        _make_reading(other_reader, period="2026-01")

        resp = reader_client.get(reverse("plumber-readings") + f"?reader_id={other_reader.pk}")
        assert resp.status_code == status.HTTP_200_OK
        assert [r["reading_id"] for r in resp.json()] == [own.pk]

    def test_billing_period_filter(self, reader_client, reader):
        _make_reading(reader, period="2026-01")
        _make_reading(reader, period="2026-02")

        resp = reader_client.get(reverse("plumber-readings") + "?billing_period=2026-02")
        assert resp.status_code == status.HTTP_200_OK
        assert [r["billing_period"] for r in resp.json()] == ["2026-02"]

    def test_invalid_billing_period_rejected(self, reader_client):
        resp = reader_client.get(reverse("plumber-readings") + "?billing_period=2026-13")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_status_filter(self, reader_client, reader, db):
        supervisor = SupervisorUserFactory(username="sup_hist_filter")
        pending = _make_reading(reader, period="2026-01")
        held = _make_reading(reader, period="2026-02")
        ReadingReviewService.hold_reading(held, supervisor, reason="Verify")

        resp = reader_client.get(reverse("plumber-readings") + "?status=held")
        assert resp.status_code == status.HTTP_200_OK
        assert [r["reading_id"] for r in resp.json()] == [held.pk]

        resp = reader_client.get(reverse("plumber-readings") + "?status=pending")
        assert [r["reading_id"] for r in resp.json()] == [pending.pk]

    def test_invalid_status_rejected(self, reader_client):
        resp = reader_client.get(reverse("plumber-readings") + "?status=bogus")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_history_payload_shape(self, reader_client, reader, billing_setup):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = str(uuid.uuid4())
        resp = reader_client.post(
            reverse("plumber-submission"), _submit_payload(account, meter, sub_uuid=sub_uuid)
        )
        assert resp.status_code == status.HTTP_201_CREATED
        reading = MeterReading.objects.get(pk=resp.json()["reading_id"])
        stop = (
            RouteStop.objects.filter(
                route__assignments__reader=reader,
                route__assignments__billing_period="2026-02",
            )
            .distinct()
            .get()
        )

        (entry,) = reader_client.get(reverse("plumber-readings")).json()
        assert entry["reading_id"] == reading.pk
        assert entry["status"] == "pending"
        assert entry["account_number"] == account.account_number
        assert entry["meter_serial_number"] == meter.serial_number
        assert entry["billing_period"] == "2026-02"
        assert entry["current_reading"] == "25.000"
        assert entry["previous_reading"] == "10.000"
        assert entry["consumption"] == "15.000"
        assert entry["is_abnormal"] is False
        assert entry["meter_condition"] == "normal"
        assert entry["route_stop_id"] == stop.pk
        assert entry["client_submission_id"] == sub_uuid
        assert entry["is_billable"] is False
        assert entry["has_image"] is False
        assert entry["image_url"] is None
        assert "rejection_reason" in entry


@pytest.mark.django_db
class TestReadingHistoryDetail:
    def test_detail_returns_own_reading(self, reader_client, reader):
        reading = _make_reading(reader, period="2026-03")

        url = reverse("plumber-reading-detail", kwargs={"reading_id": reading.pk})
        resp = reader_client.get(url)
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["reading_id"] == reading.pk
        assert data["account_number"] == reading.account.account_number
        assert data["meter_serial_number"] == reading.meter.serial_number
        assert data["billing_period"] == "2026-03"
        assert data["meter_condition"] == "normal"
        assert data["client_submission_id"] is None or isinstance(
            data["client_submission_id"], str
        )

    def test_detail_not_found(self, reader_client):
        url = reverse("plumber-reading-detail", kwargs={"reading_id": 999999})
        assert reader_client.get(url).status_code == status.HTTP_404_NOT_FOUND

    def test_cannot_retrieve_other_reader_detail_by_guessing_id(self, reader_client, other_reader):
        foreign = _make_reading(other_reader, period="2026-01")
        url = reverse("plumber-reading-detail", kwargs={"reading_id": foreign.pk})
        assert reader_client.get(url).status_code == status.HTTP_404_NOT_FOUND

    def test_detail_exposes_review_and_billability(self, reader_client, reader, db):
        supervisor = SupervisorUserFactory(username="sup_hist_detail")
        reading = _make_reading(reader, period="2026-04")
        ReadingReviewService.reject_reading(reading, supervisor, reason="Dial obscured")

        url = reverse("plumber-reading-detail", kwargs={"reading_id": reading.pk})
        data = reader_client.get(url).json()
        assert data["status"] == "rejected"
        assert data["rejection_reason"] == "Dial obscured"
        assert data["is_billable"] is False


@pytest.mark.django_db
class TestReadingHistoryStaffVisibility:
    def test_admin_sees_all_readings(self, admin_client, reader, other_reader):
        _make_reading(reader, period="2026-01")
        _make_reading(other_reader, period="2026-01")

        data = admin_client.get(reverse("plumber-readings")).json()
        assert len(data) == 2

    def test_admin_can_filter_by_reader(self, admin_client, reader, other_reader):
        _make_reading(reader, period="2026-01")
        _make_reading(other_reader, period="2026-01")

        resp = admin_client.get(reverse("plumber-readings") + f"?reader_id={reader.pk}")
        assert resp.status_code == status.HTTP_200_OK
        assert len(resp.json()) == 1

    def test_admin_can_retrieve_any_detail(self, admin_client, reader):
        reading = _make_reading(reader, period="2026-01")
        url = reverse("plumber-reading-detail", kwargs={"reading_id": reading.pk})
        assert admin_client.get(url).status_code == status.HTTP_200_OK

    def test_admin_invalid_reader_id_rejected(self, admin_client):
        resp = admin_client.get(reverse("plumber-readings") + "?reader_id=abc")
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_admin_detail_not_found(self, admin_client):
        url = reverse("plumber-reading-detail", kwargs={"reading_id": 999999})
        assert admin_client.get(url).status_code == status.HTTP_404_NOT_FOUND

    def test_supervisor_sees_all_readings_for_audit(self, supervisor_client, reader, other_reader):
        _make_reading(reader, period="2026-01")
        _make_reading(other_reader, period="2026-02")

        resp = supervisor_client.get(reverse("plumber-readings"))
        assert resp.status_code == status.HTTP_200_OK
        assert {entry["billing_period"] for entry in resp.json()} == {"2026-01", "2026-02"}

    def test_supervisor_can_filter_by_reader(self, supervisor_client, reader, other_reader):
        own = _make_reading(reader, period="2026-01")
        _make_reading(other_reader, period="2026-02")

        resp = supervisor_client.get(reverse("plumber-readings") + f"?reader_id={reader.pk}")
        assert resp.status_code == status.HTTP_200_OK
        assert [entry["reading_id"] for entry in resp.json()] == [own.pk]

    def test_supervisor_can_retrieve_any_detail(self, supervisor_client, reader):
        reading = _make_reading(reader, period="2026-03")
        url = reverse("plumber-reading-detail", kwargs={"reading_id": reading.pk})
        assert supervisor_client.get(url).status_code == status.HTTP_200_OK


@pytest.mark.django_db
class TestReadingHistorySecureImages:
    @pytest.fixture
    def reading_with_image(self, reader):
        account = WaterAccountFactory(status="active")
        meter = MeterFactory(account=account)
        reading = MeterReading(
            account=account,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("20.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("10.000"),
            submitting_user=reader,
            meter_image=create_test_image(),
        )
        reading.full_clean()
        reading.save()
        yield reading
        reading.meter_image.close()
        reading.meter_image.storage.delete(reading.meter_image.name)

    def test_image_url_uses_permission_checked_endpoint(
        self, reader_client, reader, reading_with_image
    ):
        expected = reverse("plumber-reading-image", kwargs={"reading_id": reading_with_image.pk})
        (entry,) = reader_client.get(reverse("plumber-readings")).json()
        assert entry["has_image"] is True
        assert entry["image_url"] == expected
        assert "/media/" not in (entry["image_url"] or "")

        detail = reader_client.get(
            reverse("plumber-reading-detail", kwargs={"reading_id": reading_with_image.pk})
        ).json()
        assert detail["image_url"] == expected

    def test_image_endpoint_permissions_unchanged(
        self, reader_client, other_client, reading_with_image
    ):
        url = reverse("plumber-reading-image", kwargs={"reading_id": reading_with_image.pk})
        own = reader_client.get(url)
        assert own.status_code == status.HTTP_200_OK
        assert own.headers["X-Content-Type-Options"] == "nosniff"
        assert own.headers["Content-Disposition"] == "inline"
        assert own.headers["Content-Type"] in ("image/jpeg", "image/jpg")
        own.close()
        assert other_client.get(url).status_code == status.HTTP_403_FORBIDDEN
        assert APIClient().get(url).status_code == status.HTTP_401_UNAUTHORIZED

    def test_admin_and_supervisor_can_retrieve_any_image(
        self, admin_client, supervisor_client, reading_with_image
    ):
        url = reverse("plumber-reading-image", kwargs={"reading_id": reading_with_image.pk})
        for client in (admin_client, supervisor_client):
            resp = client.get(url)
            assert resp.status_code == status.HTTP_200_OK
            assert resp.headers["X-Content-Type-Options"] == "nosniff"
            resp.close()

    def test_reading_without_image_returns_404(self, reader_client, admin_client, reader):
        reading = _make_reading(reader, period="2026-06")
        url = reverse("plumber-reading-image", kwargs={"reading_id": reading.pk})
        for client in (reader_client, admin_client):
            resp = client.get(url)
            assert resp.status_code == status.HTTP_404_NOT_FOUND
            assert resp.json()["detail"] == "Reading does not have an attached meter image."

    def test_missing_reading_image_returns_404_to_permitted_role(self, admin_client):
        url = reverse("plumber-reading-image", kwargs={"reading_id": 999999})
        assert admin_client.get(url).status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
class TestOfflineRetryContractRegression:
    def test_first_retry_identical_conflict_and_no_batch(
        self, reader_client, reader, billing_setup
    ):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = str(uuid.uuid4())
        url = reverse("plumber-readings")

        first = reader_client.post(url, _submit_payload(account, meter, sub_uuid=sub_uuid))
        assert first.status_code == status.HTTP_201_CREATED
        reading_id = first.json()["reading_id"]
        assert MeterReading.objects.filter(account=account).count() == 1

        retry = reader_client.post(url, _submit_payload(account, meter, sub_uuid=sub_uuid))
        assert retry.status_code == status.HTTP_200_OK
        assert retry.get("Idempotent-Replay") == "true"
        assert retry.json()["reading_id"] == reading_id
        assert retry.json()["idempotent_replay"] is True
        assert MeterReading.objects.filter(account=account).count() == 1

        conflict = reader_client.post(
            url,
            _submit_payload(account, meter, sub_uuid=sub_uuid, current_reading="30.000"),
        )
        assert conflict.status_code == status.HTTP_409_CONFLICT
        reading = MeterReading.objects.get(pk=reading_id)
        assert reading.current_reading == Decimal("25.000")

    def test_conflicting_meter_condition_returns_conflict(self, reader_client, billing_setup):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = str(uuid.uuid4())
        url = reverse("plumber-readings")

        first = reader_client.post(
            url, _submit_payload(account, meter, period="2026-03", sub_uuid=sub_uuid)
        )
        assert first.status_code == status.HTTP_201_CREATED

        conflict = reader_client.post(
            url,
            _submit_payload(
                account, meter, period="2026-03", sub_uuid=sub_uuid, meter_condition="damaged"
            ),
        )
        assert conflict.status_code == status.HTTP_409_CONFLICT

    def test_submission_alias_visible_in_history(self, reader_client, billing_setup):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        resp = reader_client.post(
            reverse("plumber-readings"), _submit_payload(account, meter, period="2026-04")
        )
        assert resp.status_code == status.HTTP_201_CREATED

        history = reader_client.get(reverse("plumber-readings") + "?billing_period=2026-04").json()
        assert [r["reading_id"] for r in history] == [resp.json()["reading_id"]]

    def test_no_batch_sync_endpoint_introduced(self, reader_client):
        for path in (
            "/api/v1/plumber/readings/batch/",
            "/api/v1/plumber/readings/sync/",
            "/api/v1/plumber/sync/",
            "/api/v1/plumber/batch/",
        ):
            assert reader_client.post(path, {}, format="json").status_code == (
                status.HTTP_404_NOT_FOUND
            )
        with pytest.raises(NoReverseMatch):
            reverse("plumber-readings-batch")
        with pytest.raises(NoReverseMatch):
            reverse("plumber-readings-sync")


@pytest.mark.django_db
class TestReviewBillingCompatibility:
    def test_billability_matrix_in_history(self, reader_client, reader, db):
        supervisor = SupervisorUserFactory(username="sup_hist_bill")
        clerk = BillingClerkUserFactory(username="clerk_hist")
        pending = _make_reading(reader, period="2026-01")
        held = _make_reading(reader, period="2026-02")
        rejected = _make_reading(reader, period="2026-03")
        approved = _make_reading(reader, period="2026-04")
        ReadingReviewService.hold_reading(held, supervisor, reason="Verify")
        ReadingReviewService.reject_reading(rejected, supervisor, reason="Unreadable")
        ReadingReviewService.approve_reading(approved, supervisor)
        tariff = TariffFactory(
            classification=approved.account.classification,
            base_charge=Decimal("50.00"),
            effective_date=date(2026, 1, 1),
            end_date=None,
        )
        TariffBracketFactory(
            tariff=tariff,
            tier_order=1,
            lower_bound=Decimal("0.000"),
            upper_bound=None,
            rate=Decimal("15.00"),
        )

        history = reader_client.get(reverse("plumber-readings")).json()
        by_period = {r["billing_period"]: r for r in history}
        assert by_period["2026-01"]["is_billable"] is False
        assert by_period["2026-02"]["is_billable"] is False
        assert by_period["2026-03"]["is_billable"] is False
        assert by_period["2026-03"]["rejection_reason"] == "Unreadable"
        assert by_period["2026-04"]["is_billable"] is True

        with pytest.raises(ValidationError, match="Only Approved readings are eligible"):
            BillingService.generate_bill_for_reading(pending, clerk)
        with pytest.raises(ValidationError, match="Only Approved readings are eligible"):
            BillingService.generate_bill_for_reading(held, clerk)
        with pytest.raises(ValidationError, match="Only Approved readings are eligible"):
            BillingService.generate_bill_for_reading(rejected, clerk)
        assert BillingService.generate_bill_for_reading(approved, clerk) is not None
        assert Bill.objects.filter(reading=approved).exists()

    def test_rejected_readings_immutable(self, reader, db):
        supervisor = SupervisorUserFactory(username="sup_hist_immutable")
        reading = _make_reading(reader, period="2026-05")
        ReadingReviewService.reject_reading(reading, supervisor, reason="Fabricated")

        with pytest.raises(ValidationError, match="Rejected readings cannot transition"):
            ReadingReviewService.approve_reading(reading, supervisor)
        reading.refresh_from_db()
        assert reading.status == MeterReading.Status.REJECTED
        assert reading.is_billable is False


@pytest.mark.django_db
class TestReadingHistoryQueryEfficiency:
    def test_history_list_avoids_per_reading_queries(self, reader_client, reader):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        for i in range(5):
            _make_reading(reader, period=f"2026-{i + 1:02d}")

        with CaptureQueriesContext(connection) as ctx:
            resp = reader_client.get(reverse("plumber-readings"))
        assert resp.status_code == status.HTTP_200_OK
        assert len(resp.json()) == 5
        assert len(ctx.captured_queries) <= 10
