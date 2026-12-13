"""Admin permission, search, and filter tests for Issue #3 master data.

AdminOnlyMixin restricts add/change/delete to the Administrator group or superusers.
has_view_permission is NOT overridden, so all staff users can view the changelist (200).
"""

import pytest
from django.contrib.auth.models import Group, User

from apps.billing.tests.factories import (
    AccountClassificationFactory,
    BillingClerkUserFactory,
    CustomerFactory,
    MeterFactory,
    WaterAccountFactory,
)


@pytest.fixture
def office_viewer_user(db):
    """Active non-admin office staff user who can view but not modify master data."""
    return BillingClerkUserFactory(username="office_viewer")


@pytest.fixture
def admin_group_user(db):
    """Staff user who is a member of the Administrator group."""
    group, _ = Group.objects.get_or_create(name="Administrator")
    user = User.objects.create_user(username="admingroup", password="pass", is_staff=True)
    user.groups.add(group)
    return user


# ---------------------------------------------------------------------------
# AccountClassification Admin
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestAccountClassificationAdmin:
    def test_list_accessible_by_office_staff(self, client, office_viewer_user):
        """Active office-role staff can VIEW the changelist."""
        client.force_login(office_viewer_user)
        response = client.get("/admin/billing/accountclassification/")
        assert response.status_code == 200

    def test_groupless_staff_denied_view(self, client, staff_user):
        """Group-less staff accounts are denied admin read views."""
        client.force_login(staff_user)
        response = client.get("/admin/billing/accountclassification/")
        assert response.status_code == 403

    def test_list_accessible_by_admin_group(self, client, admin_group_user):
        """Administrator group member can list classifications."""
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/accountclassification/")
        assert response.status_code == 200

    def test_admin_group_can_add(self, client, admin_group_user):
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/accountclassification/add/")
        assert response.status_code == 200

    def test_staff_without_group_cannot_add(self, client, staff_user):
        """Staff not in Administrator group are blocked from add."""
        client.force_login(staff_user)
        response = client.get("/admin/billing/accountclassification/add/")
        assert response.status_code == 403

    def test_superuser_can_add(self, client, admin_user):
        client.force_login(admin_user)
        response = client.get("/admin/billing/accountclassification/add/")
        assert response.status_code == 200

    def test_office_viewer_cannot_change(self, client, office_viewer_user, db):
        """Non-admin office staff see read-only view; POST is blocked (403)."""
        ac = AccountClassificationFactory()
        client.force_login(office_viewer_user)
        url = f"/admin/billing/accountclassification/{ac.pk}/change/"
        response = client.get(url)
        assert response.status_code == 200
        post_resp = client.post(url, {"name": "Hacked"})
        assert post_resp.status_code == 403

    def test_delete_always_denied(self, client, admin_user, db):
        """AdminOnlyMixin.has_delete_permission always returns False."""
        ac = AccountClassificationFactory()
        client.force_login(admin_user)
        response = client.get(f"/admin/billing/accountclassification/{ac.pk}/delete/")
        assert response.status_code == 403

    def test_active_filter(self, client, office_viewer_user):
        """Office staff can apply list filters even if they cannot edit."""
        client.force_login(office_viewer_user)
        response = client.get("/admin/billing/accountclassification/?is_active__exact=1")
        assert response.status_code == 200


# ---------------------------------------------------------------------------
# Customer Admin
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestCustomerAdmin:
    def test_list_accessible_by_office_staff(self, client, office_viewer_user):
        """Active office-role staff can VIEW the customer changelist."""
        client.force_login(office_viewer_user)
        response = client.get("/admin/billing/customer/")
        assert response.status_code == 200

    def test_list_accessible_by_admin_group(self, client, admin_group_user):
        """Administrator group member can list customers."""
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/customer/")
        assert response.status_code == 200

    def test_admin_group_can_add(self, client, admin_group_user):
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/customer/add/")
        assert response.status_code == 200

    def test_staff_without_group_cannot_add(self, client, staff_user):
        """Staff not in Administrator group are blocked from add."""
        client.force_login(staff_user)
        response = client.get("/admin/billing/customer/add/")
        assert response.status_code == 403

    def test_office_viewer_cannot_change(self, client, office_viewer_user, db):
        """Non-admin office staff cannot change customer."""
        c = CustomerFactory()
        client.force_login(office_viewer_user)
        url = f"/admin/billing/customer/{c.pk}/change/"
        response = client.get(url)
        assert response.status_code == 200
        post_resp = client.post(url, {"first_name": "Hacked"})
        assert post_resp.status_code == 403

    def test_search_by_name(self, client, admin_group_user, db):
        """Admin-group member can search customers by name."""
        CustomerFactory(first_name="Juan", last_name="dela Cruz")
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/customer/?q=Juan")
        assert response.status_code == 200
        assert b"Juan" in response.content

    def test_search_by_email(self, client, admin_group_user, db):
        """Admin-group member can search customers by email."""
        CustomerFactory(email="test@waterworks.ph")
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/customer/?q=waterworks")
        assert response.status_code == 200
        assert b"test@waterworks.ph" in response.content

    def test_delete_always_denied(self, client, admin_user, db):
        """AdminOnlyMixin.has_delete_permission always returns False."""
        c = CustomerFactory()
        client.force_login(admin_user)
        response = client.get(f"/admin/billing/customer/{c.pk}/delete/")
        assert response.status_code == 403


# ---------------------------------------------------------------------------
# WaterAccount Admin
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestWaterAccountAdmin:
    def test_list_accessible_by_office_staff(self, client, office_viewer_user):
        """Active office-role staff can VIEW the water account changelist."""
        client.force_login(office_viewer_user)
        response = client.get("/admin/billing/wateraccount/")
        assert response.status_code == 200

    def test_list_accessible_by_admin_group(self, client, admin_group_user):
        """Administrator group member can list water accounts."""
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/wateraccount/")
        assert response.status_code == 200

    def test_admin_group_can_add(self, client, admin_group_user):
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/wateraccount/add/")
        assert response.status_code == 200

    def test_staff_without_group_cannot_add(self, client, staff_user):
        """Staff not in Administrator group are blocked from add."""
        client.force_login(staff_user)
        response = client.get("/admin/billing/wateraccount/add/")
        assert response.status_code == 403

    def test_office_viewer_cannot_change(self, client, office_viewer_user, db):
        """Non-admin office staff cannot change water account."""
        wa = WaterAccountFactory()
        client.force_login(office_viewer_user)
        url = f"/admin/billing/wateraccount/{wa.pk}/change/"
        response = client.get(url)
        assert response.status_code == 200
        post_resp = client.post(url, {"address": "Hacked"})
        assert post_resp.status_code == 403

    def test_account_number_search(self, client, admin_group_user, db):
        """Admin-group member can search by account number (AC #9)."""
        WaterAccountFactory(account_number="ACC99999")
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/wateraccount/?q=ACC99999")
        assert response.status_code == 200
        assert b"ACC99999" in response.content

    def test_address_search(self, client, admin_group_user, db):
        """Admin-group member can search by address (AC #9)."""
        WaterAccountFactory(account_number="ACC-ADDR-01", address="Maharlika Street")
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/wateraccount/?q=Maharlika")
        assert response.status_code == 200
        assert b"ACC-ADDR-01" in response.content

    def test_meter_serial_search(self, client, admin_group_user, db):
        """Admin-group member can search water account by attached meter serial (AC #9)."""
        wa = WaterAccountFactory(account_number="ACC-SEARCH-01")
        MeterFactory(account=wa, serial_number="MTR-SEARCH-99")
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/wateraccount/?q=MTR-SEARCH-99")
        assert response.status_code == 200
        assert b"ACC-SEARCH-01" in response.content

    def test_status_filter(self, client, admin_group_user, db):
        """Admin-group member can filter by status."""
        WaterAccountFactory(status="active")
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/wateraccount/?status__exact=active")
        assert response.status_code == 200

    def test_delete_always_denied(self, client, admin_user, db):
        """AdminOnlyMixin.has_delete_permission always returns False."""
        wa = WaterAccountFactory()
        client.force_login(admin_user)
        response = client.get(f"/admin/billing/wateraccount/{wa.pk}/delete/")
        assert response.status_code == 403


# ---------------------------------------------------------------------------
# Meter Admin
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestMeterAdmin:
    def test_list_accessible_by_office_staff(self, client, office_viewer_user):
        """Active office-role staff can VIEW the meter changelist."""
        client.force_login(office_viewer_user)
        response = client.get("/admin/billing/meter/")
        assert response.status_code == 200

    def test_list_accessible_by_admin_group(self, client, admin_group_user):
        """Administrator group member can list meters."""
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/meter/")
        assert response.status_code == 200

    def test_admin_group_can_add(self, client, admin_group_user):
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/meter/add/")
        assert response.status_code == 200

    def test_staff_without_group_cannot_add(self, client, staff_user):
        """Staff not in Administrator group are blocked from add."""
        client.force_login(staff_user)
        response = client.get("/admin/billing/meter/add/")
        assert response.status_code == 403

    def test_office_viewer_cannot_change(self, client, office_viewer_user, db):
        """Non-admin office staff cannot change meter."""
        m = MeterFactory()
        client.force_login(office_viewer_user)
        url = f"/admin/billing/meter/{m.pk}/change/"
        response = client.get(url)
        assert response.status_code == 200
        post_resp = client.post(url, {"size": "2 inch"})
        assert post_resp.status_code == 403

    def test_serial_number_search(self, client, admin_group_user, db):
        """Admin-group member can search meters by serial number (AC #9)."""
        MeterFactory(serial_number="SN999999")
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/meter/?q=SN999999")
        assert response.status_code == 200
        assert b"SN999999" in response.content

    def test_is_active_filter(self, client, admin_group_user, db):
        """Admin-group member can filter meters by active state."""
        MeterFactory()
        client.force_login(admin_group_user)
        response = client.get("/admin/billing/meter/?is_active__exact=1")
        assert response.status_code == 200

    def test_delete_always_denied(self, client, admin_user, db):
        """AdminOnlyMixin.has_delete_permission always returns False."""
        m = MeterFactory()
        client.force_login(admin_user)
        response = client.get(f"/admin/billing/meter/{m.pk}/delete/")
        assert response.status_code == 403
