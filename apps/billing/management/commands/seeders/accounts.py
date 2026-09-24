import json
import random
from pathlib import Path

from apps.billing.models import AccountClassification, Customer, WaterAccount

_FIXTURES_DIR = Path(__file__).resolve().parent.parent.parent / "fixtures"
if not _FIXTURES_DIR.exists():
    _FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def _load_seed_constants():
    with open(_FIXTURES_DIR / "seed_constants.json", encoding="utf-8") as f:
        return json.load(f)


def provision_accounts(
    rng: random.Random,
    classifications: dict[str, AccountClassification],
    stdout=None,
) -> tuple[list[Customer], list[WaterAccount]]:
    """Create exactly 100 realistic customers and water accounts."""
    constants = _load_seed_constants()
    first_names = constants["first_names"]
    last_names = constants["last_names"]
    barangays = constants["barangays"]
    commercial_entities = constants["commercial_entities"]
    institutional_entities = constants["institutional_entities"]

    customers = []
    accounts = []

    # 100 accounts: 80 residential, 15 commercial, 5 institutional
    for i in range(1, 101):
        acc_num = f"ACC-2026-{i:04d}"
        existing_acc = (
            WaterAccount.objects.filter(account_number=acc_num)
            .select_related("customer", "classification")
            .first()
        )
        if existing_acc:
            customers.append(existing_acc.customer)
            accounts.append(existing_acc)
            continue

        barangay = barangays[(i - 1) % len(barangays)]

        if i <= 80:
            cls_type = "Residential"
            fname = first_names[(i * 7) % len(first_names)]
            lname = last_names[(i * 11) % len(last_names)]
            org_name = ""
            addr = f"Purok {(i % 6) + 1}, {barangay}, Cortes, Bohol"
            phone = f"0917{i:07d}"
            email = f"{fname.lower()}.{lname.lower().replace(' ', '')}{i}@example.ph"
        elif i <= 95:
            cls_type = "Commercial"
            idx = i - 81
            org_name, lname, fname = commercial_entities[idx % len(commercial_entities)]
            addr = f"National Highway, {barangay}, Cortes, Bohol"
            phone = f"0918{i:07d}"
            email = f"info.business{i}@example.ph"
        else:
            cls_type = "Institutional"
            idx = i - 96
            org_name, lname, fname = institutional_entities[idx % len(institutional_entities)]
            addr = f"Municipal Road, {barangay}, Cortes, Bohol"
            phone = f"0919{i:07d}"
            email = f"office{i}@cortes.gov.ph"

        cust = Customer.objects.create(
            first_name=fname,
            last_name=lname,
            organization_name=org_name,
            phone=phone,
            email=email,
            address=addr,
            notes=f"Deterministic customer profile #{i}.",
        )

        # Account statuses: 96 active, 2 pending, 2 disconnected
        if i == 97 or i == 98:
            status = WaterAccount.Status.PENDING
        elif i == 99 or i == 100:
            status = WaterAccount.Status.DISCONNECTED
        else:
            status = WaterAccount.Status.ACTIVE

        acc = WaterAccount.objects.create(
            account_number=acc_num,
            customer=cust,
            classification=classifications[cls_type],
            address=addr,
            barangay=barangay,
            status=status,
        )
        customers.append(cust)
        accounts.append(acc)

    return customers, accounts
