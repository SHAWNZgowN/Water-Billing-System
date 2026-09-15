import factory
from django.contrib.auth.models import User

from billing.models import AuditLog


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
