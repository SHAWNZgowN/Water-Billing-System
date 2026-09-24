from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand

from apps.billing.permissions import (
    ADMIN_GROUP_NAME,
    BILLING_CLERK_GROUP_NAME,
    CASHIER_GROUP_NAME,
    PLUMBER_GROUP_NAME,
    SUPERVISOR_GROUP_NAME,
)

GROUP_NAMES = [
    ADMIN_GROUP_NAME,
    SUPERVISOR_GROUP_NAME,
    BILLING_CLERK_GROUP_NAME,
    CASHIER_GROUP_NAME,
    PLUMBER_GROUP_NAME,
]


class Command(BaseCommand):
    help = "Provision staff groups idempotently."

    def handle(self, *args, **options):
        for name in GROUP_NAMES:
            group, created = Group.objects.get_or_create(name=name)
            status = "created" if created else "exists"
            self.stdout.write(f"  {name}: {status}")
        self.stdout.write(self.style.SUCCESS("Group provisioning complete."))
