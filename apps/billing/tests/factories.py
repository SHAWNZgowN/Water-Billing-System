from datetime import date
from decimal import Decimal

import factory
from django.contrib.auth.models import Group, User
from django.core.files.base import ContentFile

from apps.billing.models import (
    AccountClassification,
    AuditLog,
    Bill,
    Customer,
    Meter,
    MeterReading,
    Payment,
    ReadingImportBatch,
    ReadingImportRow,
    Route,
    RouteAssignment,
    RouteStop,
    Tariff,
    TariffBracket,
    WaterAccount,
)


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User

    username = factory.Sequence(lambda n: f"user{n}")
    is_staff = True
    is_active = True

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        password = kwargs.pop("password", "testpass123")
        return model_class.objects.create_user(*args, password=password, **kwargs)


class SupervisorUserFactory(UserFactory):
    class Meta:
        skip_postgeneration_save = True

    @factory.post_generation
    def set_supervisor_group(self, create, extracted, **kwargs):
        if not create:
            return
        group, _ = Group.objects.get_or_create(name="Supervisor")
        self.groups.add(group)


class BillingClerkUserFactory(UserFactory):
    class Meta:
        skip_postgeneration_save = True

    @factory.post_generation
    def set_clerk_group(self, create, extracted, **kwargs):
        if not create:
            return
        group, _ = Group.objects.get_or_create(name="Billing Clerk")
        self.groups.add(group)


class AdministratorUserFactory(UserFactory):
    class Meta:
        skip_postgeneration_save = True

    @factory.post_generation
    def set_admin_group(self, create, extracted, **kwargs):
        if not create:
            return
        group, _ = Group.objects.get_or_create(name="Administrator")
        self.groups.add(group)


class CashierUserFactory(UserFactory):
    class Meta:
        skip_postgeneration_save = True

    @factory.post_generation
    def set_cashier_group(self, create, extracted, **kwargs):
        if not create:
            return
        group, _ = Group.objects.get_or_create(name="Cashier")
        self.groups.add(group)


class PlumberUserFactory(UserFactory):
    is_staff = False

    class Meta:
        skip_postgeneration_save = True

    @factory.post_generation
    def set_plumber_group(self, create, extracted, **kwargs):
        if not create:
            return
        group, _ = Group.objects.get_or_create(name="Plumber")
        self.groups.add(group)


class AuditLogFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = AuditLog

    actor = factory.SubFactory(UserFactory)
    action = "test_action"
    target_type = "billing.TestModel"
    target_id = factory.Sequence(lambda n: n + 1)
    reason = "Test reason"


class AccountClassificationFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = AccountClassification

    name = factory.Sequence(lambda n: f"Classification {n}")
    is_active = True
    description = "Test classification"


class CustomerFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Customer

    first_name = factory.Sequence(lambda n: f"First{n}")
    last_name = factory.Sequence(lambda n: f"Last{n}")
    organization_name = ""
    middle_name = ""
    phone = ""
    email = factory.Sequence(lambda n: f"customer{n}@example.com")
    address = "123 Test Street"
    notes = ""


class WaterAccountFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = WaterAccount

    account_number = factory.Sequence(lambda n: f"ACC{n:05d}")
    customer = factory.SubFactory(CustomerFactory)
    classification = factory.SubFactory(AccountClassificationFactory)
    address = "123 Test Street"
    barangay = "Barangay Test"
    status = WaterAccount.Status.PENDING


class MeterFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Meter

    serial_number = factory.Sequence(lambda n: f"SN{n:06d}")
    account = factory.SubFactory(WaterAccountFactory)
    size = "1/2 inch"
    installation_date = factory.LazyFunction(lambda: date(2024, 1, 1))
    initial_reading = Decimal("0.000")
    is_active = True
    retired_at = None
    retirement_reason = ""


class ReadingImportBatchFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = ReadingImportBatch
        skip_postgeneration_save = True

    original_filename = factory.Sequence(lambda n: f"readings_{n}.csv")
    uploader = factory.SubFactory(SupervisorUserFactory)
    status = ReadingImportBatch.Status.PREVIEWED
    total_rows = 1
    valid_rows_count = 1
    error_rows_count = 0
    notes = "Test batch"

    @factory.post_generation
    def file(self, create, extracted, **kwargs):
        if not create:
            return
        if extracted:
            self.file = extracted
        else:
            self.file.save(
                self.original_filename,
                ContentFile(
                    b"account_number,meter_serial_number,billing_period,reading_date,current_reading\n"
                ),
                save=False,
            )
            self.save(update_fields=["file"])


class ReadingImportRowFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = ReadingImportRow

    batch = factory.SubFactory(ReadingImportBatchFactory)
    row_number = factory.Sequence(lambda n: n + 1)
    raw_data = factory.LazyAttribute(
        lambda o: {
            "account_number": o.account_number,
            "meter_serial_number": o.meter_serial_number,
            "billing_period": o.billing_period,
            "reading_date": str(o.reading_date or "2026-01-15"),
            "current_reading": str(o.current_reading or "10.000"),
            "remarks": o.remarks,
        }
    )
    status = ReadingImportRow.Status.VALID
    error_message = ""
    account_number = factory.Sequence(lambda n: f"ACC{n:05d}")
    meter_serial_number = factory.Sequence(lambda n: f"SN{n:06d}")
    billing_period = "2026-01"
    reading_date = factory.LazyFunction(lambda: date(2026, 1, 15))
    current_reading = Decimal("10.000")
    previous_reading = Decimal("0.000")
    consumption = Decimal("10.000")
    is_abnormal = False
    remarks = ""


class MeterReadingFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = MeterReading

    account = factory.SubFactory(WaterAccountFactory)
    meter = factory.SubFactory(
        MeterFactory,
        account=factory.SelfAttribute("..account"),
    )

    billing_period = "2026-01"
    reading_date = factory.LazyFunction(lambda: date(2026, 1, 15))
    current_reading = Decimal("10.000")
    previous_reading = Decimal("0.000")
    consumption = Decimal("10.000")
    remarks = ""
    submitting_user = factory.SubFactory(SupervisorUserFactory)
    batch = None
    is_abnormal = False
    status = MeterReading.Status.PENDING
    reviewed_by = None
    reviewed_at = None
    rejection_reason = ""


class TariffFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Tariff

    classification = factory.SubFactory(AccountClassificationFactory)
    name = factory.Sequence(lambda n: f"Tariff {n}")
    effective_date = factory.LazyFunction(lambda: date(2026, 1, 1))
    end_date = None
    base_charge = Decimal("0.00")
    description = "Test tariff version"


class TariffBracketFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = TariffBracket

    tariff = factory.SubFactory(TariffFactory)
    tier_order = 1
    lower_bound = Decimal("0.000")
    upper_bound = None
    rate = Decimal("15.00")


class BillFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Bill

    bill_number = factory.Sequence(lambda n: f"BIL-202601-ACC{n:05d}")
    account = factory.SubFactory(WaterAccountFactory)
    reading = factory.SubFactory(
        MeterReadingFactory,
        account=factory.SelfAttribute("..account"),
        status=MeterReading.Status.APPROVED,
    )
    tariff = factory.SubFactory(
        TariffFactory,
        classification=factory.SelfAttribute("..account.classification"),
    )
    billing_period = "2026-01"
    current_reading = Decimal("10.000")
    previous_reading = Decimal("0.000")
    consumption = Decimal("10.000")
    amount = Decimal("150.00")
    tariff_snapshot = factory.LazyAttribute(
        lambda o: {
            "tariff_id": o.tariff.pk,
            "tariff_name": o.tariff.name,
            "classification": o.account.classification.name,
            "effective_date": str(o.tariff.effective_date),
            "end_date": str(o.tariff.end_date) if o.tariff.end_date else None,
            "base_charge": str(o.tariff.base_charge),
            "brackets": [
                {
                    "tier": 1,
                    "lower_bound": "0.000",
                    "upper_bound": None,
                    "rate": "15.00",
                    "consumption": "10.000",
                    "amount": "150.00",
                }
            ],
            "total_amount": "150.00",
        }
    )
    issuing_user = factory.SubFactory(BillingClerkUserFactory)
    payment_status = Bill.PaymentStatus.UNPAID


class PaymentFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Payment

    bill = factory.SubFactory(BillFactory)
    amount = Decimal("50.00")
    payment_date = factory.LazyFunction(date.today)
    receipt_number = factory.Sequence(lambda n: f"OR-2026-{n:05d}")
    posting_user = factory.SubFactory(CashierUserFactory)
    remarks = "Test payment"


class RouteFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Route

    name = factory.Sequence(lambda n: f"Route {n}")
    code = factory.Sequence(lambda n: f"R-{n:03d}")
    description = "Test route"
    is_active = True


class RouteStopFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = RouteStop

    route = factory.SubFactory(RouteFactory)
    account = factory.SubFactory(WaterAccountFactory)
    meter = factory.SubFactory(
        MeterFactory,
        account=factory.SelfAttribute("..account"),
    )
    sequence = factory.Sequence(lambda n: n + 1)
    is_active = True


class RouteAssignmentFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = RouteAssignment

    route = factory.SubFactory(RouteFactory)
    reader = factory.SubFactory(PlumberUserFactory)
    billing_period = "2026-01"
    status = RouteAssignment.Status.ACTIVE
