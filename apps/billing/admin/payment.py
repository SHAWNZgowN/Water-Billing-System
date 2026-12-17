import logging

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.http import HttpResponseBadRequest, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html

from ..forms import PostPaymentForm
from ..models import Bill, Payment, WaterAccount
from ..permissions import CashierOrAdminMixin, is_cashier_or_admin, is_office_staff
from ..reports import ExportService
from ..services import PaymentService

logger = logging.getLogger(__name__)


@admin.register(Payment)
class PaymentAdmin(CashierOrAdminMixin, admin.ModelAdmin):
    """Admin interface for reviewing posted payments and recording new payments."""

    list_display = (
        "receipt_number",
        "bill_link",
        "account_display",
        "customer_display",
        "amount_display",
        "payment_date",
        "posting_user",
        "receipt_link",
        "created_at",
    )
    list_filter = ("payment_date", "posting_user")
    actions = ["export_selected_payments_csv"]
    search_fields = (
        "receipt_number",
        "bill__bill_number",
        "bill__account__account_number",
        "bill__account__customer__first_name",
        "bill__account__customer__last_name",
        "bill__account__customer__organization_name",
    )
    list_select_related = (
        "bill",
        "bill__account",
        "bill__account__customer",
        "posting_user",
    )
    readonly_fields = (
        "receipt_number",
        "bill_link",
        "account_display",
        "customer_display",
        "amount_display",
        "payment_date",
        "posting_user",
        "remarks",
        "receipt_link",
        "created_at",
        "updated_at",
    )
    ordering = ("-payment_date", "-created_at")
    date_hierarchy = "payment_date"

    @admin.display(description="Amount Paid")
    def amount_display(self, obj):
        return f"₱{obj.amount}"

    @admin.display(description="Bill")
    def bill_link(self, obj):
        if not obj.bill_id:
            return "-"
        url = reverse("admin:billing_bill_change", args=[obj.bill.pk])
        return format_html('<a href="{}">{}</a>', url, obj.bill.bill_number)

    @admin.display(description="Account")
    def account_display(self, obj):
        return obj.bill.account.account_number if obj.bill_id else "-"

    @admin.display(description="Customer")
    def customer_display(self, obj):
        return obj.bill.account.customer.full_name if obj.bill_id else "-"

    @admin.display(description="Receipt")
    def receipt_link(self, obj):
        if not obj.pk:
            return "-"
        url = reverse("payment-receipt", kwargs={"pk": obj.pk})
        return format_html('<a href="{}" target="_blank" class="button">Print Receipt</a>', url)

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "post/",
                self.admin_site.admin_view(self.post_payment_view),
                name="billing_payment_post",
            ),
            path(
                "export/",
                self.admin_site.admin_view(self.export_payments_csv_view),
                name="billing_payment_export_csv",
            ),
        ]
        return custom_urls + urls

    def export_payments_csv_view(self, request):
        """Export payments filtered by payment date and cashier as CSV."""
        if not is_office_staff(request.user):
            raise PermissionDenied("Only office staff members can export payments.")

        payment_date = request.GET.get("payment_date") or request.GET.get("date")
        date_from = request.GET.get("date_from")
        date_to = request.GET.get("date_to")
        cashier = request.GET.get("cashier") or request.GET.get("posting_user")

        try:
            return ExportService.export_payments_to_csv(
                payment_date=payment_date,
                date_from=date_from,
                date_to=date_to,
                cashier=cashier,
            )
        except ValidationError as exc:
            detail = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
            return HttpResponseBadRequest(detail)

    @admin.action(description="Export selected payments to CSV")
    def export_selected_payments_csv(self, request, queryset):
        """Admin action to export selected payments to CSV."""
        if not is_office_staff(request.user):
            self.message_user(request, "Permission denied.", messages.ERROR)
            return
        return ExportService.export_payments_to_csv(queryset=queryset)

    def add_view(self, request, form_url="", extra_context=None):
        """Redirect standard 'Add Payment' to the Cashier Post Payment workflow."""
        return HttpResponseRedirect(reverse("admin:billing_payment_post"))

    def post_payment_view(self, request):
        """Dedicated Cashier posting screen with account lookup and unpaid bills summary."""
        if not is_cashier_or_admin(request.user):
            raise PermissionDenied("Only cashiers or administrators can post payments.")

        account = None
        selected_bill = None
        unpaid_bills = []

        # Parse query params for pre-population or account search
        account_query = request.GET.get("account_search", "").strip()
        account_id = request.GET.get("account_id")
        bill_id = request.GET.get("bill_id")

        if bill_id:
            selected_bill = (
                Bill.objects.filter(pk=bill_id)
                .select_related("account", "account__customer")
                .first()
            )
            if selected_bill:
                account = selected_bill.account

        if not account and account_id:
            account = WaterAccount.objects.filter(pk=account_id).select_related("customer").first()

        if not account and account_query:
            account = (
                WaterAccount.objects.filter(account_number__iexact=account_query)
                .select_related("customer")
                .first()
            )

        if account:
            unpaid_bills = list(account.get_unpaid_bills())

        if request.method == "POST":
            form = PostPaymentForm(request.POST, account=account)
            if form.is_valid():
                bill = form.cleaned_data["bill"]
                amount = form.cleaned_data["amount"]
                receipt_number = form.cleaned_data["receipt_number"]
                payment_date = form.cleaned_data["payment_date"]
                remarks = form.cleaned_data.get("remarks", "")
                try:
                    payment = PaymentService.post_payment(
                        bill=bill,
                        amount=amount,
                        receipt_number=receipt_number,
                        user=request.user,
                        payment_date=payment_date,
                        remarks=remarks,
                    )
                    self.message_user(
                        request,
                        (
                            f"Payment OR #{payment.receipt_number} of ₱{payment.amount} "
                            f"successfully posted for bill {bill.bill_number}."
                        ),
                        messages.SUCCESS,
                    )
                    return HttpResponseRedirect(reverse("admin:billing_payment_changelist"))
                except ValidationError as exc:
                    self.message_user(request, f"Payment posting failed: {exc}", messages.ERROR)
                except IntegrityError:
                    self.message_user(
                        request,
                        "Payment posting failed: Official receipt number already exists "
                        "or conflicted with another payment.",
                        messages.ERROR,
                    )
                except Exception as exc:
                    logger.exception("Unexpected error posting payment: %s", exc)
                    self.message_user(
                        request,
                        f"Unexpected error posting payment: {exc}",
                        messages.ERROR,
                    )
        else:
            initial_data = {}
            if selected_bill:
                initial_data["bill"] = selected_bill.pk
                initial_data["amount"] = selected_bill.remaining_balance
            form = PostPaymentForm(initial=initial_data, account=account)

        context = {
            **self.admin_site.each_context(request),
            "title": "Post Water Bill Payment",
            "form": form,
            "opts": self.model._meta,
            "account": account,
            "unpaid_bills": unpaid_bills,
            "selected_bill": selected_bill,
            "account_query": account_query,
        }
        return TemplateResponse(
            request,
            "admin/billing/payment/post_payment.html",
            context,
        )
