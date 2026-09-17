from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand

GROUP_NAMES = [
    "Administrator",
    "Supervisor",
    "Billing Clerk",
    "Cashier",
]


class Command(BaseCommand):
    help = "Provision staff groups idempotently."

    def handle(self, *args, **options):
        for name in GROUP_NAMES:
            group, created = Group.objects.get_or_create(name=name)
            status = "created" if created else "exists"
            self.stdout.write(f"  {name}: {status}")
        self.stdout.write(self.style.SUCCESS("Group provisioning complete."))
