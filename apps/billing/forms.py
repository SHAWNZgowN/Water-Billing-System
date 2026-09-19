from django import forms


class ReadingImportUploadForm(forms.Form):
    """Form for uploading an offline CSV meter-reading file."""

    file = forms.FileField(
        label="CSV File",
        help_text="Upload the monthly meter-reading CSV file (.csv).",
        widget=forms.FileInput(attrs={"accept": ".csv"}),
    )
    notes = forms.CharField(
        label="Notes / Remarks",
        required=False,
        widget=forms.Textarea(
            attrs={"rows": 3, "placeholder": "Optional import notes or route details"}
        ),
    )


class RejectReadingsForm(forms.Form):
    """Form for supervisor rejection reason when rejecting meter readings."""

    reason = forms.CharField(
        label="Rejection Reason",
        required=True,
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "placeholder": "Specify the reason this reading is unusable or rejected",
            }
        ),
        help_text="A clear reason is required to reject meter readings.",
    )


class GenerateBillsForm(forms.Form):
    """Form for selecting a monthly billing period to generate bills."""

    billing_period = forms.CharField(
        max_length=7,
        label="Billing Period",
        help_text="Enter billing period in YYYY-MM format (e.g. 2026-01).",
        widget=forms.TextInput(attrs={"placeholder": "YYYY-MM"}),
    )

    def clean_billing_period(self):
        period = self.cleaned_data["billing_period"].strip()
        import re

        if not re.match(r"^\d{4}-(0[1-9]|1[0-2])$", period):
            raise forms.ValidationError("Billing period must be in YYYY-MM format.")
        return period


class PostPaymentForm(forms.Form):
    """Form for cashiers to post full or partial utility bill payments."""

    bill = forms.ModelChoiceField(
        queryset=None,  # Populated dynamically in __init__
        label="Bill to Pay",
        help_text="Select an outstanding bill with a remaining balance.",
    )
    amount = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=0.01,
        label="Payment Amount (₱)",
        help_text="Enter amount in PHP (must be greater than 0 and cannot exceed balance).",
        widget=forms.NumberInput(attrs={"step": "0.01", "placeholder": "0.00"}),
    )
    receipt_number = forms.CharField(
        max_length=50,
        label="Official Receipt / Reference #",
        help_text="Unique official receipt (OR) or payment reference number.",
        widget=forms.TextInput(attrs={"placeholder": "OR-2026-0001"}),
    )
    payment_date = forms.DateField(
        label="Payment Date",
        help_text="Date the payment was received.",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    remarks = forms.CharField(
        label="Notes / Remarks",
        required=False,
        widget=forms.Textarea(
            attrs={"rows": 2, "placeholder": "Optional payment remarks or check details"}
        ),
    )

    def __init__(self, *args, account=None, **kwargs):
        from datetime import date

        from .models import Bill

        super().__init__(*args, **kwargs)

        qs = Bill.objects.filter(
            payment_status__in=[Bill.PaymentStatus.UNPAID, Bill.PaymentStatus.PARTIALLY_PAID]
        ).select_related("account", "account__customer")

        if account is not None:
            qs = qs.filter(account=account)

        self.fields["bill"].queryset = qs
        if not self.initial.get("payment_date"):
            self.initial["payment_date"] = date.today()

    def clean_receipt_number(self):
        receipt = self.cleaned_data["receipt_number"].strip()
        if not receipt:
            raise forms.ValidationError("Official receipt number cannot be blank.")
        from .models import Payment

        if Payment.objects.filter(receipt_number=receipt).exists():
            raise forms.ValidationError(f"Payment with receipt number '{receipt}' already exists.")
        return receipt

    def clean(self):
        cleaned_data = super().clean()
        bill = cleaned_data.get("bill")
        amount = cleaned_data.get("amount")

        if bill and amount:
            if amount > bill.remaining_balance:
                self.add_error(
                    "amount",
                    f"Payment amount ₱{amount} exceeds remaining bill balance of "
                    f"₱{bill.remaining_balance}.",
                )
        return cleaned_data
