"""Tests for Issue #3 master-data models:
AccountClassification, Customer, WaterAccount, Meter.
"""

import datetime

import pytest
from django.contrib.auth.models import AbstractBaseUser, User
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import RequestFactory

from apps.billing.admin import CustomerAdmin, MeterAdmin, WaterAccountAdmin
from apps.billing.models import AccountClassification, Customer, Meter, WaterAccount
from apps.billing.tests.factories import (
    AccountClassificationFactory,
    CustomerFactory,
    MeterFactory,
    UserFactory,
    WaterAccountFactory,
)

# ---------------------------------------------------------------------------
# AccountClassification
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestAccountClassification:
    def test_create(self):
        ac = AccountClassificationFactory()
        assert ac.pk is not None
        assert ac.is_active is True

    def test_str(self):
        ac = AccountClassificationFactory(name="Residential")
        assert str(ac) == "Residential"

    def test_name_unique(self):
        AccountClassificationFactory(name="Commercial")
        with pytest.raises(IntegrityError):
            AccountClassificationFactory(name="Commercial")

    def test_active_queryset(self):
        ac_active = AccountClassificationFactory(is_active=True)
        ac_inactive = AccountClassificationFactory(is_active=False)
        qs = AccountClassification.objects.active()
        assert ac_active in qs
        assert ac_inactive not in qs

    def test_ordering_by_name(self):
        AccountClassificationFactory(name="Zebra")
        AccountClassificationFactory(name="Alpha")
        names = list(AccountClassification.objects.values_list("name", flat=True))
        assert names == sorted(names)

    def test_db_table(self):
        assert AccountClassification._meta.db_table == "account_classification"


# ---------------------------------------------------------------------------
# Customer
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestCustomer:
    def test_create(self):
        c = CustomerFactory(first_name="Juan", last_name="dela Cruz")
        assert c.pk is not None

    def test_full_name(self):
        c = CustomerFactory(first_name="Juan", last_name="dela Cruz")
        assert c.full_name == "Juan dela Cruz"

    def test_str(self):
        c = CustomerFactory(first_name="Maria", last_name="Santos")
        assert str(c) == "Maria Santos"

    def test_ordering(self):
        CustomerFactory(first_name="Ana", last_name="Zuniga")
        CustomerFactory(first_name="Ana", last_name="Aquino")
        last_names = list(Customer.objects.values_list("last_name", flat=True))
        assert last_names == sorted(last_names)

    def test_optional_fields_blank(self):
        c = CustomerFactory(middle_name="", phone="", email="", address="", notes="")
        assert c.phone == ""
        assert c.email == ""

    def test_db_table(self):
        assert Customer._meta.db_table == "customer"

    def test_auto_timestamps(self):
        c = CustomerFactory()
        assert c.created_at is not None
        assert c.updated_at is not None

    def test_organization_name(self):
        c = CustomerFactory(first_name="", last_name="", organization_name="Cortes Water District")
        assert c.organization_name == "Cortes Water District"
        assert c.full_name == "Cortes Water District"
        assert str(c) == "Cortes Water District"

    def test_organization_and_person_name(self):
        c = CustomerFactory(
            first_name="Pedro",
            last_name="Penduko",
            organization_name="Penduko Enterprises",
        )
        assert c.full_name == "Penduko Enterprises (Pedro Penduko)"

    def test_clean_validation_missing_both_raises(self):
        c = Customer(first_name="Juan", last_name="", organization_name="")
        with pytest.raises(ValidationError, match="must have either a last name"):
            c.clean()


# ---------------------------------------------------------------------------
# WaterAccount
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestWaterAccount:
    def test_create(self):
        wa = WaterAccount.objects.create(
            account_number="ACC-DEFAULT-01",
            customer=CustomerFactory(),
            classification=AccountClassificationFactory(),
            address="123 Test Street",
            barangay="Barangay Test",
        )
        assert wa.pk is not None
        assert wa.status == WaterAccount.Status.PENDING

    def test_str(self):
        wa = WaterAccountFactory(account_number="ACC00001")
        assert "ACC00001" in str(wa)
        assert str(wa.customer) in str(wa)

    def test_account_number_unique(self):
        WaterAccountFactory(account_number="DUP001")
        with pytest.raises(IntegrityError):
            WaterAccountFactory(account_number="DUP001")

    def test_is_open_active(self):
        wa = WaterAccountFactory(status=WaterAccount.Status.ACTIVE)
        assert wa.is_open is True

    def test_is_open_pending(self):
        wa = WaterAccountFactory(status=WaterAccount.Status.PENDING)
        assert wa.is_open is True

    def test_is_open_disconnected(self):
        wa = WaterAccountFactory(status=WaterAccount.Status.DISCONNECTED)
        assert wa.is_open is False

    def test_is_open_closed(self):
        wa = WaterAccountFactory(status=WaterAccount.Status.CLOSED)
        assert wa.is_open is False

    def test_active_queryset(self):
        active = WaterAccountFactory(status=WaterAccount.Status.ACTIVE)
        pending = WaterAccountFactory(status=WaterAccount.Status.PENDING)
        closed = WaterAccountFactory(status=WaterAccount.Status.CLOSED)
        qs = WaterAccount.objects.active()
        assert active in qs
        assert pending not in qs
        assert closed not in qs

    def test_customer_protect_on_delete(self):
        """Deleting a customer with accounts must be blocked."""
        wa = WaterAccountFactory()
        from django.db.models import ProtectedError

        with pytest.raises((ProtectedError, IntegrityError)):
            wa.customer.delete()

    def test_db_table(self):
        assert WaterAccount._meta.db_table == "water_account"

    def test_default_status_pending(self):
        customer = CustomerFactory()
        classification = AccountClassificationFactory()
        wa = WaterAccount(
            account_number="NEW001",
            customer=customer,
            classification=classification,
            address="Street",
            barangay="Brgy",
        )
        assert wa.status == WaterAccount.Status.PENDING


# ---------------------------------------------------------------------------
# Meter
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestMeter:
    def test_create(self):
        m = MeterFactory()
        assert m.pk is not None
        assert m.is_active is True

    def test_str(self):
        m = MeterFactory(serial_number="MTR-001")
        assert "Meter MTR-001" in str(m)

    def test_serial_number_unique(self):
        MeterFactory(serial_number="UNIQ-001")
        with pytest.raises(ValidationError):
            MeterFactory(serial_number="UNIQ-001")

    def test_active_queryset(self):
        active = MeterFactory()
        # Retired meter — bypass save() to avoid full_clean enforcing date
        Meter.objects.filter(pk=active.pk).update(is_active=False)
        inactive = Meter.objects.get(pk=active.pk)
        qs = Meter.objects.active()
        assert qs.filter(pk=inactive.pk).exists() is False

    def test_db_table(self):
        assert Meter._meta.db_table == "meter"

    def test_negative_initial_reading_raises(self):
        account = WaterAccountFactory()
        m = Meter(
            serial_number="NEG-001",
            account=account,
            size="1/2 inch",
            installation_date=datetime.date.today(),
            initial_reading=-1,
        )
        with pytest.raises(ValidationError, match="cannot be negative"):
            m.full_clean()

    def test_retired_with_is_active_raises(self):
        account = WaterAccountFactory()
        m = Meter(
            serial_number="RET-001",
            account=account,
            size="1/2 inch",
            installation_date=datetime.date.today(),
            initial_reading=0,
            is_active=True,
            retired_at=datetime.date.today(),
        )
        with pytest.raises(ValidationError, match="retired meter cannot be active"):
            m.full_clean()

    def test_inactive_sets_retired_at_if_blank(self):
        account = WaterAccountFactory()
        m = Meter(
            serial_number="INAC-001",
            account=account,
            size="1/2 inch",
            installation_date=datetime.date.today(),
            initial_reading=0,
            is_active=False,
            retired_at=None,
        )
        m.full_clean()
        assert m.retired_at == datetime.date.today()

    def test_retired_before_installation_raises(self):
        account = WaterAccountFactory()
        install = datetime.date(2020, 1, 1)
        retire = datetime.date(2019, 12, 31)
        m = Meter(
            serial_number="EARLRET-001",
            account=account,
            size="1/2 inch",
            installation_date=install,
            initial_reading=0,
            is_active=False,
            retired_at=retire,
        )
        with pytest.raises(ValidationError, match="Retirement date cannot be before"):
            m.full_clean()

    def test_one_active_meter_per_account(self):
        """A second active meter on the same account is rejected."""
        first = MeterFactory()
        second = Meter(
            serial_number="SECOND-001",
            account=first.account,
            size="1/2 inch",
            installation_date=datetime.date.today(),
            initial_reading=0,
            is_active=True,
        )
        with pytest.raises(ValidationError, match="already has an active meter"):
            second.full_clean()

    def test_save_calls_full_clean(self):
        """save() must enforce validation (negative reading)."""
        account = WaterAccountFactory()
        m = Meter(
            serial_number="SAVE-001",
            account=account,
            size="1/2 inch",
            installation_date=datetime.date.today(),
            initial_reading=-5,
        )
        with pytest.raises(ValidationError):
            m.save()

    def test_second_meter_allowed_if_first_retired(self):
        """Replacing an active meter with a new one is allowed."""
        first = MeterFactory()
        # Retire the first meter via direct update (bypassing save)
        Meter.objects.filter(pk=first.pk).update(is_active=False, retired_at=datetime.date.today())
        second = Meter(
            serial_number="REPLACE-001",
            account=first.account,
            size="1/2 inch",
            installation_date=datetime.date.today(),
            initial_reading=0,
            is_active=True,
        )
        second.full_clean()  # should not raise
        second.save()
        assert second.pk is not None

    def test_existing_active_meter_update_allowed(self):
        """Saving an existing active meter passes validation because exclude_pk excludes itself."""
        meter = MeterFactory(is_active=True)
        meter.size = "3/4 inch"
        meter.full_clean()
        meter.save()
        meter.refresh_from_db()
        assert meter.size == "3/4 inch"

    def test_validate_one_active_meter_with_exclude_pk(self):
        meter = MeterFactory(is_active=True)
        Meter.validate_one_active_meter(meter.account, exclude_pk=meter.pk)
        with pytest.raises(ValidationError, match="already has an active meter"):
            Meter.validate_one_active_meter(meter.account, exclude_pk=99999)

    def test_future_installation_date_raises(self):
        account = WaterAccountFactory()
        future_date = datetime.date.today() + datetime.timedelta(days=1)
        m = Meter(
            serial_number="FUT-001",
            account=account,
            size="1/2 inch",
            installation_date=future_date,
            initial_reading=0,
            is_active=True,
        )
        with pytest.raises(ValidationError, match="cannot be in the future"):
            m.full_clean()

    def test_db_unique_active_meter_constraint(self):
        first = MeterFactory(is_active=True)
        # bulk_create bypasses full_clean() to verify the database-level constraint
        second = Meter(
            serial_number="DB-SEC-001",
            account=first.account,
            size="1/2 inch",
            installation_date=datetime.date(2023, 1, 1),
            initial_reading=0,
            is_active=True,
        )
        with pytest.raises(IntegrityError):
            Meter.objects.bulk_create([second])


# ---------------------------------------------------------------------------
# AC #1 — Customer is NOT a Django User
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestCustomerNotDjangoUser:
    """AC #1: Customer stores responsible-person info, separate from Django User."""

    def test_customer_has_no_user_fk(self):
        """Customer must not have a ForeignKey field named 'user'."""
        field_names = [f.name for f in Customer._meta.get_fields()]
        assert "user" not in field_names, (
            "Customer must not have a 'user' FK field — it is separate from auth.User."
        )

    def test_customer_is_not_abstract_user_subclass(self):
        """Customer must not extend AbstractBaseUser or any auth User class."""
        assert not issubclass(Customer, AbstractBaseUser), (
            "Customer must not subclass AbstractBaseUser."
        )

    def test_customer_is_not_django_user_subclass(self):
        """Customer must not extend Django's concrete User model."""
        assert not issubclass(Customer, User), "Customer must not subclass Django's User."

    def test_customer_and_user_are_independent_records(self):
        """Creating a Customer does NOT create a corresponding User record."""
        initial_user_count = User.objects.count()
        CustomerFactory()
        assert User.objects.count() == initial_user_count, (
            "Creating a Customer must not implicitly create a Django User."
        )


# ---------------------------------------------------------------------------
# AC #5 — Multiple historical meters remain attached to one account
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestMeterHistoryPreservation:
    """AC #5: Retired meters stay linked to the account alongside the new active meter."""

    def test_retired_meter_still_in_account_meters(self):
        """After retiring meter #1 and installing meter #2, both appear in account.meters.all()."""
        first = MeterFactory()
        account = first.account

        # Retire first meter by bypassing save() to avoid full_clean side-effects
        Meter.objects.filter(pk=first.pk).update(is_active=False, retired_at=datetime.date.today())

        # Install a second active meter on the same account
        second = Meter(
            serial_number="HIST-SECOND-001",
            account=account,
            size="1/2 inch",
            installation_date=datetime.date.today(),
            initial_reading=0,
            is_active=True,
        )
        second.save()

        all_meters = list(account.meters.all())
        assert first in all_meters, "Retired meter #1 must still be linked to the account."
        assert second in all_meters, "New active meter #2 must also be linked to the account."
        assert len(all_meters) == 2

    def test_retired_meter_excluded_from_active_queryset(self):
        """account.meters.active() returns only the live meter; history is in all()."""
        first = MeterFactory()
        account = first.account
        Meter.objects.filter(pk=first.pk).update(is_active=False, retired_at=datetime.date.today())
        second = Meter(
            serial_number="HIST-ACTIVE-001",
            account=account,
            size="1/2 inch",
            installation_date=datetime.date.today(),
            initial_reading=0,
            is_active=True,
        )
        second.save()

        active_meters = list(account.meters.active())
        assert second in active_meters
        assert first not in active_meters

    def test_multiple_retired_meters_all_preserved(self):
        """Three successive meters (two retired, one active) all remain in account.meters."""
        first = MeterFactory()
        account = first.account
        Meter.objects.filter(pk=first.pk).update(is_active=False, retired_at=datetime.date.today())
        second = Meter(
            serial_number="MULTI-002",
            account=account,
            size="1/2 inch",
            installation_date=datetime.date.today(),
            initial_reading=0,
            is_active=True,
        )
        second.save()
        Meter.objects.filter(pk=second.pk).update(
            is_active=False, retired_at=datetime.date.today()
        )
        third = Meter(
            serial_number="MULTI-003",
            account=account,
            size="3/4 inch",
            installation_date=datetime.date.today(),
            initial_reading=0,
            is_active=True,
        )
        third.save()

        assert account.meters.count() == 3


# ---------------------------------------------------------------------------
# AC #7 — DB-level uniqueness (IntegrityError via bulk_create)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestDbLevelUniqueness:
    """AC #7: Duplicate identifiers are rejected at the database layer too."""

    def test_duplicate_account_number_integrity_error(self):
        """bulk_create bypasses model validation; the DB unique constraint must still fire."""
        customer = CustomerFactory()
        classification = AccountClassificationFactory()
        WaterAccountFactory(account_number="DB-UNIQ-001")
        with pytest.raises(IntegrityError):
            WaterAccount.objects.bulk_create(
                [
                    WaterAccount(
                        account_number="DB-UNIQ-001",
                        customer=customer,
                        classification=classification,
                        address="Some Street",
                        barangay="Brgy Test",
                        status=WaterAccount.Status.ACTIVE,
                    )
                ]
            )

    def test_duplicate_serial_number_integrity_error(self):
        """Inserting a meter with a duplicate serial_number via bulk_create raises
        IntegrityError."""
        account = WaterAccountFactory()
        # bulk_create on Meter bypasses save()/full_clean(), hitting the DB constraint directly.
        # We need to create a second account to avoid the one-active-meter constraint from save(),
        # but bulk_create skips that anyway — we just need distinct accounts for clarity.
        account2 = WaterAccountFactory()
        MeterFactory(serial_number="DB-SN-001", account=account)
        with pytest.raises(IntegrityError):
            Meter.objects.bulk_create(
                [
                    Meter(
                        serial_number="DB-SN-001",
                        account=account2,
                        size="1/2 inch",
                        installation_date=datetime.date.today(),
                        initial_reading=0,
                        is_active=True,
                    )
                ]
            )

    def test_duplicate_classification_name_integrity_error(self):
        """AccountClassification.name has a unique constraint enforced at DB level."""
        AccountClassificationFactory(name="DB-CLASS-001")
        with pytest.raises(IntegrityError):
            AccountClassification.objects.bulk_create(
                [AccountClassification(name="DB-CLASS-001", is_active=True)]
            )


# ---------------------------------------------------------------------------
# AC #8 — Deactivation pattern / has_delete_permission
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestAdminDeletePermission:
    """AC #8: Master records are deactivated/closed, not casually deleted.

    AdminOnlyMixin.has_delete_permission always returns False for Customer,
    WaterAccount, and Meter admins — hard deletes are disallowed by design.
    """

    def _make_superuser_request(self):
        factory = RequestFactory()
        request = factory.get("/")
        request.user = UserFactory(is_superuser=True, is_staff=True, is_active=True)
        return request

    def test_audit_log_admin_blocks_delete(self):
        """AuditLog admin must always block deletion (this must never regress)."""
        from apps.billing.admin import AuditLogAdmin
        from apps.billing.models import AuditLog

        site = __import__("django.contrib.admin", fromlist=["site"]).site
        admin_instance = AuditLogAdmin(AuditLog, site)
        request = self._make_superuser_request()
        assert admin_instance.has_delete_permission(request) is False

    def test_customer_admin_blocks_delete(self):
        """AdminOnlyMixin must prevent hard-deleting Customer records even for superusers."""
        site = __import__("django.contrib.admin", fromlist=["site"]).site
        admin_instance = CustomerAdmin(Customer, site)
        request = self._make_superuser_request()
        assert admin_instance.has_delete_permission(request) is False

    def test_water_account_admin_blocks_delete(self):
        """AdminOnlyMixin must prevent hard-deleting WaterAccount records."""
        site = __import__("django.contrib.admin", fromlist=["site"]).site
        admin_instance = WaterAccountAdmin(WaterAccount, site)
        request = self._make_superuser_request()
        assert admin_instance.has_delete_permission(request) is False

    def test_meter_admin_blocks_delete(self):
        """AdminOnlyMixin must prevent hard-deleting Meter records."""
        site = __import__("django.contrib.admin", fromlist=["site"]).site
        admin_instance = MeterAdmin(Meter, site)
        request = self._make_superuser_request()
        assert admin_instance.has_delete_permission(request) is False


# ---------------------------------------------------------------------------
# AC #9 — Admin search_fields coverage
# ---------------------------------------------------------------------------


class TestAdminSearchFields:
    """AC #9: Admin search must cover account number, customer name, meter serial, address."""

    def test_water_account_admin_searches_account_number(self):
        assert "account_number" in WaterAccountAdmin.search_fields

    def test_water_account_admin_searches_customer_first_name(self):
        assert any("first_name" in sf for sf in WaterAccountAdmin.search_fields)

    def test_water_account_admin_searches_customer_last_name(self):
        assert any("last_name" in sf for sf in WaterAccountAdmin.search_fields)

    def test_meter_admin_searches_serial_number(self):
        assert "serial_number" in MeterAdmin.search_fields

    def test_meter_admin_searches_account_number(self):
        assert any("account_number" in sf for sf in MeterAdmin.search_fields)

    def test_customer_admin_searches_first_name(self):
        assert "first_name" in CustomerAdmin.search_fields

    def test_customer_admin_searches_last_name(self):
        assert "last_name" in CustomerAdmin.search_fields

    def test_water_account_admin_searches_address(self):
        assert "address" in WaterAccountAdmin.search_fields

    def test_water_account_admin_searches_meter_serial_number(self):
        assert "meters__serial_number" in WaterAccountAdmin.search_fields

    def test_customer_admin_searches_organization_name(self):
        assert "organization_name" in CustomerAdmin.search_fields

    def test_water_account_admin_searches_customer_organization_name(self):
        assert any("organization_name" in sf for sf in WaterAccountAdmin.search_fields)


# ---------------------------------------------------------------------------
# AC #10 — Non-admin roles cannot alter master-data via admin
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestRoleBasedAdminPermissions:
    """AC #10: Administrator permissions allow master-data management; other roles cannot."""

    def test_non_staff_user_cannot_access_customer_admin_changelist(self, client):
        """A regular (non-staff) user is redirected away from the admin changelist."""
        user = UserFactory(is_staff=False, is_active=True)
        client.force_login(user)
        response = client.get("/admin/billing/customer/")
        # Non-staff get 302 redirect to login
        assert response.status_code == 302

    def test_non_staff_user_cannot_access_water_account_admin(self, client):
        """Non-staff user cannot reach the WaterAccount changelist."""
        user = UserFactory(is_staff=False, is_active=True)
        client.force_login(user)
        response = client.get("/admin/billing/wateraccount/")
        assert response.status_code == 302

    def test_non_staff_user_cannot_access_meter_admin(self, client):
        """Non-staff user cannot reach the Meter changelist."""
        user = UserFactory(is_staff=False, is_active=True)
        client.force_login(user)
        response = client.get("/admin/billing/meter/")
        assert response.status_code == 302

    def test_superuser_can_access_customer_admin(self, client, admin_user):
        """Superuser (Administrator role equivalent) can access customer admin."""
        client.force_login(admin_user)
        response = client.get("/admin/billing/customer/")
        assert response.status_code == 200

    def test_superuser_can_access_water_account_admin(self, client, admin_user):
        """Superuser (Administrator role equivalent) can access water account admin."""
        client.force_login(admin_user)
        response = client.get("/admin/billing/wateraccount/")
        assert response.status_code == 200
