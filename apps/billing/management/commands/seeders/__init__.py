"""Seeder functions for the seed_demo_data management command."""

from .accounts import provision_accounts
from .bills import provision_bills
from .import_batches import provision_import_batch_examples
from .meters import provision_meters
from .payments import provision_payments
from .readings import provision_readings
from .staff import provision_staff_users
from .tariffs import provision_tariffs

__all__ = [
    "provision_staff_users",
    "provision_tariffs",
    "provision_accounts",
    "provision_meters",
    "provision_readings",
    "provision_bills",
    "provision_payments",
    "provision_import_batch_examples",
]
