from datetime import date

import pytest
from django.core.exceptions import ValidationError

from apps.billing.models import WaterAccount
from apps.billing.services import MeterService, WaterAccountService
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    CustomerFactory,
    MeterFactory,
    WaterAccountFactory,
)


@pytest.mark.django_db
class TestMeterService:
    def test_install_meter_success(self):
        account = WaterAccountFactory()
        meter = MeterService.install_meter(
            account=account,
            serial_number="SRV-MTR-001",
            size="1/2 inch",
            installation_date=date(2026, 1, 1),
            initial_reading=10.5,
        )
        assert meter.pk is not None
        assert meter.is_active is True
        assert meter.account == account

    def test_install_second_active_meter_raises(self):
        account = WaterAccountFactory()
        MeterFactory(account=account, is_active=True)
        with pytest.raises(ValidationError, match="already has an active meter"):
            MeterService.install_meter(
                account=account,
                serial_number="SRV-MTR-002",
                size="1/2 inch",
                installation_date=date(2026, 2, 1),
            )

    def test_retire_meter(self):
        meter = MeterFactory(is_active=True)
        retired = MeterService.retire_meter(
            meter,
            retired_at=date(2026, 6, 1),
            reason="Damaged faceplate",
        )
        assert retired.is_active is False
        assert retired.retired_at == date(2026, 6, 1)
        assert retired.retirement_reason == "Damaged faceplate"


@pytest.mark.django_db
class TestWaterAccountService:
    def test_create_account(self):
        customer = CustomerFactory()
        classification = AccountClassificationFactory()
        account = WaterAccountService.create_account(
            account_number="ACC-SRV-01",
            customer=customer,
            classification=classification,
            address="Zone 1 Poblacion",
            barangay="Poblacion",
        )
        assert account.pk is not None
        assert account.status == WaterAccount.Status.PENDING

    def test_status_transitions(self):
        account = WaterAccountFactory(status=WaterAccount.Status.PENDING)
        WaterAccountService.activate(account)
        assert account.status == WaterAccount.Status.ACTIVE

        WaterAccountService.disconnect(account)
        assert account.status == WaterAccount.Status.DISCONNECTED

        WaterAccountService.close(account)
        assert account.status == WaterAccount.Status.CLOSED

