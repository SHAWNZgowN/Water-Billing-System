import uuid
from datetime import date
from decimal import Decimal

import pytest
from django.db import IntegrityError
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.billing.models import AuditLog, MeterReading
from apps.billing.services.reading_submission import (
    ReadingSubmissionInput,
    ReadingSubmissionService,
)
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    MeterFactory,
    PlumberUserFactory,
    RouteAssignmentFactory,
    RouteFactory,
    RouteStopFactory,
    TariffBracketFactory,
    TariffFactory,
    WaterAccountFactory,
)


def _assign(plumber, account, meter, period="2026-01"):
    route = RouteFactory()
    RouteStopFactory(route=route, account=account, meter=meter, sequence=1)
    RouteAssignmentFactory(route=route, reader=plumber, billing_period=period)
    return route


@pytest.fixture
def plumber():
    return PlumberUserFactory(username="plumber_bob")


@pytest.fixture
def other_plumber():
    return PlumberUserFactory(username="plumber_alice")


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
def other_plumber_client(other_plumber):
    client = APIClient()
    token_resp = client.post(
        reverse("token-obtain-pair"),
        {"username": "plumber_alice", "password": "testpass123"},
        format="json",
    )
    assert token_resp.status_code == status.HTTP_200_OK
    access_token = token_resp.json()["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
    return client


@pytest.fixture
def billing_setup(db, plumber, other_plumber):
    """Sets up classification, progressive tariff, account, and meter."""
    classification = AccountClassificationFactory(name="Residential Standard")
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

    account_2 = WaterAccountFactory(
        account_number="ACC-2026-002",
        classification=classification,
    )
    meter_2 = MeterFactory(
        serial_number="MTR-2026-002",
        account=account_2,
        initial_reading=Decimal("5.000"),
        is_active=True,
    )

    _assign(plumber, account, meter)
    _assign(other_plumber, account_2, meter_2)
    # Allow cross-user duplicate-period test to reach 400 (not 403).
    _assign(other_plumber, account, meter)
    return {
        "classification": classification,
        "tariff": tariff,
        "account": account,
        "meter": meter,
        "account_2": account_2,
        "meter_2": meter_2,
    }


@pytest.mark.django_db
class TestPlumberIdempotentSubmission:
    """Test suite for Issue #18: Idempotent and retry-safe plumber meter reading submissions."""

    def test_first_submission_creates_reading_and_returns_201(
        self, plumber_client, billing_setup, plumber
    ):
        """First valid submission returns 201 Created and persists client_submission_id."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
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

        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()

        assert data["status"] == "pending"
        assert Decimal(data["consumption"]) == Decimal("15.000")
        assert Decimal(data["estimated_amount"]) == Decimal("325.00")
        assert data.get("idempotent_replay") is False

        # Verify DB record
        reading = MeterReading.objects.get(account=account, billing_period="2026-01")
        assert str(reading.client_submission_id) == sub_uuid
        assert reading.submitting_user == plumber
        assert reading.current_reading == Decimal("25.000")

    def test_identical_retry_returns_200_without_creating_second_reading(
        self, plumber_client, billing_setup, plumber
    ):
        """Repeating exact same request with same user and UUID returns original result."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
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

        # First request
        resp1 = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp1.status_code == status.HTTP_201_CREATED
        data1 = resp1.json()
        reading_id = data1["reading_id"]

        initial_count = MeterReading.objects.count()
        assert initial_count == 1

        # Second request (retry)
        resp2 = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp2.status_code == status.HTTP_200_OK
        assert resp2.get("Idempotent-Replay") == "true"

        data2 = resp2.json()
        assert data2["reading_id"] == reading_id
        assert data2.get("idempotent_replay") is True
        assert Decimal(data2["consumption"]) == Decimal("15.000")
        assert Decimal(data2["estimated_amount"]) == Decimal("325.00")
        assert data2["account_number"] == account.account_number
        assert data2["billing_period"] == "2026-01"

        # Verify no duplicate reading created
        assert MeterReading.objects.count() == 1

    def test_conflicting_retry_with_different_reading_returns_409(
        self, plumber_client, billing_setup
    ):
        """Reusing same UUID with different current_reading returns 409 Conflict."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = str(uuid.uuid4())

        payload1 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "remarks": "Initial reading",
            "client_submission_id": sub_uuid,
        }
        resp1 = plumber_client.post(reverse("plumber-submission"), payload1, format="json")
        assert resp1.status_code == status.HTTP_201_CREATED

        # Conflict attempt: same UUID, different reading value
        payload2 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "30.000",
            "remarks": "Initial reading",
            "client_submission_id": sub_uuid,
        }
        resp2 = plumber_client.post(reverse("plumber-submission"), payload2, format="json")
        assert resp2.status_code == status.HTTP_409_CONFLICT
        error_data = resp2.json()
        assert "client_submission_id" in error_data or "detail" in error_data

        # Verify original reading is completely unchanged
        reading = MeterReading.objects.get(account=account, billing_period="2026-01")
        assert reading.current_reading == Decimal("25.000")
        assert reading.remarks == "Initial reading"

    def test_conflicting_retry_with_different_remarks_returns_409(
        self, plumber_client, billing_setup
    ):
        """Reusing same UUID with different remarks returns 409 Conflict."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = str(uuid.uuid4())

        payload1 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "remarks": "Clean meter box",
            "client_submission_id": sub_uuid,
        }
        resp1 = plumber_client.post(reverse("plumber-submission"), payload1, format="json")
        assert resp1.status_code == status.HTTP_201_CREATED

        payload2 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "remarks": "Changed remarks notes",
            "client_submission_id": sub_uuid,
        }
        resp2 = plumber_client.post(reverse("plumber-submission"), payload2, format="json")
        assert resp2.status_code == status.HTTP_409_CONFLICT

    def test_conflicting_retry_with_different_account_returns_409(
        self, plumber_client, billing_setup
    ):
        """Reusing same UUID with a different account returns 409 Conflict."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        account_2 = billing_setup["account_2"]
        meter_2 = billing_setup["meter_2"]
        sub_uuid = str(uuid.uuid4())

        payload1 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": sub_uuid,
        }
        resp1 = plumber_client.post(reverse("plumber-submission"), payload1, format="json")
        assert resp1.status_code == status.HTTP_201_CREATED

        # Same UUID, different account and meter
        payload2 = {
            "account_number": account_2.account_number,
            "meter_serial_number": meter_2.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "15.000",
            "client_submission_id": sub_uuid,
        }
        resp2 = plumber_client.post(reverse("plumber-submission"), payload2, format="json")
        assert resp2.status_code == status.HTTP_409_CONFLICT

        # Account 2 has no reading created
        assert not MeterReading.objects.filter(account=account_2).exists()

    def test_cross_user_isolation_same_uuid_allowed_for_different_user(
        self, plumber_client, other_plumber_client, billing_setup, plumber, other_plumber
    ):
        """Same UUID used by different authenticated users does not conflict or expose data."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        account_2 = billing_setup["account_2"]
        meter_2 = billing_setup["meter_2"]
        shared_uuid = str(uuid.uuid4())

        # Plumber 1 submits for Account 1 with shared_uuid
        payload1 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": shared_uuid,
        }
        resp1 = plumber_client.post(reverse("plumber-submission"), payload1, format="json")
        assert resp1.status_code == status.HTTP_201_CREATED

        # Plumber 2 submits for Account 2 with same shared_uuid
        payload2 = {
            "account_number": account_2.account_number,
            "meter_serial_number": meter_2.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "15.000",
            "client_submission_id": shared_uuid,
        }
        resp2 = other_plumber_client.post(reverse("plumber-submission"), payload2, format="json")
        assert resp2.status_code == status.HTTP_201_CREATED

        data2 = resp2.json()
        assert data2["account_number"] == account_2.account_number
        assert data2["meter_serial_number"] == meter_2.serial_number
        assert data2.get("idempotent_replay") is False

        # Verify two distinct readings exist in DB
        r1 = MeterReading.objects.get(account=account, billing_period="2026-01")
        r2 = MeterReading.objects.get(account=account_2, billing_period="2026-01")
        assert r1.submitting_user == plumber
        assert r2.submitting_user == other_plumber
        assert str(r1.client_submission_id) == shared_uuid
        assert str(r2.client_submission_id) == shared_uuid

    def test_cross_user_cannot_replay_or_discover_another_users_submission(
        self, plumber_client, other_plumber_client, billing_setup
    ):
        """Another user using same UUID on existing account gets 400 duplicate period."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = str(uuid.uuid4())

        # Plumber 1 submits
        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": sub_uuid,
        }
        resp1 = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp1.status_code == status.HTTP_201_CREATED

        # Plumber 2 tries to submit identical payload and UUID
        resp2 = other_plumber_client.post(reverse("plumber-submission"), payload, format="json")
        # Must NOT return 200 OK replay or leak Plumber 1's submission!
        assert resp2.status_code == status.HTTP_400_BAD_REQUEST
        assert "billing_period" in resp2.json()

    def test_database_level_uniqueness_enforced(self, billing_setup, plumber):
        """Database constraint enforces uniqueness of (submitting_user, client_submission_id)."""
        from django.core.exceptions import ValidationError

        account = billing_setup["account"]
        meter = billing_setup["meter"]
        account_2 = billing_setup["account_2"]
        meter_2 = billing_setup["meter_2"]
        sub_uuid = uuid.uuid4()

        # Create first reading
        MeterReading.objects.create(
            account=account,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("20.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("10.000"),
            submitting_user=plumber,
            client_submission_id=sub_uuid,
            status=MeterReading.Status.PENDING,
        )

        # Model validation catches the UniqueConstraint
        with pytest.raises(ValidationError):
            MeterReading.objects.create(
                account=account_2,
                meter=meter_2,
                billing_period="2026-01",
                reading_date=date(2026, 1, 15),
                current_reading=Decimal("15.000"),
                previous_reading=Decimal("5.000"),
                consumption=Decimal("10.000"),
                submitting_user=plumber,
                client_submission_id=sub_uuid,
                status=MeterReading.Status.PENDING,
            )

        # Direct DB insert (bypassing full_clean) enforces constraint at DB engine level
        duplicate = MeterReading(
            account=account_2,
            meter=meter_2,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("15.000"),
            previous_reading=Decimal("5.000"),
            consumption=Decimal("10.000"),
            submitting_user=plumber,
            client_submission_id=sub_uuid,
            status=MeterReading.Status.PENDING,
        )
        with pytest.raises(IntegrityError):
            super(MeterReading, duplicate).save()

    def test_null_client_submission_id_allowed_for_multiple_batch_readings(
        self, billing_setup, plumber
    ):
        """Multiple readings with null client_submission_id (e.g. CSV batch) are allowed."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        account_2 = billing_setup["account_2"]
        meter_2 = billing_setup["meter_2"]

        r1 = MeterReading.objects.create(
            account=account,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("20.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("10.000"),
            submitting_user=plumber,
            client_submission_id=None,
            status=MeterReading.Status.PENDING,
        )
        r2 = MeterReading.objects.create(
            account=account_2,
            meter=meter_2,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("15.000"),
            previous_reading=Decimal("5.000"),
            consumption=Decimal("10.000"),
            submitting_user=plumber,
            client_submission_id=None,
            status=MeterReading.Status.PENDING,
        )
        assert r1.pk != r2.pk

    def test_failed_transaction_does_not_reserve_submission_uuid(
        self, plumber_client, billing_setup, plumber, monkeypatch
    ):
        """A failed submission rolls back cleanly without reserving the submission UUID."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = str(uuid.uuid4())

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": sub_uuid,
        }

        # Simulate unexpected failure during AuditLog creation inside submit_reading
        orig_create = AuditLog.objects.create

        def fail_audit(*args, **kwargs):
            if kwargs.get("action") == "submit_reading":
                raise RuntimeError("Simulated audit write failure")
            return orig_create(*args, **kwargs)

        monkeypatch.setattr(AuditLog.objects, "create", fail_audit)

        with pytest.raises(RuntimeError):
            ReadingSubmissionService.submit_reading(
                ReadingSubmissionInput(
                    submitting_user=plumber,
                    account=account,
                    meter=meter,
                    billing_period="2026-01",
                    reading_date=date(2026, 1, 15),
                    current_reading=Decimal("25.000"),
                    client_submission_id=uuid.UUID(sub_uuid),
                    check_permission=False,
                )
            )

        # Confirm no reading exists and UUID was NOT reserved
        assert not MeterReading.objects.filter(billing_period="2026-01").exists()

        # Remove monkeypatch and retry with the same UUID
        monkeypatch.undo()
        resp = plumber_client.post(reverse("plumber-submission"), payload, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        assert MeterReading.objects.filter(billing_period="2026-01").count() == 1

    def test_service_seam_concurrent_race_condition_handled_gracefully(
        self, billing_setup, plumber, monkeypatch
    ):
        """Simulate concurrent race where second request hits IntegrityError on save."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = uuid.uuid4()

        # Pre-create committed reading as if a racing request just finished
        committed = MeterReading.objects.create(
            account=account,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("25.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("15.000"),
            submitting_user=plumber,
            client_submission_id=sub_uuid,
            status=MeterReading.Status.PENDING,
        )

        orig_lookup = ReadingSubmissionService._lookup_submission
        calls = {"count": 0}

        def race_lookup(user, uid):
            calls["count"] += 1
            if calls["count"] == 1:
                return None  # First lookup misses (pre-check race)
            return orig_lookup(user, uid)  # Second lookup recovers committed row

        monkeypatch.setattr(ReadingSubmissionService, "_lookup_submission", race_lookup)

        def failing_save(self_reading, *args, **kwargs):
            raise IntegrityError(
                "UNIQUE constraint failed: meter_reading.submitting_user_id, "
                "meter_reading.client_submission_id"
            )

        monkeypatch.setattr(MeterReading, "save", failing_save)

        result = ReadingSubmissionService.submit_reading(
            ReadingSubmissionInput(
                submitting_user=plumber,
                account=account,
                meter=meter,
                billing_period="2026-01",
                reading_date=date(2026, 1, 15),
                current_reading=Decimal("25.000"),
                remarks="",
                client_submission_id=sub_uuid,
                check_permission=False,
            )
        )

        assert result.is_replay is True
        assert result.reading.pk == committed.pk
        assert MeterReading.objects.filter(account=account, billing_period="2026-01").count() == 1
