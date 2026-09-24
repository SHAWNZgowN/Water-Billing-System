import io
import logging
import random

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction

from .seeders import (
    provision_accounts,
    provision_bills,
    provision_import_batch_examples,
    provision_meters,
    provision_payments,
    provision_readings,
    provision_staff_users,
    provision_tariffs,
)

logger = logging.getLogger(__name__)

DEFAULT_SEED = 20260921


class Command(BaseCommand):
    help = (
        "Generate deterministic demo records for Cortes WaterWorks MVP "
        "using only standard library."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--seed",
            type=int,
            default=DEFAULT_SEED,
            help="Fixed integer seed for deterministic random data generation.",
        )

    def handle(self, *args, **options):
        seed_value = options.get("seed", DEFAULT_SEED)
        rng = random.Random(seed_value)  # nosec: B311

        self.stdout.write(
            self.style.NOTICE(f"Seeding deterministic demo data (fixed seed: {seed_value})...")
        )

        with transaction.atomic():
            # 1. Staff Groups and Demo Staff Users
            call_command("provision_groups", stdout=io.StringIO())
            staff_users = provision_staff_users(stdout=self.stdout)

            # 2. Classifications & Sample Tariffs
            classifications, tariffs = provision_tariffs(stdout=self.stdout)

            # 3. 100 Customers and Water Accounts
            customers, accounts = provision_accounts(rng, classifications, stdout=self.stdout)

            # 4. Meters: 100 Active and 15 Historical Retired Meters
            active_meters, retired_meters = provision_meters(accounts, stdout=self.stdout)

            # 5. Multiple Months of Meter Readings (2026-06 to 2026-09)
            # Includes normal readings, pending readings, and an abnormal reading held from billing
            readings = provision_readings(
                rng, accounts, active_meters, staff_users, stdout=self.stdout
            )

            # 6. Bills Generated for Approved Readings
            bills = provision_bills(accounts, readings, staff_users, stdout=self.stdout)

            # 7. Payments Posted (Full, Partial, Unpaid)
            payments = provision_payments(rng, bills, staff_users, stdout=self.stdout)

            # 8. CSV Reading Import Batch with Invalid & Abnormal Examples
            import_batch = provision_import_batch_examples(staff_users, stdout=self.stdout)

        self.stdout.write(self.style.SUCCESS("=" * 70))
        self.stdout.write(self.style.SUCCESS("[OK] Deterministic demo seeding complete! Summary:"))
        self.stdout.write(
            f"  * Staff Users:        {len(staff_users)} users "
            "(admin, supervisor, billing_clerk, cashier)"
        )
        self.stdout.write(
            f"  * Sample Tariffs:     {len(tariffs)} tariffs visibly marked as [SAMPLE DATA]"
        )
        self.stdout.write(f"  * Customers:          {len(customers)} records")
        self.stdout.write(f"  * Water Accounts:     {len(accounts)} records (~100 accounts)")
        self.stdout.write(f"  * Active Meters:      {len(active_meters)} meters")
        self.stdout.write(f"  * Historical Meters:  {len(retired_meters)} retired meters")
        self.stdout.write(
            f"  * Meter Readings:     {len(readings)} readings (4 periods: 2026-06 to 2026-09)"
        )
        self.stdout.write(
            "  * Abnormal Reading:   Account ACC-2026-0002 held from billing with high usage"
        )
        self.stdout.write(
            f"  * Utility Bills:      {len(bills)} bills (reproducible & idempotent)"
        )
        self.stdout.write(
            f"  * Cashier Payments:   {len(payments)} payments (full and partial balance updates)"
        )
        self.stdout.write(
            f"  * Import Exceptions:  Batch #{import_batch.pk} with preview exception rows"
        )
        self.stdout.write(self.style.SUCCESS("=" * 70))
