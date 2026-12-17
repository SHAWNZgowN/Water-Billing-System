"""Tests for Issue #87: bounded query modules, pagination, streaming CSV exports,
Admin/form/export N+1 elimination (N=10 vs N=40), and schema index optimization.
"""

from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.http import StreamingHttpResponse
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APIClient

from apps.billing.admin.reading_import import BoundedReadingImportRowFormSet
from apps.billing.forms import PostPaymentForm
from apps.billing.models import Bill, MeterReading, RouteAssignment
from apps.billing.queries import (
    build_worklist_entries,
    filter_reading_history,
    filter_worklist_assignments,
    get_reading_history_entry,
    get_worklist_assignment,
    reading_to_dict,
)
from apps.billing.reports import ExportService
from apps.billing.services import WaterAccountService
from apps.billing.services.reading_evaluation import bulk_previous_approved_readings
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    AdministratorUserFactory,
    BillFactory,
    CashierUserFactory,
    MeterFactory,
    MeterReadingFactory,
    PaymentFactory,
    PlumberUserFactory,
    ReadingImportBatchFactory,
    ReadingImportRowFactory,
    RouteAssignmentFactory,
    RouteFactory,
    RouteStopFactory,
    SupervisorUserFactory,
    TariffBracketFactory,
    TariffFactory,
    WaterAccountFactory,
)


def _count_queries(fn):
    with CaptureQueriesContext(connection) as ctx:
        result = fn()
    return len(ctx), result


# ---------------------------------------------------------------------------
# 1. Plain-Python worklist & history query modules + bounded prior-reading query
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestPlainPythonQueryModules:
    def test_worklist_query_isolation_filtering_and_projection(self):
        plumber1 = PlumberUserFactory(username="q_plumber_1")
        plumber2 = PlumberUserFactory(username="q_plumber_2")
        admin = AdministratorUserFactory(username="q_admin")

        route1 = RouteFactory(name="Alpha Route", code="R-A1")
        route2 = RouteFactory(name="Beta Route", code="R-B2")
        acc1 = WaterAccountFactory(account_number="ACC-Q-01", status="active")
        meter1 = MeterFactory(account=acc1, initial_reading=Decimal("10.000"), is_active=True)
        RouteStopFactory(route=route1, account=acc1, meter=meter1, sequence=1, is_active=True)

        a1 = RouteAssignmentFactory(
            route=route1,
            reader=plumber1,
            billing_period="2026-06",
            status=RouteAssignment.Status.ACTIVE,
        )
        a2 = RouteAssignmentFactory(
            route=route2,
            reader=plumber2,
            billing_period="2026-06",
            status=RouteAssignment.Status.ACTIVE,
        )

        # Plumber sees only own assignment; reader_id is ignored
        qs = filter_worklist_assignments(user=plumber1, reader_id=plumber2.pk)
        assert list(qs) == [a1]
        assert get_worklist_assignment(user=plumber1, assignment_id=a2.pk) is None
        assert get_worklist_assignment(user=plumber1, assignment_id=a1.pk) == a1

        # Admin sees both and can filter by reader_id
        assert set(filter_worklist_assignments(user=admin)) >= {a1, a2}
        assert list(filter_worklist_assignments(user=admin, reader_id=plumber2.pk)) == [a2]

        # Projection builds without HTTP (from prefetched queryset)
        entries = build_worklist_entries(qs)
        assert len(entries) == 1
        assert entries[0]["assignment_id"] == a1.pk
        assert entries[0]["stops"][0]["previous_reading"] == Decimal("10.000")

        # Invalid filters raise ValueError
        with pytest.raises(ValueError, match="billing period"):
            filter_worklist_assignments(user=plumber1, billing_period="2026-13")
        with pytest.raises(ValueError, match="status"):
            filter_worklist_assignments(user=plumber1, status="bogus")
        with pytest.raises(ValueError, match="reader_id"):
            filter_worklist_assignments(user=admin, reader_id="abc")

    def test_history_query_isolation_filtering_and_projection(self):
        plumber1 = PlumberUserFactory(username="qh_plumber_1")
        plumber2 = PlumberUserFactory(username="qh_plumber_2")
        supervisor = SupervisorUserFactory(username="qh_supervisor")

        r1 = MeterReadingFactory(submitting_user=plumber1, billing_period="2026-05")
        r2 = MeterReadingFactory(submitting_user=plumber2, billing_period="2026-05")

        assert list(filter_reading_history(user=plumber1, reader_id=plumber2.pk)) == [r1]
        assert get_reading_history_entry(user=plumber1, reading_id=r2.pk) is None
        assert get_reading_history_entry(user=plumber1, reading_id=r1.pk) == r1
        assert list(filter_reading_history(user=supervisor, reader_id=plumber2.pk)) == [r2]

        projected = reading_to_dict(r1)
        assert projected["reading_id"] == r1.pk
        assert projected["account_number"] == r1.account.account_number

        with pytest.raises(ValueError, match="billing period"):
            filter_reading_history(user=plumber1, billing_period="bad")
        with pytest.raises(ValueError, match="status"):
            filter_reading_history(user=plumber1, status="unknown")

    def test_bulk_previous_approved_readings_uses_single_bounded_query(self):
        acc = WaterAccountFactory(status="active")
        meter = MeterFactory(account=acc, initial_reading=Decimal("0.000"), is_active=True)

        # Seed 12 months of historical approved readings + 1 rejected + 1 future
        for month in range(1, 13):
            MeterReadingFactory(
                account=acc,
                meter=meter,
                billing_period=f"2025-{month:02d}",
                reading_date=date(2025, month, 15),
                current_reading=Decimal(f"{month * 10}.000"),
                previous_reading=Decimal(f"{(month - 1) * 10}.000"),
                consumption=Decimal("10.000"),
                status=MeterReading.Status.APPROVED,
            )
        MeterReadingFactory(
            account=acc,
            meter=meter,
            billing_period="2026-01",
            reading_date=date(2026, 1, 15),
            current_reading=Decimal("130.000"),
            previous_reading=Decimal("120.000"),
            consumption=Decimal("10.000"),
            status=MeterReading.Status.REJECTED,
            rejection_reason="Blurry photo",
        )

        q_count, result = _count_queries(
            lambda: bulk_previous_approved_readings([acc.pk], "2026-02", meter_ids=[meter.pk])
        )
        assert q_count == 1
        assert result == {(acc.pk, meter.pk): Decimal("120.000")}


# ---------------------------------------------------------------------------
# 2. Pagination on API list endpoints (keeping mobile v1 compatibility)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestAPIPagination:
    def test_payments_api_list_is_paginated(self):
        cashier = CashierUserFactory()
        for _ in range(5):
            PaymentFactory(posting_user=cashier)

        client = APIClient()
        client.force_authenticate(user=cashier)

        resp = client.get(reverse("payment-list"), {"page": 1, "page_size": 2})
        assert resp.status_code == 200
        body = resp.json()
        assert body["count"] == 5
        assert len(body["results"]) == 2
        assert body["next"] is not None
        assert body["previous"] is None

    def test_mobile_v1_worklist_and_history_paginate_as_v1_arrays(self):
        plumber = PlumberUserFactory()
        for idx in range(3):
            route = RouteFactory(name=f"Route P{idx}", code=f"RP-{idx}")
            RouteAssignmentFactory(
                route=route,
                reader=plumber,
                billing_period=f"2026-0{idx + 1}",
                status=RouteAssignment.Status.ACTIVE,
            )
            MeterReadingFactory(submitting_user=plumber, billing_period=f"2026-0{idx + 1}")

        client = APIClient()
        client.force_authenticate(user=plumber)

        wl = client.get(reverse("plumber-worklist"), {"limit": 2, "offset": 1})
        assert wl.status_code == 200
        assert isinstance(wl.json(), list)
        assert len(wl.json()) == 2
        assert wl["X-Total-Count"] == "3"
        assert wl["X-Limit"] == "2"
        assert wl["X-Offset"] == "1"

        hist = client.get(reverse("plumber-readings"), {"limit": 2, "offset": 0})
        assert hist.status_code == 200
        assert isinstance(hist.json(), list)
        assert len(hist.json()) == 2
        assert hist["X-Total-Count"] == "3"

        # Invalid limit / offset return 400
        assert client.get(reverse("plumber-worklist"), {"limit": 0}).status_code == 400
        assert client.get(reverse("plumber-worklist"), {"limit": 500}).status_code == 400
        assert client.get(reverse("plumber-readings"), {"offset": -1}).status_code == 400
        assert client.get(reverse("plumber-readings"), {"limit": "abc"}).status_code == 400


# ---------------------------------------------------------------------------
# 3. Hardened & streaming CSV exports
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestHardenedStreamingCSVExports:
    def test_csv_exports_stream_with_clean_utf8_headers(self):
        r = MeterReadingFactory(
            billing_period="2026-05",
            status=MeterReading.Status.APPROVED,
            is_abnormal=True,
        )
        BillFactory(account=r.account, reading=r, billing_period="2026-05")
        batch = ReadingImportBatchFactory()
        ReadingImportRowFactory(batch=batch, row_number=1)

        for resp in (
            ExportService.export_bills_to_csv(billing_period="2026-05"),
            ExportService.export_abnormal_readings_to_csv(billing_period="2026-05"),
            ExportService.export_import_batch_to_csv(batch),
        ):
            assert isinstance(resp, StreamingHttpResponse)
            text = resp.getvalue().decode("utf-8")
            assert "m³" in text
            assert "mÂ³" not in text

    def test_formula_injection_and_filename_sanitization(self):
        # Leading whitespace and newlines before formula triggers must be neutralized
        for payload in (
            "=1+1",
            "   =SUM(A1:A2)",
            "\n=cmd|' /C calc'!A0",
            "\r\n+1+1",
            " \t-2+3",
            "  @SUM(1,2)",
            "\tplain",
            "\nplain",
        ):
            sanitized = ExportService.sanitize_csv_cell(payload)
            assert sanitized.startswith("'"), f"Failed to neutralize {payload!r}"

        assert ExportService.sanitize_csv_cell("Normal Name") == "Normal Name"

        # Filename injection attempts
        bad_name = 'evil"; filename="pwned.exe\r\nX-Injected: yes'
        resp = ExportService.create_csv_response(bad_name, ["Col"], [["val"]])
        disposition = resp["Content-Disposition"]
        assert "\r" not in disposition
        assert "\n" not in disposition
        assert disposition.count('"') == 2
        assert disposition.endswith('.csv"')

    def test_strict_period_and_date_validation_in_exports_and_admin_views(self, client):
        with pytest.raises(ValidationError):
            ExportService.export_bills_to_csv(billing_period="2026-13")
        with pytest.raises(ValidationError):
            ExportService.export_abnormal_readings_to_csv(billing_period="2026-01;evil")
        with pytest.raises(ValidationError):
            ExportService.export_payments_to_csv(payment_date="2026-02-30")
        with pytest.raises(ValidationError):
            ExportService.export_payments_to_csv(date_from="not-a-date")
        with pytest.raises(ValidationError):
            ExportService.export_payments_to_csv(date_from="2026-03-10", date_to="2026-03-01")

        admin = AdministratorUserFactory()
        client.force_login(admin)

        assert (
            client.get(
                f"{reverse('admin:billing_bill_export_csv')}?billing_period=2026-99"
            ).status_code
            == 400
        )
        assert (
            client.get(
                f"{reverse('admin:billing_meterreading_export_abnormal')}?billing_period=bad"
            ).status_code
            == 400
        )
        assert (
            client.get(
                f"{reverse('admin:billing_payment_export_csv')}?payment_date=bad-date"
            ).status_code
            == 400
        )
        assert (
            client.get(
                f"{reverse('admin:billing_payment_export_csv')}?date_from=2026-05-10&date_to=2026-05-01"
            ).status_code
            == 400
        )


# ---------------------------------------------------------------------------
# 4. N+1 & unbounded UI load elimination (N=10 vs N=40 query assertions)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestAdminAndExportQueryScaling:
    def _seed_admin_objects(self, count: int, prefix: str):
        classification = AccountClassificationFactory(name=f"Class-{prefix}")
        for i in range(count):
            acc = WaterAccountFactory(
                account_number=f"ACC-{prefix}-{i:03d}",
                classification=classification,
                status="active",
            )
            meter = MeterFactory(account=acc, serial_number=f"MTR-{prefix}-{i:03d}")
            reading = MeterReadingFactory(
                account=acc,
                meter=meter,
                billing_period="2026-01",
                status=MeterReading.Status.APPROVED,
            )
            tariff = TariffFactory(
                classification=classification,
                name=f"Tariff-{prefix}-{i:03d}",
                effective_date=date(2000 + (i // 12), (i % 12) + 1, 1),
                end_date=date(2000 + (i // 12), (i % 12) + 1, 28),
            )
            TariffBracketFactory(
                tariff=tariff,
                tier_order=1,
                lower_bound=Decimal("0.000"),
                upper_bound=None,
                rate=Decimal("10.00"),
            )
            bill = BillFactory(
                account=acc,
                reading=reading,
                tariff=tariff,
                billing_period="2026-01",
                amount=Decimal("200.00"),
                payment_status=Bill.PaymentStatus.UNPAID,
            )
            PaymentFactory(bill=bill, amount=Decimal("50.00"))
            route = RouteFactory(name=f"Route-{prefix}-{i:03d}", code=f"R-{prefix}-{i:03d}")
            RouteStopFactory(route=route, account=acc, meter=meter, sequence=1)

    def test_admin_changelists_and_exports_constant_queries_n10_vs_n40(self, client):
        admin = AdministratorUserFactory(username="scale_admin")
        client.force_login(admin)

        self._seed_admin_objects(10, "A")

        urls = [
            reverse("admin:billing_bill_changelist"),
            reverse("admin:billing_wateraccount_changelist"),
            reverse("admin:billing_meterreading_changelist"),
            reverse("admin:billing_routestop_changelist"),
            reverse("admin:billing_route_changelist"),
            reverse("admin:billing_tariff_changelist"),
            f"{reverse('admin:billing_wateraccount_inquiry')}?q=ACC-&list=1",
        ]

        counts_10 = {}
        for url in urls:
            q_count, resp = _count_queries(lambda u=url: client.get(u))
            assert resp.status_code == 200, url
            counts_10[url] = q_count

        q_export_10, exp_10 = _count_queries(
            lambda: ExportService.export_outstanding_accounts_to_csv().getvalue()
        )
        assert b"ACC-A-000" in exp_10

        # Add 30 more objects (total N=40)
        self._seed_admin_objects(30, "B")

        for url in urls:
            q_count, resp = _count_queries(lambda u=url: client.get(u))
            assert resp.status_code == 200, url
            assert q_count == counts_10[url], (
                f"Query count grew at N=40 for {url}: {counts_10[url]} -> {q_count}"
            )

        q_export_40, exp_40 = _count_queries(
            lambda: ExportService.export_outstanding_accounts_to_csv().getvalue()
        )
        assert b"ACC-B-000" in exp_40
        assert q_export_40 == q_export_10, (
            f"Outstanding accounts export queries grew at N=40: {q_export_10} -> {q_export_40}"
        )

    def test_post_payment_form_does_not_load_all_bills_without_account(self):
        for _ in range(15):
            BillFactory(payment_status=Bill.PaymentStatus.UNPAID)

        q_count, form = _count_queries(lambda: PostPaymentForm(account=None))
        assert q_count == 0
        assert list(form.fields["bill"].queryset) == []

        # Rendering the bill field executes 0 queries
        render_queries, html = _count_queries(lambda: str(form["bill"]))
        assert render_queries == 0
        assert "<option" in html

    def test_reading_import_row_inline_is_bounded(self, client):
        admin_user = AdministratorUserFactory(username="inline_admin")
        client.force_login(admin_user)

        batch = ReadingImportBatchFactory(uploader=admin_user)
        for i in range(1, 130):
            ReadingImportRowFactory(batch=batch, row_number=i)

        url = reverse("admin:billing_readingimportbatch_change", args=[batch.pk])
        resp = client.get(url)
        assert resp.status_code == 200
        inline_formsets = resp.context["inline_admin_formsets"]
        row_formset = inline_formsets[0].formset
        assert len(row_formset.forms) == BoundedReadingImportRowFormSet.max_inline_rows

    def test_customer_inquiry_search_is_bounded(self):
        for i in range(60):
            WaterAccountFactory(account_number=f"ACC-BOUND-{i:03d}")

        results = list(WaterAccountService.search_accounts("ACC-BOUND-"))
        assert len(results) == 50
