import uuid
from decimal import Decimal

import pytest
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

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


def _assign_reader(plumber, account, meter, periods):
    route = RouteFactory()
    RouteStopFactory(route=route, account=account, meter=meter, sequence=1)
    for period in periods:
        RouteAssignmentFactory(route=route, reader=plumber, billing_period=period)
    return route


@pytest.fixture
def plumber_user():
    return PlumberUserFactory(username="plumber_throttle_1", password="securepassword123")


@pytest.fixture
def other_plumber_user():
    return PlumberUserFactory(username="plumber_throttle_2", password="securepassword123")


@pytest.fixture
def setup_reading_environment(db, plumber_user, other_plumber_user):
    classification = AccountClassificationFactory(name="Residential Throttle")
    tariff = TariffFactory(
        classification=classification,
        name="Residential Throttle 2026",
        base_charge=Decimal("50.00"),
    )
    TariffBracketFactory(
        tariff=tariff,
        tier_order=1,
        lower_bound=Decimal("0.000"),
        upper_bound=Decimal("10.000"),
        rate=Decimal("15.00"),
    )
    account = WaterAccountFactory(
        account_number="ACC-THROTTLE-01",
        classification=classification,
    )
    meter = MeterFactory(
        serial_number="MTR-THROTTLE-01",
        account=account,
        initial_reading=Decimal("10.000"),
    )
    periods = [f"2026-{m:02d}" for m in range(1, 13)]
    _assign_reader(plumber_user, account, meter, periods)
    _assign_reader(other_plumber_user, account, meter, periods)
    return {
        "classification": classification,
        "tariff": tariff,
        "account": account,
        "meter": meter,
    }


@pytest.mark.django_db
class TestThrottlingSuite:
    """Rigorous tests verifying DRF throttling across JWT and Plumber endpoints."""

    @pytest.fixture(autouse=True)
    def clean_cache(self):
        cache.clear()
        yield
        cache.clear()

    @override_settings(
        REST_FRAMEWORK={
            "DEFAULT_AUTHENTICATION_CLASSES": [
                "rest_framework.authentication.SessionAuthentication",
            ],
            "DEFAULT_PERMISSION_CLASSES": [
                "rest_framework.permissions.IsAuthenticated",
            ],
            "DEFAULT_THROTTLE_CLASSES": [],
            "DEFAULT_THROTTLE_RATES": {
                "auth_token": "3/minute",
                "plumber_submission": "120/hour",
            },
        }
    )
    def test_token_obtain_endpoint_throttled_per_ip(self, plumber_user):
        """Verify JWT login endpoint enforces rate throttling per client IP."""
        client = APIClient()
        url = reverse("token-obtain-pair")
        payload = {"username": plumber_user.username, "password": "securepassword123"}

        # First 3 requests succeed within the allowed burst rate of 3/minute
        for _ in range(3):
            resp = client.post(url, payload, format="json")
            assert resp.status_code == status.HTTP_200_OK
            assert "access" in resp.json()

        # 4th request exceeds the configured limit and must be throttled
        resp = client.post(url, payload, format="json")
        assert resp.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        data = resp.json()
        assert "Request was throttled" in data.get("detail", "")
        assert "Retry-After" in resp.headers

    @override_settings(
        REST_FRAMEWORK={
            "DEFAULT_AUTHENTICATION_CLASSES": [
                "rest_framework.authentication.SessionAuthentication",
            ],
            "DEFAULT_PERMISSION_CLASSES": [
                "rest_framework.permissions.IsAuthenticated",
            ],
            "DEFAULT_THROTTLE_CLASSES": [],
            "DEFAULT_THROTTLE_RATES": {
                "auth_token": "2/minute",
                "plumber_submission": "120/hour",
            },
        }
    )
    def test_token_refresh_endpoint_throttled_per_ip(self):
        """Verify JWT refresh endpoint enforces rate throttling per client IP."""
        client = APIClient()
        url = reverse("token-refresh")
        payload = {"refresh": "dummy-refresh-token-value"}

        # First 2 requests proceed through to serializer validation (returns 401 for dummy token)
        for _ in range(2):
            resp = client.post(url, payload, format="json")
            assert resp.status_code == status.HTTP_401_UNAUTHORIZED

        # 3rd request is blocked at throttle layer before serializer execution
        resp = client.post(url, payload, format="json")
        assert resp.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        assert "Request was throttled" in resp.json().get("detail", "")

    @override_settings(
        REST_FRAMEWORK={
            "DEFAULT_AUTHENTICATION_CLASSES": [
                "rest_framework.authentication.SessionAuthentication",
            ],
            "DEFAULT_PERMISSION_CLASSES": [
                "rest_framework.permissions.IsAuthenticated",
            ],
            "DEFAULT_THROTTLE_CLASSES": [],
            "DEFAULT_THROTTLE_RATES": {
                "auth_token": "20/minute",
                "plumber_submission": "3/hour",
            },
        }
    )
    def test_plumber_submission_throttled_per_user_and_isolated(
        self, setup_reading_environment, plumber_user, other_plumber_user
    ):
        """Verify plumber reading submissions enforce rate throttling per authenticated user

        and do not throttle unrelated plumbers.
        """
        account = setup_reading_environment["account"]
        meter = setup_reading_environment["meter"]

        # Authenticate plumber 1
        client1 = APIClient()
        token_resp1 = client1.post(
            reverse("token-obtain-pair"),
            {"username": plumber_user.username, "password": "securepassword123"},
            format="json",
        )
        assert token_resp1.status_code == status.HTTP_200_OK
        client1.credentials(HTTP_AUTHORIZATION=f"Bearer {token_resp1.json()['access']}")

        # Authenticate plumber 2
        client2 = APIClient()
        token_resp2 = client2.post(
            reverse("token-obtain-pair"),
            {"username": other_plumber_user.username, "password": "securepassword123"},
            format="json",
        )
        assert token_resp2.status_code == status.HTTP_200_OK
        client2.credentials(HTTP_AUTHORIZATION=f"Bearer {token_resp2.json()['access']}")

        submit_url = reverse("plumber-submission")

        # Plumber 1 submits 3 readings for distinct periods (allowed within 3/hour limit)
        for i, period in enumerate(["2026-01", "2026-02", "2026-03"], start=1):
            reading_val = str(10.000 + i * 5.0)
            payload = {
                "account_number": account.account_number,
                "meter_serial_number": meter.serial_number,
                "billing_period": period,
                "reading_date": f"2026-0{i}-15",
                "current_reading": reading_val,
                "client_submission_id": str(uuid.uuid4()),
            }
            resp = client1.post(submit_url, payload, format="json")
            assert resp.status_code == status.HTTP_201_CREATED

        # 4th submission by plumber 1 must be throttled
        payload_4th = {
            "account_number": account.account_number,
            "meter_serial_number": meter.serial_number,
            "billing_period": "2026-04",
            "reading_date": "2026-04-15",
            "current_reading": "35.000",
            "client_submission_id": str(uuid.uuid4()),
        }
        resp1_throttled = client1.post(submit_url, payload_4th, format="json")
        assert resp1_throttled.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        assert "Request was throttled" in resp1_throttled.json().get("detail", "")

        # Plumber 2 (distinct user) must NOT be throttled and can submit successfully
        resp2 = client2.post(submit_url, payload_4th, format="json")
        assert resp2.status_code == status.HTTP_201_CREATED
        assert resp2.json()["status"] == "pending"

    @override_settings(
        REST_FRAMEWORK={
            "DEFAULT_AUTHENTICATION_CLASSES": [
                "rest_framework.authentication.SessionAuthentication",
            ],
            "DEFAULT_PERMISSION_CLASSES": [
                "rest_framework.permissions.IsAuthenticated",
            ],
            "DEFAULT_THROTTLE_CLASSES": [],
            "DEFAULT_THROTTLE_RATES": {
                "auth_token": "20/minute",
                "plumber_submission": "2/hour",
            },
        }
    )
    def test_submission_alias_endpoint_shares_user_throttle(
        self, setup_reading_environment, plumber_user
    ):
        """Verify /api/v1/plumber/submission/ and /api/v1/plumber/readings/ share user throttle."""
        account = setup_reading_environment["account"]
        meter = setup_reading_environment["meter"]

        client = APIClient()
        token_resp = client.post(
            reverse("token-obtain-pair"),
            {"username": plumber_user.username, "password": "securepassword123"},
            format="json",
        )
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token_resp.json()['access']}")

        # 1st request via /plumber/submission/
        resp1 = client.post(
            reverse("plumber-submission"),
            {
                "account_number": account.account_number,
                "meter_serial_number": meter.serial_number,
                "billing_period": "2026-05",
                "reading_date": "2026-05-15",
                "current_reading": "15.000",
                "client_submission_id": str(uuid.uuid4()),
            },
            format="json",
        )
        assert resp1.status_code == status.HTTP_201_CREATED

        # 2nd request via /plumber/readings/
        resp2 = client.post(
            reverse("plumber-readings"),
            {
                "account_number": account.account_number,
                "meter_serial_number": meter.serial_number,
                "billing_period": "2026-06",
                "reading_date": "2026-06-15",
                "current_reading": "20.000",
                "client_submission_id": str(uuid.uuid4()),
            },
            format="json",
        )
        assert resp2.status_code == status.HTTP_201_CREATED

        # 3rd request via either alias is throttled
        resp3 = client.post(
            reverse("plumber-readings"),
            {
                "account_number": account.account_number,
                "meter_serial_number": meter.serial_number,
                "billing_period": "2026-07",
                "reading_date": "2026-07-15",
                "current_reading": "25.000",
                "client_submission_id": str(uuid.uuid4()),
            },
            format="json",
        )
        assert resp3.status_code == status.HTTP_429_TOO_MANY_REQUESTS

    @pytest.mark.parametrize(
        "num_proxies,xff_template",
        [
            (0, "198.51.100.{i}"),
            (1, "198.51.100.{i}, 203.0.113.10"),
        ],
    )
    def test_spoofed_xff_cannot_bypass_jwt_login_or_refresh_throttle(
        self, plumber_user, num_proxies, xff_template
    ):
        """Rotating spoofed X-Forwarded-For headers cannot bypass JWT throttles."""
        with override_settings(
            REST_FRAMEWORK={
                "DEFAULT_AUTHENTICATION_CLASSES": [
                    "rest_framework.authentication.SessionAuthentication",
                ],
                "DEFAULT_PERMISSION_CLASSES": [
                    "rest_framework.permissions.IsAuthenticated",
                ],
                "DEFAULT_THROTTLE_CLASSES": [],
                "DEFAULT_THROTTLE_RATES": {
                    "auth_token": "2/minute",
                    "plumber_submission": "120/hour",
                },
                "NUM_PROXIES": num_proxies,
            }
        ):
            client = APIClient()
            login_url = reverse("token-obtain-pair")
            refresh_url = reverse("token-refresh")
            login_payload = {"username": plumber_user.username, "password": "securepassword123"}

            # 2 login requests with rotating spoofed XFF exhaust the 2/minute bucket
            for i in range(2):
                resp = client.post(
                    login_url,
                    login_payload,
                    format="json",
                    REMOTE_ADDR="10.0.0.5",
                    HTTP_X_FORWARDED_FOR=xff_template.format(i=i + 1),
                )
                assert resp.status_code == status.HTTP_200_OK

            # 3rd login with a new spoofed XFF is still throttled
            resp_login_blocked = client.post(
                login_url,
                login_payload,
                format="json",
                REMOTE_ADDR="10.0.0.5",
                HTTP_X_FORWARDED_FOR=xff_template.format(i=99),
            )
            assert resp_login_blocked.status_code == status.HTTP_429_TOO_MANY_REQUESTS

            # Clear cache and verify refresh endpoint is equally resistant
            cache.clear()
            for i in range(2):
                resp = client.post(
                    refresh_url,
                    {"refresh": "dummy-refresh-token"},
                    format="json",
                    REMOTE_ADDR="10.0.0.5",
                    HTTP_X_FORWARDED_FOR=xff_template.format(i=i + 10),
                )
                assert resp.status_code == status.HTTP_401_UNAUTHORIZED

            resp_refresh_blocked = client.post(
                refresh_url,
                {"refresh": "dummy-refresh-token"},
                format="json",
                REMOTE_ADDR="10.0.0.5",
                HTTP_X_FORWARDED_FOR=xff_template.format(i=199),
            )
            assert resp_refresh_blocked.status_code == status.HTTP_429_TOO_MANY_REQUESTS
