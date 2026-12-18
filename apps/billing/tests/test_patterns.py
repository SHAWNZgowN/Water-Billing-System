from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from django.contrib.auth.models import AnonymousUser, Group

from apps.billing.permissions import (
    IsCashierOrAdministrator,
    IsPlumberOrAdministrator,
)
from apps.billing.serializers import (
    BillSerializer,
    PaymentSerializer,
)
from apps.billing.tests.factories import (
    BillFactory,
    PaymentFactory,
)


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
class TestSerializers:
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
