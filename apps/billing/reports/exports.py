import csv
from datetime import datetime
from typing import Any, Iterable, Optional

from django.db.models import QuerySet
from django.http import HttpResponse

from ..models import (
    Bill,
    MeterReading,
    Payment,
    ReadingImportBatch,
    ReadingImportRow,
    WaterAccount,
)


class ExportService:
    """Service layer for operational CSV reporting and data exports."""

    @staticmethod
    def sanitize_csv_cell(value: Any) -> Any:
        """Prevent CSV formula injection by quoting unsafe leading characters.

        Values starting with '=', '+', '-', '@', tab, or carriage return could trigger
        formula execution in spreadsheet software.
        """
        if value is None:
            return ""
        str_val = str(value)
        if str_val and str_val[0] in ("=", "+", "-", "@", "\t", "\r"):
            return f"'{str_val}"
        return str_val

    @classmethod
    def create_csv_response(
        cls, filename: str, headers: list[str], rows: Iterable[Iterable[Any]]
    ) -> HttpResponse:
        """Create a streaming-ready CSV HttpResponse with sanitized cell values."""
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'

        writer = csv.writer(response)
        writer.writerow(headers)
        for row in rows:
            writer.writerow([cls.sanitize_csv_cell(cell) for cell in row])
        return response

    @classmethod
    def _export(cls, *, queryset, filename: str, headers: list[str], row_extractor):
        """Generic CSV export: iterate queryset, extract rows, return CSV response."""

        def get_rows():
            for obj in queryset.iterator():
                yield row_extractor(obj)

        return cls.create_csv_response(filename, headers, get_rows())

    @classmethod
    def export_bills_to_csv(
        cls,
        queryset: Optional[QuerySet[Bill]] = None,
        billing_period: Optional[str] = None,
        classification: Optional[Any] = None,
    ) -> HttpResponse:
        """Export utility bills filtered by billing period and account classification."""
        if queryset is None:
            queryset = Bill.objects.all()

        if billing_period:
            queryset = queryset.for_period(billing_period)

        if classification:
            queryset = queryset.for_classification(classification)

        queryset = (
            queryset.select_related(
                "account",
                "account__customer",
                "account__classification",
                "tariff",
                "issuing_user",
                "reading",
            )
            .with_balance()
            .order_by("-billing_period", "account__account_number")
        )

        headers = [
            "Bill Number",
            "Account Number",
            "Customer Name",
            "Classification",
            "Billing Period",
            "Current Reading (mÂ³)",
            "Previous Reading (mÂ³)",
            "Consumption (mÂ³)",
            "Amount (PHP)",
            "Paid Amount (PHP)",
            "Remaining Balance (PHP)",
            "Payment Status",
            "Issue Date",
        ]

        period_suffix = f"_{billing_period}" if billing_period else ""
        filename = f"bills_export{period_suffix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        return cls._export(
            queryset=queryset,
            filename=filename,
            headers=headers,
            row_extractor=lambda bill: [
                bill.bill_number,
                bill.account.account_number,
                bill.account.customer.full_name,
                bill.account.classification.name,
                bill.billing_period,
                str(bill.current_reading),
                str(bill.previous_reading),
                str(bill.consumption),
                f"{bill.amount:.2f}",
                f"{bill.total_paid:.2f}",
                f"{bill.remaining_balance:.2f}",
                bill.get_payment_status_display(),
                str(bill.issue_date),
            ],
        )

    @classmethod
    def export_payments_to_csv(
        cls,
        queryset: Optional[QuerySet[Payment]] = None,
        payment_date: Optional[Any] = None,
        date_from: Optional[Any] = None,
        date_to: Optional[Any] = None,
        cashier: Optional[Any] = None,
    ) -> HttpResponse:
        """Export posted payments filtered by payment date and Cashier."""
        if queryset is None:
            queryset = Payment.objects.all()

        if payment_date:
            queryset = queryset.for_date(payment_date)

        if date_from:
            queryset = queryset.filter(payment_date__gte=date_from)

        if date_to:
            queryset = queryset.filter(payment_date__lte=date_to)

        if cashier is not None:
            if hasattr(cashier, "pk"):
                queryset = queryset.for_cashier(cashier)
            elif isinstance(cashier, int) or (isinstance(cashier, str) and cashier.isdigit()):
                queryset = queryset.filter(posting_user_id=int(cashier))
            else:
                queryset = queryset.filter(posting_user__username__iexact=str(cashier))

        queryset = queryset.select_related(
            "bill",
            "bill__account",
            "bill__account__customer",
            "posting_user",
        ).order_by("-payment_date", "-created_at")

        headers = [
            "Receipt Number",
            "Payment Date",
            "Bill Number",
            "Account Number",
            "Customer Name",
            "Amount (PHP)",
            "Cashier",
            "Remarks",
            "Created At",
        ]

        filename = f"payments_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        return cls._export(
            queryset=queryset,
            filename=filename,
            headers=headers,
            row_extractor=lambda payment: [
                payment.receipt_number,
                str(payment.payment_date),
                payment.bill.bill_number if payment.bill else "",
                payment.bill.account.account_number if payment.bill else "",
                payment.bill.account.customer.full_name if payment.bill else "",
                f"{payment.amount:.2f}",
                (
                    payment.posting_user.get_full_name() or payment.posting_user.username
                    if payment.posting_user
                    else ""
                ),
                payment.remarks,
                payment.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            ],
        )

    @classmethod
    def export_outstanding_accounts_to_csv(
        cls,
        queryset: Optional[QuerySet[WaterAccount]] = None,
        classification: Optional[Any] = None,
        barangay: Optional[str] = None,
    ) -> HttpResponse:
        """Export water accounts with outstanding bills or unpaid balances."""
        if queryset is None:
            queryset = WaterAccount.objects.with_outstanding_bills()

        if classification:
            if hasattr(classification, "pk"):
                queryset = queryset.filter(classification=classification)
            elif isinstance(classification, int) or (
                isinstance(classification, str) and classification.isdigit()
            ):
                queryset = queryset.filter(classification_id=int(classification))
            else:
                queryset = queryset.filter(classification__name__iexact=str(classification))

        if barangay:
            queryset = queryset.filter(barangay__iexact=barangay)

        queryset = (
            queryset.select_related("customer", "classification")
            .with_balances()
            .order_by("account_number")
        )

        headers = [
            "Account Number",
            "Customer Name",
            "Classification",
            "Barangay",
            "Address",
            "Status",
            "Total Billed (PHP)",
            "Total Paid (PHP)",
            "Outstanding Balance (PHP)",
            "Unpaid Bills Count",
        ]

        filename = f"outstanding_accounts_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        return cls._export(
            queryset=queryset,
            filename=filename,
            headers=headers,
            row_extractor=lambda account: [
                account.account_number,
                account.customer.full_name,
                account.classification.name,
                account.barangay,
                account.address,
                account.get_status_display(),
                f"{account.total_billed:.2f}",
                f"{account.total_paid:.2f}",
                f"{account.balance:.2f}",
                account.get_unpaid_bills().count(),
            ],
        )

    @classmethod
    def export_import_batch_to_csv(
        cls,
        batch_or_batches: Any,
        status_filter: Optional[str] = None,
    ) -> HttpResponse:
        """Export rows from meter reading CSV import batch(es).

        status_filter can be 'invalid' for error rows, 'valid' for successful rows,
        'abnormal' for rows with abnormal consumption, or None for all rows (import results).
        """
        if isinstance(batch_or_batches, ReadingImportBatch):
            rows = batch_or_batches.rows.all().order_by("row_number")
            file_prefix = f"batch_{batch_or_batches.pk}"
        else:
            batches_list = list(batch_or_batches)
            batch_ids = [b.pk for b in batches_list]
            rows = ReadingImportRow.objects.filter(batch_id__in=batch_ids).order_by(
                "batch_id", "row_number"
            )
            file_prefix = f"batch_{batch_ids[0]}" if len(batch_ids) == 1 else "import_batches"

        if status_filter == "invalid":
            rows = rows.filter(status=ReadingImportRow.Status.INVALID)
            suffix = "invalid_rows"
        elif status_filter == "valid":
            rows = rows.filter(status=ReadingImportRow.Status.VALID)
            suffix = "valid_rows"
        elif status_filter == "abnormal":
            rows = rows.filter(is_abnormal=True)
            suffix = "abnormal_rows"
        else:
            suffix = "import_results"

        headers = [
            "Row Number",
            "Account Number",
            "Meter Serial Number",
            "Billing Period",
            "Reading Date",
            "Current Reading (mÂ³)",
            "Previous Reading (mÂ³)",
            "Consumption (mÂ³)",
            "Is Abnormal",
            "Status",
            "Error Message",
        ]

        filename = f"{file_prefix}_{suffix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        return cls._export(
            queryset=rows,
            filename=filename,
            headers=headers,
            row_extractor=lambda row: [
                row.row_number,
                row.account_number,
                row.meter_serial_number,
                row.billing_period,
                str(row.reading_date) if row.reading_date else "",
                str(row.current_reading) if row.current_reading is not None else "",
                str(row.previous_reading) if row.previous_reading is not None else "",
                str(row.consumption) if row.consumption is not None else "",
                "Yes" if row.is_abnormal else "No",
                row.get_status_display(),
                row.error_message,
            ],
        )

    @classmethod
    def export_abnormal_readings_to_csv(
        cls,
        queryset: Optional[QuerySet[MeterReading]] = None,
        billing_period: Optional[str] = None,
    ) -> HttpResponse:
        """Export abnormal meter readings flagged for supervisor inspection."""
        if queryset is None:
            queryset = MeterReading.objects.filter(is_abnormal=True)
        else:
            queryset = queryset.filter(is_abnormal=True)

        if billing_period:
            queryset = queryset.filter(billing_period=billing_period)

        queryset = queryset.select_related(
            "account",
            "account__customer",
            "meter",
            "submitting_user",
            "reviewed_by",
        ).order_by("-reading_date", "account__account_number")

        headers = [
            "Account Number",
            "Customer Name",
            "Meter Serial Number",
            "Billing Period",
            "Reading Date",
            "Current Reading (mÂ³)",
            "Previous Reading (mÂ³)",
            "Consumption (mÂ³)",
            "Status",
            "Remarks",
            "Submitting User",
            "Reviewed By",
            "Rejection/Hold Reason",
        ]

        filename = f"abnormal_readings_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        return cls._export(
            queryset=queryset,
            filename=filename,
            headers=headers,
            row_extractor=lambda r: [
                r.account.account_number,
                r.account.customer.full_name,
                r.meter.serial_number,
                r.billing_period,
                str(r.reading_date),
                str(r.current_reading),
                str(r.previous_reading),
                str(r.consumption),
                r.get_status_display(),
                r.remarks,
                r.submitting_user.username if r.submitting_user else "",
                r.reviewed_by.username if r.reviewed_by else "",
                r.rejection_reason,
            ],
        )

