from datetime import date

import factory
from django.contrib.auth.models import User

from apps.billing.models import AccountClassification, AuditLog, Customer, Meter, WaterAccount


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User
        skip_postgeneration_save = True

    username = factory.Sequence(lambda n: f'user{n}')
    password = factory.PostGenerationMethodCall('set_password', 'testpass123')
    is_staff = True
    is_active = True


class AuditLogFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = AuditLog

    actor = factory.SubFactory(UserFactory)
    action = 'test_action'
    target_type = 'billing.TestModel'
    target_id = factory.Sequence(lambda n: n + 1)
    reason = 'Test reason'


class AccountClassificationFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = AccountClassification

    name = factory.Sequence(lambda n: f'Classification {n}')
    is_active = True
    description = 'Test classification'


class CustomerFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Customer

    first_name = factory.Sequence(lambda n: f'First{n}')
    last_name = factory.Sequence(lambda n: f'Last{n}')
    organization_name = ''
    middle_name = ''
    phone = ''
    email = factory.Sequence(lambda n: f'customer{n}@example.com')
    address = '123 Test Street'
    notes = ''


class WaterAccountFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = WaterAccount

    account_number = factory.Sequence(lambda n: f'ACC{n:05d}')
    customer = factory.SubFactory(CustomerFactory)
    classification = factory.SubFactory(AccountClassificationFactory)
    address = '123 Test Street'
    barangay = 'Barangay Test'
    status = WaterAccount.Status.PENDING


class MeterFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Meter

    serial_number = factory.Sequence(lambda n: f'SN{n:06d}')
    account = factory.SubFactory(WaterAccountFactory)
    size = '1/2 inch'
    installation_date = factory.LazyFunction(lambda: date(2024, 1, 1))
    initial_reading = 0
    is_active = True
    retired_at = None
    retirement_reason = ''

