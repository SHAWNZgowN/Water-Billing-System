"""Tests for Django Admin integration of ReadingImportBatch and MeterReading.

Covers:
- Admin changelist filters (batch, period, status, abnormal flag)
- Admin actions (approve normal, hold, reject with reason, confirm batch)
- Role-based admin access (Supervisor/Admin allowed, clerk/cashier denied add/change)
- Admin upload form view
- Admin confirm batch view
"""

import io

import pytest
from django.contrib.admin.sites import site
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory
from django.urls import reverse

from apps.billing.admin import MeterReadingAdmin, ReadingImportBatchAdmin
from apps.billing.models import (
    MeterReading,
    ReadingImportBatch,
)
from apps.billing.services import ReadingImportService
from apps.billing.tests.factories import (
    BillingClerkUserFactory,
    MeterFactory,
    MeterReadingFactory,
    SupervisorUserFactory,
    WaterAccountFactory,
)


@pytest.fixture
def supervisor_client(client, db):
    user = SupervisorUserFactory(username="supervisor_admin")
    client.force_login(user)
    return client, user


@pytest.fixture
def clerk_client(client, db):
    user = BillingClerkUserFactory(username="clerk_admin")
    client.force_login(user)
    return client, user


@pytest.fixture
def rf():
    return RequestFactory()


@pytest.mark.django_db
class TestReadingImportBatchAdmin:
    def test_admin_registered(self):
        assert ReadingImportBatch in site._registry
        model_admin = site._registry[ReadingImportBatch]
        assert isinstance(model_admin, ReadingImportBatchAdmin)

    def test_supervisor_has_add_and_change_permission(self, rf):
        supervisor = SupervisorUserFactory()
        model_admin = ReadingImportBatchAdmin(ReadingImportBatch, site)
        req = rf.get("/admin/billing/readingimportbatch/")
        req.user = supervisor

        assert model_admin.has_view_permission(req) is True
        assert model_admin.has_add_permission(req) is True
        assert model_admin.has_change_permission(req) is True
        assert model_admin.has_delete_permission(req) is False

    def test_clerk_denied_add_and_change_permission(self, rf):
        clerk = BillingClerkUserFactory()
        model_admin = ReadingImportBatchAdmin(ReadingImportBatch, site)
        req = rf.get("/admin/billing/readingimportbatch/")
        req.user = clerk

        assert model_admin.has_view_permission(req) is True
        assert model_admin.has_add_permission(req) is False
        assert model_admin.has_change_permission(req) is False
        assert model_admin.has_delete_permission(req) is False

    def test_upload_view_get_renders_form(self, supervisor_client):
        client, _ = supervisor_client
        url = reverse("admin:billing_readingimportbatch_add")
        response = client.get(url)
        assert response.status_code == 200
        assert b"Upload Offline Meter Readings (CSV)" in response.content

    def test_upload_view_post_creates_batch_preview(self, supervisor_client):
        client, supervisor = supervisor_client
        account = WaterAccountFactory(account_number="ACC-ADMIN-1", status="active")
        meter = MeterFactory(account=account, serial_number="MTR-ADMIN-1", is_active=True)

        csv_content = (
            "account_number,meter_serial_number,billing_period,reading_date,current_reading\n"
            f"{account.account_number},{meter.serial_number},2026-01,2026-01-15,30.000\n"
        ).encode("utf-8")
        uploaded_file = SimpleUploadedFile(
            "january_admin.csv", csv_content, content_type="text/csv"
        )

        url = reverse("admin:billing_readingimportbatch_add")
        response = client.post(
            url, {"file": uploaded_file, "notes": "Test upload via admin"}, follow=True
        )

        assert response.status_code == 200
        batch = ReadingImportBatch.objects.filter(original_filename="january_admin.csv").first()
        assert batch is not None
        assert batch.status == ReadingImportBatch.Status.PREVIEWED
        assert batch.valid_rows_count == 1
        assert batch.error_rows_count == 0

    def test_confirm_batch_view(self, supervisor_client):
        client, supervisor = supervisor_client
        account = WaterAccountFactory(account_number="ACC-CONFIRM-1", status="active")
        meter = MeterFactory(account=account, serial_number="MTR-CONFIRM-1", is_active=True)

        csv_bytes = (
            "account_number,meter_serial_number,billing_period,reading_date,current_reading\n"
            f"{account.account_number},{meter.serial_number},2026-01,2026-01-15,30.000\n"
        ).encode("utf-8")
        batch = ReadingImportService.preview_import(
            io.BytesIO(csv_bytes), "batch_confirm.csv", supervisor
        )
        assert batch.status == ReadingImportBatch.Status.PREVIEWED

        confirm_url = reverse("admin:billing_readingimportbatch_confirm", args=[batch.pk])
        response = client.post(confirm_url, follow=True)
        assert response.status_code == 200

        batch.refresh_from_db()
        assert batch.status == ReadingImportBatch.Status.CONFIRMED
        assert MeterReading.objects.filter(batch=batch).count() == 1

    def test_confirm_batch_view_get_renders_confirmation(self, supervisor_client):
        client, supervisor = supervisor_client
        account = WaterAccountFactory(account_number="ACC-CONFIRM-GET", status="active")
        meter = MeterFactory(account=account, serial_number="MTR-CONFIRM-GET", is_active=True)

        csv_bytes = (
            "account_number,meter_serial_number,billing_period,reading_date,current_reading\n"
            f"{account.account_number},{meter.serial_number},2026-01,2026-01-15,30.000\n"
        ).encode("utf-8")
        batch = ReadingImportService.preview_import(
            io.BytesIO(csv_bytes), "batch_confirm_get.csv", supervisor
        )

        confirm_url = reverse("admin:billing_readingimportbatch_confirm", args=[batch.pk])
        response = client.get(confirm_url)
        assert response.status_code == 200
        assert f"Confirm Reading Import Batch #{batch.pk}".encode("utf-8") in response.content
        assert b"Yes, Confirm Import" in response.content

    def test_confirm_selected_batches_action(self, rf):
        supervisor = SupervisorUserFactory()
        account = WaterAccountFactory(account_number="ACC-ACTION-1", status="active")
        meter = MeterFactory(account=account, serial_number="MTR-ACTION-1", is_active=True)

        csv_bytes = (
            "account_number,meter_serial_number,billing_period,reading_date,current_reading\n"
            f"{account.account_number},{meter.serial_number},2026-01,2026-01-15,30.000\n"
        ).encode("utf-8")

        batch = ReadingImportService.preview_import(
            io.BytesIO(csv_bytes), "batch_action.csv", supervisor
        )

        model_admin = ReadingImportBatchAdmin(ReadingImportBatch, site)
        req = rf.post("/admin/billing/readingimportbatch/")
        req.user = supervisor
        # Mock message_user to avoid session requirement in RequestFactory
        messages_sent = []
        model_admin.message_user = lambda r, msg, level=None: messages_sent.append(msg)

        model_admin.confirm_selected_batches(req, ReadingImportBatch.objects.filter(pk=batch.pk))

        batch.refresh_from_db()
        assert batch.status == ReadingImportBatch.Status.CONFIRMED
        assert any("Confirmed batch" in msg for msg in messages_sent)


@pytest.mark.django_db
class TestMeterReadingAdmin:
    def test_admin_registered(self):
        assert MeterReading in site._registry
        model_admin = site._registry[MeterReading]
        assert isinstance(model_admin, MeterReadingAdmin)

    def test_admin_filters_contract(self):
        """AC 13: Supervisor Admin views filter by batch, period, status, and abnormal flag."""
        model_admin = site._registry[MeterReading]
        assert "batch" in model_admin.list_filter
        assert "billing_period" in model_admin.list_filter
        assert "status" in model_admin.list_filter
        assert "is_abnormal" in model_admin.list_filter

    def test_approve_selected_readings_action(self, rf):
        supervisor = SupervisorUserFactory()
        r1 = MeterReadingFactory(status=MeterReading.Status.PENDING, is_abnormal=False)
        r_abnormal = MeterReadingFactory(status=MeterReading.Status.PENDING, is_abnormal=True)

        model_admin = MeterReadingAdmin(MeterReading, site)
        req = rf.post("/admin/billing/meterreading/")
        req.user = supervisor
        messages_sent = []
        model_admin.message_user = lambda r, msg, level=None: messages_sent.append(msg)

        model_admin.approve_selected_readings(
            req, MeterReading.objects.filter(pk__in=[r1.pk, r_abnormal.pk])
        )

        r1.refresh_from_db()
        r_abnormal.refresh_from_db()
        assert r1.status == MeterReading.Status.APPROVED
        assert r_abnormal.status == MeterReading.Status.PENDING  # Skipped because abnormal!
        assert any("Skipped 1 abnormal reading" in msg for msg in messages_sent)

    def test_hold_selected_readings_action(self, rf):
        supervisor = SupervisorUserFactory()
        r = MeterReadingFactory(status=MeterReading.Status.PENDING)

        model_admin = MeterReadingAdmin(MeterReading, site)
        req = rf.post("/admin/billing/meterreading/")
        req.user = supervisor
        messages_sent = []
        model_admin.message_user = lambda r, msg, level=None: messages_sent.append(msg)

        model_admin.hold_selected_readings(req, MeterReading.objects.filter(pk=r.pk))

        r.refresh_from_db()
        assert r.status == MeterReading.Status.HELD

    def test_reject_selected_readings_action_confirmation_and_apply(self, supervisor_client):
        client, supervisor = supervisor_client
        r = MeterReadingFactory(status=MeterReading.Status.PENDING)

        url = reverse("admin:billing_meterreading_changelist")
        # POST action without apply -> renders confirmation page
        res = client.post(
            url,
            {
                "action": "reject_selected_readings",
                "_selected_action": [r.pk],
            },
        )
        assert res.status_code == 200
        assert b"Reject Meter Readings" in res.content

        # POST action with apply and reason -> applies rejection
        res2 = client.post(
            url,
            {
                "action": "reject_selected_readings",
                "apply": "yes",
                "_selected_action": [r.pk],
                "reason": "Damaged dial glass",
            },
            follow=True,
        )
        assert res2.status_code == 200

        r.refresh_from_db()
        assert r.status == MeterReading.Status.REJECTED
        assert r.rejection_reason == "Damaged dial glass"

    def test_action_permission_denied_for_clerk(self, rf):
        clerk = BillingClerkUserFactory()
        r = MeterReadingFactory(status=MeterReading.Status.PENDING)

        model_admin = MeterReadingAdmin(MeterReading, site)
        req = rf.post("/admin/billing/meterreading/")
        req.user = clerk
        messages_sent = []
        model_admin.message_user = lambda r, msg, level=None: messages_sent.append(msg)

        model_admin.approve_selected_readings(req, MeterReading.objects.filter(pk=r.pk))
        r.refresh_from_db()
        assert r.status == MeterReading.Status.PENDING
        assert any("Permission denied" in msg for msg in messages_sent)
