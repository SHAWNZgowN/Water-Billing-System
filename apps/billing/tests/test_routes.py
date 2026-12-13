import pytest
from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.urls import reverse


@pytest.mark.django_db
class TestRouteModel:
    def test_create_name_deactivate_inspect(self):
        from apps.billing.models import Route

        route = Route.objects.create(name="Route A", description="North zone")
        assert route.pk is not None
        assert str(route) == "Route A"
        assert route.is_active is True

        route.is_active = False
        route.save()
        route.refresh_from_db()
        assert route.is_active is False
        assert Route.objects.active().count() == 0

    def test_route_name_unique(self):
        from apps.billing.models import Route

        Route.objects.create(name="Route Unique")
        with pytest.raises(ValidationError):
            Route.objects.create(name="Route Unique")


@pytest.mark.django_db
class TestRouteStopModel:
    def _make_account_meter(self, acc_no="ACC-RT-001", serial="SN-RT-001"):
        from datetime import date
        from decimal import Decimal

        from apps.billing.models import (
            AccountClassification,
            Customer,
            Meter,
            WaterAccount,
        )

        classification, _ = AccountClassification.objects.get_or_create(name="Residential")
        customer = Customer.objects.create(first_name="Route", last_name="Test")
        account = WaterAccount.objects.create(
            account_number=acc_no,
            customer=customer,
            classification=classification,
            address="123 Street",
            barangay="Poblacion",
            status=WaterAccount.Status.ACTIVE,
        )
        meter = Meter.objects.create(
            serial_number=serial,
            account=account,
            size="1/2 inch",
            installation_date=date(2024, 1, 1),
            initial_reading=Decimal("0.000"),
            is_active=True,
        )
        return account, meter

    def test_stop_identifies_account_meter_sequence_and_deactivate(self):
        from apps.billing.models import Route, RouteStop

        account, meter = self._make_account_meter()
        route = Route.objects.create(name="Route S1")
        stop = RouteStop.objects.create(route=route, account=account, meter=meter, sequence=1)
        assert stop.pk is not None
        assert stop.sequence == 1
        assert stop.is_active is True
        assert route.stops.count() == 1
        assert list(route.stops.order_by("sequence")) == [stop]

        stop.is_active = False
        stop.save()
        stop.refresh_from_db()
        assert stop.is_active is False

    def test_rejects_meter_of_another_account(self):
        from apps.billing.models import Route, RouteStop

        account_a, _ = self._make_account_meter("ACC-RT-A", "SN-RT-A")
        _, meter_b = self._make_account_meter("ACC-RT-B", "SN-RT-B")
        route = Route.objects.create(name="Route S2")
        with pytest.raises(ValidationError):
            RouteStop.objects.create(route=route, account=account_a, meter=meter_b, sequence=1)

    def test_rejects_inactive_meter(self):
        from apps.billing.models import Route, RouteStop

        account, meter = self._make_account_meter("ACC-RT-C", "SN-RT-C")
        meter.is_active = False
        meter.save()
        route = Route.objects.create(name="Route S3")
        with pytest.raises(ValidationError):
            RouteStop.objects.create(route=route, account=account, meter=meter, sequence=1)

    def test_rejects_duplicate_account_stop(self):
        from apps.billing.models import Route, RouteStop

        account, meter = self._make_account_meter("ACC-RT-D", "SN-RT-D")
        route = Route.objects.create(name="Route S4")
        RouteStop.objects.create(route=route, account=account, meter=meter, sequence=1)
        with pytest.raises((ValidationError, IntegrityError)):
            RouteStop.objects.create(route=route, account=account, meter=meter, sequence=2)

    def test_rejects_duplicate_sequence(self):
        from apps.billing.models import Route, RouteStop

        account_a, meter_a = self._make_account_meter("ACC-RT-E1", "SN-RT-E1")
        account_b, meter_b = self._make_account_meter("ACC-RT-E2", "SN-RT-E2")
        route = Route.objects.create(name="Route S5")
        RouteStop.objects.create(route=route, account=account_a, meter=meter_a, sequence=1)
        with pytest.raises((ValidationError, IntegrityError)):
            RouteStop.objects.create(route=route, account=account_b, meter=meter_b, sequence=1)


@pytest.mark.django_db
class TestRouteAssignmentModel:
    def _make_route(self, name="Route Assign"):
        from apps.billing.models import Route

        return Route.objects.create(name=name)

    def _make_plumber(self, username="plumber_rt"):
        group, _ = Group.objects.get_or_create(name="Plumber")
        user = User.objects.create_user(username=username, password="testpass123")
        user.groups.add(group)
        return user

    def test_assignment_connects_route_reader_period(self):
        from apps.billing.models import RouteAssignment

        route = self._make_route()
        reader = self._make_plumber()
        assignment = RouteAssignment.objects.create(
            route=route, reader=reader, billing_period="2026-09"
        )
        assert assignment.pk is not None
        assert assignment.status == RouteAssignment.Status.ACTIVE
        assert assignment.billing_period == "2026-09"

    def test_route_at_most_one_assignment_per_period(self):
        from apps.billing.models import RouteAssignment

        route = self._make_route("Route Once")
        reader = self._make_plumber("plumber_once")
        RouteAssignment.objects.create(route=route, reader=reader, billing_period="2026-09")
        with pytest.raises((ValidationError, IntegrityError)):
            RouteAssignment.objects.create(route=route, reader=reader, billing_period="2026-09")

    def test_reader_may_hold_multiple_routes_same_period(self):
        from apps.billing.models import RouteAssignment

        route_a = self._make_route("Route Multi A")
        route_b = self._make_route("Route Multi B")
        reader = self._make_plumber("plumber_multi")
        a1 = RouteAssignment.objects.create(route=route_a, reader=reader, billing_period="2026-09")
        a2 = RouteAssignment.objects.create(route=route_b, reader=reader, billing_period="2026-09")
        assert a1.pk != a2.pk
        assert RouteAssignment.objects.filter(reader=reader, billing_period="2026-09").count() == 2

    def test_status_lifecycle(self):
        from apps.billing.models import RouteAssignment

        route = self._make_route("Route Life")
        reader = self._make_plumber("plumber_life")
        assignment = RouteAssignment.objects.create(
            route=route, reader=reader, billing_period="2026-10"
        )
        assert assignment.created_at is not None
        assert assignment.updated_at is not None

        for status in (
            RouteAssignment.Status.ACTIVE,
            RouteAssignment.Status.COMPLETED,
            RouteAssignment.Status.CANCELLED,
        ):
            assignment.status = status
            assignment.save()
            assignment.refresh_from_db()
            assert assignment.status == status

    def test_rejects_invalid_billing_period(self):
        from apps.billing.models import RouteAssignment

        route = self._make_route("Route Bad Period")
        reader = self._make_plumber("plumber_bad")
        for bad in ("2026-13", "2026", "09-2026", "2026/09", "", "2026-00"):
            with pytest.raises(ValidationError):
                RouteAssignment.objects.create(route=route, reader=reader, billing_period=bad)

    def test_rejects_non_plumber_reader(self):
        from apps.billing.models import RouteAssignment

        route = self._make_route("Route Role")
        staff = User.objects.create_user(
            username="norole_rt", password="testpass123", is_staff=True
        )
        with pytest.raises(ValidationError):
            RouteAssignment.objects.create(route=route, reader=staff, billing_period="2026-09")

        sup_group, _ = Group.objects.get_or_create(name="Supervisor")
        supervisor = User.objects.create_user(username="sup_rt", password="testpass123")
        supervisor.groups.add(sup_group)
        with pytest.raises(ValidationError):
            RouteAssignment.objects.create(
                route=route, reader=supervisor, billing_period="2026-10"
            )

    def test_rejects_inactive_plumber_reader(self):
        from apps.billing.models import RouteAssignment

        route = self._make_route("Route Inactive Reader")
        inactive_reader = self._make_plumber("plumber_inactive")
        inactive_reader.is_active = False
        inactive_reader.save(update_fields=["is_active"])
        with pytest.raises(ValidationError):
            RouteAssignment.objects.create(
                route=route, reader=inactive_reader, billing_period="2026-11"
            )


@pytest.mark.django_db
class TestRouteAdminAccess:
    @pytest.fixture(autouse=True)
    def _setup_users(self):
        from apps.billing.tests.factories import (
            AdministratorUserFactory,
            BillingClerkUserFactory,
            PlumberUserFactory,
            SupervisorUserFactory,
        )

        self.supervisor = SupervisorUserFactory(username="adm_sup_rt")
        self.admin = AdministratorUserFactory(username="adm_admin_rt")
        self.clerk = BillingClerkUserFactory(username="adm_clerk_rt")
        self.plumber = PlumberUserFactory(username="adm_plumb_rt")

    def test_supervisor_and_admin_can_add(self, client):
        for user in (self.supervisor, self.admin):
            client.force_login(user)
            assert client.get(reverse("admin:billing_route_add")).status_code == 200
            assert client.get(reverse("admin:billing_routestop_add")).status_code == 200
            assert client.get(reverse("admin:billing_routeassignment_add")).status_code == 200
            client.logout()

    def test_other_roles_cannot_add(self, client):
        client.force_login(self.clerk)
        assert client.get(reverse("admin:billing_route_add")).status_code == 403
        assert client.get(reverse("admin:billing_routestop_add")).status_code == 403
        assert client.get(reverse("admin:billing_routeassignment_add")).status_code == 403
        client.logout()

        client.force_login(self.plumber)
        assert client.get(reverse("admin:billing_route_add")).status_code in (302, 403)
        client.logout()

    def test_no_hard_delete(self, client):
        from apps.billing.models import Route

        route = Route.objects.create(name="Route NoDelete")
        client.force_login(self.admin)
        assert (
            client.post(f"/admin/billing/route/{route.pk}/delete/", {"post": "yes"}).status_code
            == 403
        )
        assert Route.objects.filter(pk=route.pk).exists()

    def test_admin_registered(self):
        from django.contrib import admin

        from apps.billing.models import Route, RouteAssignment, RouteStop

        for model in (Route, RouteStop, RouteAssignment):
            assert model in admin.site._registry
