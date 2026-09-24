from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from django.contrib.auth.models import AnonymousUser, Group

from apps.billing.filters import ActiveStatusFilter
from apps.billing.models import AccountClassification
from apps.billing.permissions import (
    IsAdministrator,
    IsCashierOrAdministrator,
    IsPlumber,
    IsPlumberOrAdministrator,
)
from apps.billing.serializers import (
    AccountClassificationSerializer,
    BillSerializer,
    CustomerSerializer,
    MeterSerializer,
    PaymentSerializer,
    TariffSerializer,
    WaterAccountSerializer,
)
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    BillFactory,
    CustomerFactory,
    MeterFactory,
    PaymentFactory,
    TariffBracketFactory,
    TariffFactory,
    WaterAccountFactory,
)


@pytest.mark.django_db
class TestIsAdministratorPermission:
    def test_anonymous_denied(self):
        permission = IsAdministrator()
        request = MagicMock(user=AnonymousUser())
        assert permission.has_permission(request, None) is False

    def test_regular_staff_denied(self, staff_user):
        permission = IsAdministrator()
        request = MagicMock(user=staff_user)
        assert permission.has_permission(request, None) is False

    def test_admin_group_allowed(self, staff_user):
        group, _ = Group.objects.get_or_create(name="Administrator")
        staff_user.groups.add(group)
        permission = IsAdministrator()
        request = MagicMock(user=staff_user)
        assert permission.has_permission(request, None) is True

    def test_superuser_allowed(self, admin_user):
        permission = IsAdministrator()
        request = MagicMock(user=admin_user)
        assert permission.has_permission(request, None) is True


@pytest.mark.django_db
class TestIsCashierOrAdministratorPermission:
    def test_anonymous_denied(self):
        permission = IsCashierOrAdministrator()
        request = MagicMock(user=AnonymousUser())
        assert permission.has_permission(request, None) is False

    def test_regular_staff_denied(self, staff_user):
        permission = IsCashierOrAdministrator()
        request = MagicMock(user=staff_user)
        assert permission.has_permission(request, None) is False

    def test_cashier_group_allowed(self, staff_user):
        group, _ = Group.objects.get_or_create(name="Cashier")
        staff_user.groups.add(group)
        permission = IsCashierOrAdministrator()
        request = MagicMock(user=staff_user)
        assert permission.has_permission(request, None) is True

    def test_admin_group_allowed(self, staff_user):
        group, _ = Group.objects.get_or_create(name="Administrator")
        staff_user.groups.add(group)
        permission = IsCashierOrAdministrator()
        request = MagicMock(user=staff_user)
        assert permission.has_permission(request, None) is True

    def test_superuser_allowed(self, admin_user):
        permission = IsCashierOrAdministrator()
        request = MagicMock(user=admin_user)
        assert permission.has_permission(request, None) is True


@pytest.mark.django_db
class TestIsPlumberOrAdministratorPermission:
    def test_anonymous_denied(self):
        permission = IsPlumberOrAdministrator()
        request = MagicMock(user=AnonymousUser())
        assert permission.has_permission(request, None) is False

    def test_regular_staff_denied(self, staff_user):
        permission = IsPlumberOrAdministrator()
        request = MagicMock(user=staff_user)
        assert permission.has_permission(request, None) is False

    def test_plumber_group_allowed(self, staff_user):
        group, _ = Group.objects.get_or_create(name="Plumber")
        staff_user.groups.add(group)
        permission = IsPlumberOrAdministrator()
        request = MagicMock(user=staff_user)
        assert permission.has_permission(request, None) is True

    def test_admin_group_allowed(self, staff_user):
        group, _ = Group.objects.get_or_create(name="Administrator")
        staff_user.groups.add(group)
        permission = IsPlumberOrAdministrator()
        request = MagicMock(user=staff_user)
        assert permission.has_permission(request, None) is True

    def test_superuser_allowed(self, admin_user):
        permission = IsPlumberOrAdministrator()
        request = MagicMock(user=admin_user)
        assert permission.has_permission(request, None) is True


@pytest.mark.django_db
class TestIsPlumberPermission:
    def test_anonymous_denied(self):
        permission = IsPlumber()
        request = MagicMock(user=AnonymousUser())
        assert permission.has_permission(request, None) is False

    def test_regular_staff_denied(self, staff_user):
        permission = IsPlumber()
        request = MagicMock(user=staff_user)
        assert permission.has_permission(request, None) is False

    def test_admin_group_denied(self, staff_user):
        """IsPlumber strictly allows only Plumber group members."""
        group, _ = Group.objects.get_or_create(name="Administrator")
        staff_user.groups.add(group)
        permission = IsPlumber()
        request = MagicMock(user=staff_user)
        assert permission.has_permission(request, None) is False

    def test_plumber_group_allowed(self, staff_user):
        group, _ = Group.objects.get_or_create(name="Plumber")
        staff_user.groups.add(group)
        permission = IsPlumber()
        request = MagicMock(user=staff_user)
        assert permission.has_permission(request, None) is True


@pytest.mark.django_db
class TestActiveStatusFilter:
    def test_filter_lookups(self):
        filt = ActiveStatusFilter(
            None,
            {},
            AccountClassification,
            MagicMock(),
        )
        lookups = filt.lookups(None, None)
        assert ("1", "Active") in lookups
        assert ("0", "Inactive") in lookups

    def test_filter_queryset_active(self):
        active = AccountClassificationFactory(is_active=True)
        inactive = AccountClassificationFactory(is_active=False)

        filt = ActiveStatusFilter(
            None,
            {"is_active": "1"},
            AccountClassification,
            MagicMock(),
        )
        qs = filt.queryset(None, AccountClassification.objects.all())
        assert active in qs
        assert inactive not in qs

    def test_filter_queryset_inactive(self):
        active = AccountClassificationFactory(is_active=True)
        inactive = AccountClassificationFactory(is_active=False)

        filt = ActiveStatusFilter(
            None,
            {"is_active": "0"},
            AccountClassification,
            MagicMock(),
        )
        qs = filt.queryset(None, AccountClassification.objects.all())
        assert inactive in qs
        assert active not in qs

    def test_filter_queryset_all(self):
        active = AccountClassificationFactory(is_active=True)
        inactive = AccountClassificationFactory(is_active=False)

        filt = ActiveStatusFilter(
            None,
            {},
            AccountClassification,
            MagicMock(),
        )
        qs = filt.queryset(None, AccountClassification.objects.all())
        assert active in qs
        assert inactive in qs


@pytest.mark.django_db
class TestSerializers:
    def test_account_classification_serializer(self):
        ac = AccountClassificationFactory(name="Residential")
        data = AccountClassificationSerializer(ac).data
        assert data["name"] == "Residential"
        assert data["is_active"] is True

    def test_customer_serializer(self):
        customer = CustomerFactory(first_name="Juan", last_name="Dela Cruz")
        data = CustomerSerializer(customer).data
        assert data["first_name"] == "Juan"
        assert data["full_name"] == "Juan Dela Cruz"
        assert data["organization_name"] == ""

    def test_water_account_serializer(self):
        account = WaterAccountFactory(account_number="ACC-999")
        data = WaterAccountSerializer(account).data
        assert data["account_number"] == "ACC-999"
        assert data["customer_name"] == account.customer.full_name
        assert data["classification_name"] == account.classification.name

    def test_meter_serializer(self):
        meter = MeterFactory(serial_number="SN-777", installation_date=date(2026, 1, 1))
        data = MeterSerializer(meter).data
        assert data["serial_number"] == "SN-777"
        assert data["account_number"] == meter.account.account_number

    def test_tariff_serializer(self):
        tariff = TariffFactory(name="Residential 2026")
        TariffBracketFactory(tariff=tariff)
        data = TariffSerializer(tariff).data
        assert data["name"] == "Residential 2026"
        assert len(data["brackets"]) == 1

    def test_bill_serializer(self):
        bill = BillFactory(bill_number="BIL-2026-001")
        data = BillSerializer(bill).data
        assert data["bill_number"] == "BIL-2026-001"
        assert data["amount"] == "150.00"
        assert data["account_number"] == bill.account.account_number
        assert data["total_paid"] == "0.00"
        assert data["remaining_balance"] == "150.00"

    def test_payment_serializer(self):
        payment = PaymentFactory(amount=Decimal("75.00"), receipt_number="OR-SER-001")
        data = PaymentSerializer(payment).data
        assert data["receipt_number"] == "OR-SER-001"
        assert data["amount"] == "75.00"
        assert data["bill_number"] == payment.bill.bill_number
        assert data["account_number"] == payment.bill.account.account_number
        assert data["customer_name"] == payment.bill.account.customer.full_name
