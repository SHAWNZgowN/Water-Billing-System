from datetime import date

import pytest
from django.core.exceptions import ValidationError

from apps.billing.models import WaterAccount
from apps.billing.services import CustomerService, MeterService, WaterAccountService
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

    def test_validate_one_active_meter_with_exclude_pk(self):
        meter = MeterFactory(is_active=True)
        MeterService.validate_one_active_meter(meter.account, exclude_pk=meter.pk)
        with pytest.raises(ValidationError, match="already has an active meter"):
            MeterService.validate_one_active_meter(meter.account, exclude_pk=99999)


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


@pytest.mark.django_db
class TestCustomerService:
    def test_create_customer(self):
        customer = CustomerService.create_customer(
            first_name="Maria",
            last_name="Santos",
            email="maria.santos@example.com",
            phone="09171234567",
        )
        assert customer.pk is not None
        assert customer.full_name == "Maria Santos"

    def test_create_organization_customer(self):
        customer = CustomerService.create_customer(
            organization_name="Bohol Provincial Hospital",
            email="bph@example.gov.ph",
            phone="038-123-4567",
        )
        assert customer.pk is not None
        assert customer.organization_name == "Bohol Provincial Hospital"
        assert customer.full_name == "Bohol Provincial Hospital"
