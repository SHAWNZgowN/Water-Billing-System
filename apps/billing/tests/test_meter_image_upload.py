import io
import uuid
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient

from apps.billing.models import AuditLog, MeterReading
from apps.billing.services.reading_submission import (
    ReadingSubmissionInput,
    ReadingSubmissionService,
)
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    AdministratorUserFactory,
    CashierUserFactory,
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


def _assign_reader(plumber, account, meter, periods):
    route = RouteFactory()
    RouteStopFactory(route=route, account=account, meter=meter, sequence=1)
    for period in periods:
        RouteAssignmentFactory(route=route, reader=plumber, billing_period=period)
    return route


def create_test_image(format="JPEG", size=(100, 100), color="blue", filename=None):
    """Generate in-memory valid image file for testing."""
    ext = "jpg" if format.upper() == "JPEG" else format.lower()
    if filename is None:
        filename = f"test_meter.{ext}"
    buffer = io.BytesIO()
    img = Image.new("RGB", size, color=color)
    img.save(buffer, format=format)
    buffer.seek(0)
    return SimpleUploadedFile(
        filename,
        buffer.getvalue(),
        content_type=f"image/{format.lower()}",
    )


@pytest.fixture
def plumber():
    return PlumberUserFactory(username="plumber_bob")


@pytest.fixture
def other_plumber():
    return PlumberUserFactory(username="plumber_alice")


@pytest.fixture
def supervisor():
    return SupervisorUserFactory(username="supervisor_dan")


@pytest.fixture
def administrator():
    return AdministratorUserFactory(username="admin_alice")


@pytest.fixture
def cashier():
    return CashierUserFactory(username="cashier_carol")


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
def supervisor_client(supervisor):
    client = APIClient()
    token_resp = client.post(
        reverse("token-obtain-pair"),
        {"username": "supervisor_dan", "password": "testpass123"},
        format="json",
    )
    assert token_resp.status_code == status.HTTP_200_OK
    access_token = token_resp.json()["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
    return client


@pytest.fixture
def cashier_client(cashier):
    client = APIClient()
    token_resp = client.post(
        reverse("token-obtain-pair"),
        {"username": "cashier_carol", "password": "testpass123"},
        format="json",
    )
    assert token_resp.status_code == status.HTTP_200_OK
    access_token = token_resp.json()["access"]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
    return client


@pytest.fixture
def billing_setup(db, plumber):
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
    _assign_reader(plumber, account, meter, [f"2026-{m:02d}" for m in range(1, 13)])
    return {
        "classification": classification,
        "tariff": tariff,
        "account": account,
        "meter": meter,
    }


@pytest.mark.django_db
class TestMeterReadingImageModel:
    """Model-level tests for MeterReading optional meter_image field and secure storage path."""

    def test_meter_reading_optional_meter_image(self, billing_setup, plumber):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        reading = MeterReading(
            account=account,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("20.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("10.000"),
            submitting_user=plumber,
        )
        reading.full_clean()
        reading.save()
        assert not reading.meter_image

    def test_meter_reading_with_valid_image(self, billing_setup, plumber):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        image_file = create_test_image(format="JPEG")
        reading = MeterReading(
            account=account,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("20.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("10.000"),
            submitting_user=plumber,
            meter_image=image_file,
        )
        reading.full_clean()
        reading.save()
        try:
            assert reading.meter_image
            assert reading.meter_image.name.startswith("meter_readings/")
            assert reading.meter_image.name.endswith(".jpg")
            assert default_storage.exists(reading.meter_image.name)
        finally:
            if reading.meter_image:
                reading.meter_image.storage.delete(reading.meter_image.name)

    def test_storage_path_generation_ignores_client_filename_and_traversal(
        self, billing_setup, plumber
    ):
        """User-supplied filenames and path traversal attempts must be completely ignored."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        malicious_file = SimpleUploadedFile(
            "../../../../evil_script.jpg",
            create_test_image(format="JPEG").read(),
            content_type="image/jpeg",
        )
        reading = MeterReading(
            account=account,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("20.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("10.000"),
            submitting_user=plumber,
            meter_image=malicious_file,
        )
        reading.full_clean()
        reading.save()
        try:
            assert "evil_script" not in reading.meter_image.name
            assert ".." not in reading.meter_image.name
            assert reading.meter_image.name.startswith("meter_readings/")
        finally:
            if reading.meter_image:
                reading.meter_image.storage.delete(reading.meter_image.name)


@pytest.mark.django_db
class TestMeterReadingImageValidator:
    """Direct unit tests for meter reading image validation rules."""

    def test_valid_jpeg_and_png_accepted(self):
        from apps.billing.validators import validate_meter_reading_image

        jpeg_file = create_test_image(format="JPEG")
        png_file = create_test_image(format="PNG")

        # Must not raise ValidationError
        validate_meter_reading_image(jpeg_file)
        validate_meter_reading_image(png_file)

    def test_unsupported_formats_rejected(self):
        from apps.billing.validators import validate_meter_reading_image

        gif_file = create_test_image(format="GIF", filename="meter.gif")
        with pytest.raises(ValidationError) as exc:
            validate_meter_reading_image(gif_file)
        assert "Only JPEG (.jpg, .jpeg) and PNG (.png)" in str(exc.value) or "Unsupported" in str(
            exc.value
        )

    def test_mismatched_extension_content_rejected(self):
        from apps.billing.validators import validate_meter_reading_image

        # PNG content renamed with .jpg extension
        png_as_jpg = SimpleUploadedFile(
            "fake_meter.jpg",
            create_test_image(format="PNG").read(),
            content_type="image/jpeg",
        )
        with pytest.raises(ValidationError) as exc:
            validate_meter_reading_image(png_as_jpg)
        assert "does not match" in str(exc.value).lower()

        # JPEG content renamed with .png extension
        jpg_as_png = SimpleUploadedFile(
            "fake_meter.png",
            create_test_image(format="JPEG").read(),
            content_type="image/png",
        )
        with pytest.raises(ValidationError) as exc:
            validate_meter_reading_image(jpg_as_png)
        assert "does not match" in str(exc.value).lower()

    def test_corrupt_or_non_image_rejected(self):
        from apps.billing.validators import validate_meter_reading_image

        text_as_image = SimpleUploadedFile(
            "meter.jpg",
            b"This is plain text pretending to be a JPG file",
            content_type="image/jpeg",
        )
        with pytest.raises(ValidationError) as exc:
            validate_meter_reading_image(text_as_image)
        assert "valid image" in str(exc.value).lower()

    def test_zero_byte_image_rejected(self):
        from apps.billing.validators import validate_meter_reading_image

        empty_file = SimpleUploadedFile(
            "empty.jpg",
            b"",
            content_type="image/jpeg",
        )
        with pytest.raises(ValidationError) as exc:
            validate_meter_reading_image(empty_file)
        assert "valid image" in str(exc.value).lower() or "empty" in str(exc.value).lower()

    def test_oversized_image_rejected(self, monkeypatch):
        from apps.billing.validators import validate_meter_reading_image

        # Set limit to 100 bytes for testing
        monkeypatch.setattr(settings, "METER_READING_IMAGE_MAX_SIZE", 100)
        img = create_test_image(format="JPEG")
        with pytest.raises(ValidationError) as exc:
            validate_meter_reading_image(img)
        assert "exceeds" in str(exc.value).lower()


@pytest.mark.django_db
class TestPlumberSubmissionAPIWithImage:
    """Integration tests for plumber meter reading submission endpoint
    accepting multipart images.
    """

    def test_multipart_submission_with_jpeg_image(self, plumber_client, billing_setup):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = str(uuid.uuid4())
        image_file = create_test_image(format="JPEG", filename="reading_proof.jpg")

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "remarks": "Meter clear and readable",
            "client_submission_id": sub_uuid,
            "meter_image": image_file,
        }

        url = reverse("plumber-submission")
        response = plumber_client.post(url, payload, format="multipart")

        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["status"] == "pending"
        assert Decimal(data["consumption"]) == Decimal("15.000")
        assert data.get("meter_image") is not None

        reading = MeterReading.objects.get(pk=data["reading_id"])
        try:
            assert reading.meter_image
            assert default_storage.exists(reading.meter_image.name)
        finally:
            if reading.meter_image:
                reading.meter_image.storage.delete(reading.meter_image.name)

    def test_multipart_submission_with_png_image(self, plumber_client, billing_setup):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = str(uuid.uuid4())
        image_file = create_test_image(format="PNG", filename="reading_proof.png")

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "remarks": "PNG evidence",
            "client_submission_id": sub_uuid,
            "meter_image": image_file,
        }

        url = reverse("plumber-submission")
        response = plumber_client.post(url, payload, format="multipart")

        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        reading = MeterReading.objects.get(pk=data["reading_id"])
        try:
            assert reading.meter_image
            assert reading.meter_image.name.endswith(".png")
        finally:
            if reading.meter_image:
                reading.meter_image.storage.delete(reading.meter_image.name)

    def test_json_submission_without_image_backwards_compatible(
        self, plumber_client, billing_setup
    ):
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

        url = reverse("plumber-submission")
        response = plumber_client.post(url, payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data.get("meter_image") is None
        reading = MeterReading.objects.get(pk=data["reading_id"])
        assert not reading.meter_image

    def test_multipart_submission_without_image_field(self, plumber_client, billing_setup):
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

        url = reverse("plumber-submission")
        response = plumber_client.post(url, payload, format="multipart")

        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data.get("meter_image") is None

    def test_unsupported_image_format_returns_field_specific_error(
        self, plumber_client, billing_setup
    ):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        gif_file = create_test_image(format="GIF", filename="test.gif")

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": str(uuid.uuid4()),
            "meter_image": gif_file,
        }

        url = reverse("plumber-submission")
        response = plumber_client.post(url, payload, format="multipart")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        data = response.json()
        assert "meter_image" in data

    def test_mismatched_extension_content_returns_field_specific_error(
        self, plumber_client, billing_setup
    ):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        # PNG bytes with .jpg extension
        png_as_jpg = SimpleUploadedFile(
            "bad.jpg",
            create_test_image(format="PNG").read(),
            content_type="image/jpeg",
        )

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": str(uuid.uuid4()),
            "meter_image": png_as_jpg,
        }

        url = reverse("plumber-submission")
        response = plumber_client.post(url, payload, format="multipart")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        data = response.json()
        assert "meter_image" in data

    def test_corrupt_image_content_returns_field_specific_error(
        self, plumber_client, billing_setup
    ):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        fake_image = SimpleUploadedFile(
            "fake.jpg",
            b"Not really an image at all",
            content_type="image/jpeg",
        )

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": str(uuid.uuid4()),
            "meter_image": fake_image,
        }

        url = reverse("plumber-submission")
        response = plumber_client.post(url, payload, format="multipart")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        data = response.json()
        assert "meter_image" in data

    def test_oversized_image_rejected_before_persistence(
        self, plumber_client, billing_setup, monkeypatch
    ):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        monkeypatch.setattr(settings, "METER_READING_IMAGE_MAX_SIZE", 500)
        image_file = create_test_image(format="JPEG")

        payload = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": str(uuid.uuid4()),
            "meter_image": image_file,
        }

        url = reverse("plumber-submission")
        response = plumber_client.post(url, payload, format="multipart")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        data = response.json()
        assert "meter_image" in data


@pytest.mark.django_db
class TestMeterImageRollbackAndOrphanCleanup:
    """Verifies that failures during reading creation roll back cleanly
    leaving no orphaned image.
    """

    def test_service_failure_cleans_up_saved_image(self, billing_setup, plumber):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        image_file = create_test_image(format="JPEG")

        saved_path = []

        # Hook into default_storage to capture file path
        original_save = default_storage.save

        def recording_save(name, content, max_length=None):
            path = original_save(name, content, max_length=max_length)
            saved_path.append(path)
            return path

        with patch.object(default_storage, "save", side_effect=recording_save):
            # Force an exception during submit_reading after reading.save()
            with patch(
                "apps.billing.models.AuditLog.objects.create",
                side_effect=RuntimeError("Database audit failure!"),
            ):
                with pytest.raises(RuntimeError, match="Database audit failure!"):
                    ReadingSubmissionService.submit_reading(
                        ReadingSubmissionInput(
                            submitting_user=plumber,
                            account=account,
                            meter=meter,
                            billing_period="2026-01",
                            reading_date=date(2026, 1, 15),
                            current_reading=Decimal("20.000"),
                            meter_image=image_file,
                            client_submission_id=uuid.uuid4(),
                        )
                    )

        # Reading must not exist
        assert not MeterReading.objects.filter(account=account, billing_period="2026-01").exists()

        # If a file was written to disk, it must have been deleted
        for path in saved_path:
            assert not default_storage.exists(path)

    def test_save_failure_leaves_client_supplied_filename_untouched(self, billing_setup, plumber):
        """A failure before save() must not delete a file named by the client.

        Cleanup may only remove a path the save actually committed. Before that,
        the field still carries the client-supplied name, so deleting on it would
        let a client cause removal of an unrelated file already in storage.
        """
        colliding_name = "unrelated-owner.jpg"
        default_storage.save(colliding_name, ContentFile(b"pre-existing content"))

        try:
            image_file = create_test_image(format="JPEG")
            image_file.name = colliding_name

            def failing_save(reading, *args, **kwargs):
                raise RuntimeError("Simulated storage failure before file commit")

            with patch.object(MeterReading, "save", failing_save):
                with pytest.raises(RuntimeError, match="storage failure"):
                    ReadingSubmissionService.submit_reading(
                        ReadingSubmissionInput(
                            submitting_user=plumber,
                            account=billing_setup["account"],
                            meter=billing_setup["meter"],
                            billing_period="2026-01",
                            reading_date=date(2026, 1, 15),
                            current_reading=Decimal("20.000"),
                            meter_image=image_file,
                            client_submission_id=uuid.uuid4(),
                        )
                    )

            assert default_storage.exists(colliding_name)
        finally:
            default_storage.delete(colliding_name)

    def test_failed_creation_leaves_no_audit_event(self, billing_setup, plumber):
        """A failed submission leaves neither a reading nor a partial audit trail."""
        account = billing_setup["account"]
        meter = billing_setup["meter"]

        with patch(
            "apps.billing.models.AuditLog.objects.create",
            side_effect=RuntimeError("Database audit failure!"),
        ):
            with pytest.raises(RuntimeError, match="Database audit failure!"):
                ReadingSubmissionService.submit_reading(
                    ReadingSubmissionInput(
                        submitting_user=plumber,
                        account=account,
                        meter=meter,
                        billing_period="2026-01",
                        reading_date=date(2026, 1, 15),
                        current_reading=Decimal("20.000"),
                        client_submission_id=uuid.uuid4(),
                    )
                )

        assert not MeterReading.objects.filter(account=account, billing_period="2026-01").exists()
        assert not AuditLog.objects.filter(action="submit_reading").exists()


@pytest.mark.django_db
class TestMeterImageIdempotency:
    """Verifies that meter image content participates in retry identity
    and idempotency conflict checks.
    """

    def test_idempotent_retry_with_identical_image_succeeds(self, plumber_client, billing_setup):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = str(uuid.uuid4())
        raw_image_data = create_test_image(format="JPEG", color="red").read()

        payload_1 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "remarks": "Proof photo",
            "client_submission_id": sub_uuid,
            "meter_image": SimpleUploadedFile(
                "proof.jpg", raw_image_data, content_type="image/jpeg"
            ),
        }

        url = reverse("plumber-submission")
        resp1 = plumber_client.post(url, payload_1, format="multipart")
        assert resp1.status_code == status.HTTP_201_CREATED
        reading_id = resp1.json()["reading_id"]

        # Retry with identical UUID, fields, and image bytes
        payload_2 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "remarks": "Proof photo",
            "client_submission_id": sub_uuid,
            "meter_image": SimpleUploadedFile(
                "proof.jpg", raw_image_data, content_type="image/jpeg"
            ),
        }
        resp2 = plumber_client.post(url, payload_2, format="multipart")
        assert resp2.status_code == status.HTTP_200_OK
        assert resp2.headers.get("Idempotent-Replay") == "true"
        assert resp2.json()["idempotent_replay"] is True
        assert resp2.json()["reading_id"] == reading_id
        assert MeterReading.objects.filter(account=account).count() == 1

        reading = MeterReading.objects.get(pk=reading_id)
        if reading.meter_image:
            reading.meter_image.storage.delete(reading.meter_image.name)

    def test_retry_with_different_image_raises_conflict(self, plumber_client, billing_setup):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = str(uuid.uuid4())
        image_a = create_test_image(format="JPEG", color="blue")
        image_b = create_test_image(format="JPEG", color="green")

        payload_1 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": sub_uuid,
            "meter_image": image_a,
        }

        url = reverse("plumber-submission")
        resp1 = plumber_client.post(url, payload_1, format="multipart")
        assert resp1.status_code == status.HTTP_201_CREATED
        reading = MeterReading.objects.get(pk=resp1.json()["reading_id"])

        # Retry with same UUID but DIFFERENT image
        payload_2 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": sub_uuid,
            "meter_image": image_b,
        }
        resp2 = plumber_client.post(url, payload_2, format="multipart")
        assert resp2.status_code == status.HTTP_409_CONFLICT
        data = resp2.json()
        assert data.get("code") == "idempotency_conflict"

        if reading.meter_image:
            reading.meter_image.close()
            reading.meter_image.storage.delete(reading.meter_image.name)

    def test_retry_with_image_when_original_had_none_raises_conflict(
        self, plumber_client, billing_setup
    ):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = str(uuid.uuid4())

        payload_1 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": sub_uuid,
        }

        url = reverse("plumber-submission")
        resp1 = plumber_client.post(url, payload_1, format="json")
        assert resp1.status_code == status.HTTP_201_CREATED

        # Retry with same UUID but with an image added
        payload_2 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": sub_uuid,
            "meter_image": create_test_image(format="JPEG"),
        }
        resp2 = plumber_client.post(url, payload_2, format="multipart")
        assert resp2.status_code == status.HTTP_409_CONFLICT

    def test_retry_without_image_when_original_had_image_raises_conflict(
        self, plumber_client, billing_setup
    ):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        sub_uuid = str(uuid.uuid4())

        payload_1 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": sub_uuid,
            "meter_image": create_test_image(format="JPEG"),
        }

        url = reverse("plumber-submission")
        resp1 = plumber_client.post(url, payload_1, format="multipart")
        assert resp1.status_code == status.HTTP_201_CREATED
        reading = MeterReading.objects.get(pk=resp1.json()["reading_id"])

        # Retry with same UUID but without image
        payload_2 = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-01",
            "reading_date": "2026-01-15",
            "current_reading": "25.000",
            "client_submission_id": sub_uuid,
        }
        resp2 = plumber_client.post(url, payload_2, format="json")
        assert resp2.status_code == status.HTTP_409_CONFLICT

        if reading.meter_image:
            reading.meter_image.storage.delete(reading.meter_image.name)


@pytest.mark.django_db
class TestMeterReadingImageAuthorization:
    """Verifies RBAC and authorization checks on reading image access endpoint."""

    @pytest.fixture
    def reading_with_image(self, billing_setup, plumber):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        img = create_test_image(format="JPEG")
        reading = MeterReading(
            account=account,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("25.000"),
            previous_reading=Decimal("10.000"),
            consumption=Decimal("15.000"),
            submitting_user=plumber,
            meter_image=img,
        )
        reading.full_clean()
        reading.save()
        yield reading
        if reading.meter_image:
            reading.meter_image.close()
            reading.meter_image.storage.delete(reading.meter_image.name)

    def test_unauthenticated_cannot_access_image(self, reading_with_image):
        client = APIClient()
        url = reverse("plumber-reading-image", kwargs={"reading_id": reading_with_image.pk})
        response = client.get(url)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        response.close()

    def test_submitting_plumber_can_access_own_image(self, plumber_client, reading_with_image):
        url = reverse("plumber-reading-image", kwargs={"reading_id": reading_with_image.pk})
        response = plumber_client.get(url)
        assert response.status_code == status.HTTP_200_OK
        assert response.headers.get("X-Content-Type-Options") == "nosniff"
        assert response.headers.get("Content-Type") in ("image/jpeg", "image/jpg")
        response.close()

    def test_other_plumber_forbidden_from_accessing_image(
        self, other_plumber_client, reading_with_image
    ):
        """Plumbers must not access images from other plumbers or unrelated accounts."""
        url = reverse("plumber-reading-image", kwargs={"reading_id": reading_with_image.pk})
        response = other_plumber_client.get(url)
        assert response.status_code == status.HTTP_403_FORBIDDEN
        response.close()

    def test_supervisor_can_access_image(self, supervisor_client, reading_with_image):
        url = reverse("plumber-reading-image", kwargs={"reading_id": reading_with_image.pk})
        response = supervisor_client.get(url)
        assert response.status_code == status.HTTP_200_OK
        response.close()

    def test_cashier_forbidden_from_accessing_image(self, cashier_client, reading_with_image):
        url = reverse("plumber-reading-image", kwargs={"reading_id": reading_with_image.pk})
        response = cashier_client.get(url)
        assert response.status_code == status.HTTP_403_FORBIDDEN
        response.close()

    def test_reading_without_image_returns_404(self, plumber_client, billing_setup, plumber):
        account = billing_setup["account"]
        meter = billing_setup["meter"]
        reading = MeterReading.objects.create(
            account=account,
            meter=meter,
            billing_period="2026-02",
            reading_date=date(2026, 2, 15),
            current_reading=Decimal("30.000"),
            previous_reading=Decimal("25.000"),
            consumption=Decimal("5.000"),
            submitting_user=plumber,
        )
        url = reverse("plumber-reading-image", kwargs={"reading_id": reading.pk})
        response = plumber_client.get(url)
        assert response.status_code == status.HTTP_404_NOT_FOUND
