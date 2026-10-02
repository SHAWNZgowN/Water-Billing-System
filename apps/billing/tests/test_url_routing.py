import pytest
from django.urls import reverse


@pytest.mark.django_db
class TestUrlRouting:
    """Route names and paths must be unchanged after regrouping the views package."""

    def test_smoke_paths(self):
        assert reverse("api-smoke") == "/api/v1/"
        assert reverse("plumber-smoke") == "/api/v1/plumber/smoke/"

    def test_token_paths(self):
        assert reverse("token-obtain-pair") == "/api/v1/token/"
        assert reverse("token-refresh") == "/api/v1/token/refresh/"

    def test_plumber_submission_paths(self):
        assert reverse("plumber-submission") == "/api/v1/plumber/submission/"
        assert reverse("plumber-readings") == "/api/v1/plumber/readings/"
        assert (
            reverse("plumber-reading-image", kwargs={"reading_id": 7})
            == "/api/v1/plumber/readings/7/image/"
        )

    def test_billing_read_paths(self):
        assert reverse("bill-statement", kwargs={"pk": 3}) == "/api/v1/bills/3/statement/"
        assert (
            reverse("account-unpaid-bills", kwargs={"account_number": "ACC-1"})
            == "/api/v1/accounts/ACC-1/unpaid-bills/"
        )

    def test_payment_paths(self):
        assert reverse("payment-list") == "/api/v1/payments/"
        assert reverse("payment-receipt", kwargs={"pk": 5}) == "/api/v1/payments/5/receipt/"
