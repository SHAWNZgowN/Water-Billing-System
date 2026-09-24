from django.contrib.auth.models import Group
from django.core.management import call_command

EXPECTED_GROUPS = ["Administrator", "Supervisor", "Billing Clerk", "Cashier", "Plumber"]


class TestGroupProvisioning:
    def test_creates_all_groups(self, db):
        call_command("provision_groups")
        for name in EXPECTED_GROUPS:
            assert Group.objects.filter(name=name).exists(), f'Group "{name}" not found'

    def test_exactly_five_groups(self, db):
        call_command("provision_groups")
        assert Group.objects.count() == 5

    def test_idempotent_second_run(self, db):
        call_command("provision_groups")
        call_command("provision_groups")
        assert Group.objects.count() == 5
        for name in EXPECTED_GROUPS:
            assert Group.objects.filter(name=name).count() == 1

    def test_no_duplicate_groups_on_rerun(self, db):
        """Ensure no duplicates after multiple runs."""
        for _ in range(3):
            call_command("provision_groups")
        assert Group.objects.count() == 5
