import io
import logging
import random
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction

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
    Tariff,
    TariffBracket,
    WaterAccount,
)
from apps.billing.services.tariff import TariffService

logger = logging.getLogger(__name__)

DEFAULT_SEED = 20260921

FIRST_NAMES = [
    "Juan",
    "Maria",
    "Jose",
    "Pedro",
    "Ana",
    "Francisco",
    "Corazon",
    "Ramon",
    "Lourdes",
    "Manuel",
    "Rodrigo",
    "Gloria",
    "Joseph",
    "Benigno",
    "Ferdinand",
    "Imelda",
    "Leonor",
    "Sara",
    "Antonio",
    "Remedios",
    "Carmelo",
    "Teresa",
    "Gabriel",
    "Elena",
    "Vicente",
    "Catalina",
    "Danilo",
    "Rosario",
    "Eduardo",
    "Esperanza",
    "Rolando",
    "Mercedes",
    "Nestor",
    "Priscilla",
    "Arnel",
    "Josefina",
    "Crisanto",
    "Divina",
    "Arturo",
    "Consuelo",
    "Felipe",
    "Milagros",
    "Guillermo",
    "Estelita",
    "Renato",
    "Luzviminda",
    "Domingo",
    "Angelita",
    "Salvador",
    "Fe",
]

LAST_NAMES = [
    "Dela Cruz",
    "Santos",
    "Reyes",
    "Garcia",
    "Mendoza",
    "Torres",
    "Bautista",
    "Ocampo",
    "Flores",
    "Gonzales",
    "Lopez",
    "Castro",
    "Rivera",
    "Aquino",
    "Mercado",
    "Morales",
    "Ramos",
    "Navarro",
    "Salazar",
    "Villanueva",
    "Fernandez",
    "Santiago",
    "Perez",
    "Cruz",
    "Soriano",
    "De Leon",
    "Valdez",
    "Pineda",
    "Cortez",
    "Aguilar",
    "Esguerra",
    "Castillo",
    "Tolentino",
    "Manalo",
    "Legaspi",
    "Corpuz",
    "Velasco",
    "Del Rosario",
    "Pascual",
    "Samson",
    "Padilla",
    "Cabrera",
    "Estrada",
    "Miranda",
    "Sarmiento",
    "Valencia",
    "Alvarez",
    "Gomez",
    "Macaraeg",
]

COMMERCIAL_ENTITIES = [
    ("Cortes Agri-Supply & Hardware", "Tan", "Ricardo"),
    ("Bohol Sea-Breeze Bakery", "Chua", "Grace"),
    ("Poblacion General Merchandise", "Lim", "Henry"),
    ("Abatan River Eco-Tour Cafe", "Sy", "Vivian"),
    ("De la Paz Rice & Feed Mill", "Guan", "Arthur"),
    ("Cortes Central Pharmacy", "Go", "Beatrice"),
    ("San Roque Auto & Motorcycle Repair", "Yu", "David"),
    ("Cortes Meat Shop & Cold Storage", "Ong", "Helen"),
    ("Bohol Tropics Laundromat", "Co", "Walter"),
    ("Green Valley Fish & Poultry Supply", "Chan", "Irene"),
    ("Loreto Convenience Mart", "Tiu", "Jonathan"),
    ("Cortes Printing & Digital Services", "Ang", "Kristine"),
    ("Abatan Riverside Restaurant", "Yap", "Edgar"),
    ("Cortes Construction & Hollowblocks", "Uy", "Samuel"),
    ("Sunrise Water Refilling Station", "Dy", "Patricia"),
]

INSTITUTIONAL_ENTITIES = [
    ("Cortes Municipal Elementary School", "Principal", "Office"),
    ("Barangay De la Paz Health Center", "Nurse", "Station"),
    ("Cortes Rural Health Unit - Poblacion", "Health", "Officer"),
    ("Salvador Multi-Purpose Cooperative", "Manager", "Coop"),
    ("Cortes Fisherfolk Association Center", "President", "Board"),
]

BARANGAYS = [
    "Poblacion",
    "De la Paz",
    "Loreto",
    "Salvador",
    "Malayo Norte",
    "Malayo Sur",
    "Montserrat",
    "Rosario",
    "San Roque",
    "Upper de la Paz",
    "Fatima",
    "San Vicente",
    "New Lourdes",
]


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
            staff_users = self._provision_staff_users()

            # 2. Classifications & Sample Tariffs
            classifications, tariffs = self._provision_tariffs()

            # 3. 100 Customers and Water Accounts
            customers, accounts = self._provision_accounts(rng, classifications)

            # 4. Meters: 100 Active and 15 Historical Retired Meters
            active_meters, retired_meters = self._provision_meters(accounts)

            # 5. Multiple Months of Meter Readings (2026-06 to 2026-09)
            # Includes normal readings, pending readings, and an abnormal reading held from billing
            readings = self._provision_readings(rng, accounts, active_meters, staff_users)

            # 6. Bills Generated for Approved Readings
            bills = self._provision_bills(accounts, readings, staff_users)

            # 7. Payments Posted (Full, Partial, Unpaid)
            payments = self._provision_payments(rng, bills, staff_users)

            # 8. CSV Reading Import Batch with Invalid & Abnormal Examples
            import_batch = self._provision_import_batch_examples(staff_users)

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

    def _provision_staff_users(self) -> dict[str, User]:
        """Create deterministic demo staff users for all 4 roles."""
        user_specs = [
            ("admin", "Administrator", True, True),
            ("supervisor", "Supervisor", True, False),
            ("billing_clerk", "Billing Clerk", True, False),
            ("cashier", "Cashier", True, False),
        ]
        users = {}
        for username, group_name, is_staff, is_superuser in user_specs:
            user = User.objects.filter(username=username).first()
            if not user:
                user = User(
                    username=username,
                    is_staff=is_staff,
                    is_superuser=is_superuser,
                    is_active=True,
                    email=f"{username}@cortes.gov.ph",
                )
                user.set_password("cortes2026demo!")
                user.save()
            else:
                user.is_staff = is_staff
                user.is_superuser = is_superuser
                user.is_active = True
                user.save(update_fields=["is_staff", "is_superuser", "is_active"])

            group, _ = Group.objects.get_or_create(name=group_name)
            user.groups.add(group)
            users[username] = user
        return users

    def _provision_tariffs(self) -> tuple[dict[str, AccountClassification], dict[str, Tariff]]:
        """Create standard classifications and versioned sample tariffs marked as sample data."""
        class_names = ["Residential", "Commercial", "Institutional"]
        classifications = {}
        for cname in class_names:
            cls_obj, _ = AccountClassification.objects.get_or_create(
                name=cname,
                defaults={"is_active": True, "description": f"{cname} water service connection."},
            )
            classifications[cname] = cls_obj

        sample_desc = (
            "SAMPLE TARIFF - For demonstration purposes only. Cortes WaterWorks MVP sample rates."
        )
        tariffs = {}
        tariff_configs = [
            (
                "Residential",
                "[SAMPLE DATA] Residential 2026",
                sample_desc,
                Decimal("50.00"),
                [
                    (1, Decimal("0.000"), Decimal("10.000"), Decimal("15.00")),
                    (2, Decimal("10.000"), Decimal("20.000"), Decimal("20.00")),
                    (3, Decimal("20.000"), Decimal("30.000"), Decimal("25.00")),
                    (4, Decimal("30.000"), None, Decimal("35.00")),
                ],
            ),
            (
                "Commercial",
                "[SAMPLE DATA] Commercial 2026",
                sample_desc,
                Decimal("100.00"),
                [
                    (1, Decimal("0.000"), Decimal("15.000"), Decimal("25.00")),
                    (2, Decimal("15.000"), Decimal("30.000"), Decimal("35.00")),
                    (3, Decimal("30.000"), None, Decimal("50.00")),
                ],
            ),
            (
                "Institutional",
                "[SAMPLE DATA] Institutional 2026",
                sample_desc,
                Decimal("75.00"),
                [
                    (1, Decimal("0.000"), Decimal("20.000"), Decimal("20.00")),
                    (2, Decimal("20.000"), None, Decimal("30.00")),
                ],
            ),
        ]

        for cls_name, tname, desc, base_fee, brackets in tariff_configs:
            cls_inst = classifications[cls_name]
            tariff = Tariff.objects.filter(name=tname).first()
            if not tariff:
                tariff = Tariff.objects.create(
                    classification=cls_inst,
                    name=tname,
                    description=desc,
                    base_charge=base_fee,
                    effective_date=date(2026, 1, 1),
                    end_date=None,
                )
                for tier, low, high, rate in brackets:
                    TariffBracket.objects.create(
                        tariff=tariff,
                        tier_order=tier,
                        lower_bound=low,
                        upper_bound=high,
                        rate=rate,
                    )
            tariffs[cls_name] = tariff

        return classifications, tariffs

    def _provision_accounts(
        self, rng: random.Random, classifications: dict[str, AccountClassification]
    ) -> tuple[list[Customer], list[WaterAccount]]:
        """Create exactly 100 realistic customers and water accounts."""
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

            barangay = BARANGAYS[(i - 1) % len(BARANGAYS)]

            if i <= 80:
                cls_type = "Residential"
                fname = FIRST_NAMES[(i * 7) % len(FIRST_NAMES)]
                lname = LAST_NAMES[(i * 11) % len(LAST_NAMES)]
                org_name = ""
                addr = f"Purok {(i % 6) + 1}, {barangay}, Cortes, Bohol"
                phone = f"0917{i:07d}"
                email = f"{fname.lower()}.{lname.lower().replace(' ', '')}{i}@example.ph"
            elif i <= 95:
                cls_type = "Commercial"
                idx = i - 81
                org_name, lname, fname = COMMERCIAL_ENTITIES[idx % len(COMMERCIAL_ENTITIES)]
                addr = f"National Highway, {barangay}, Cortes, Bohol"
                phone = f"0918{i:07d}"
                email = f"info.business{i}@example.ph"
            else:
                cls_type = "Institutional"
                idx = i - 96
                org_name, lname, fname = INSTITUTIONAL_ENTITIES[idx % len(INSTITUTIONAL_ENTITIES)]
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

    def _provision_meters(
        self, accounts: list[WaterAccount]
    ) -> tuple[dict[str, Meter], list[Meter]]:
        """Create 100 active meters and 15 retired historical meters."""
        active_meters = {}
        retired_meters = []

        for idx, acc in enumerate(accounts, start=1):
            active_sn = f"MTR-2026-{idx:04d}"
            active_mtr = Meter.objects.filter(serial_number=active_sn).first()

            # For the first 15 accounts, create a retired historical meter first
            if idx <= 15:
                hist_sn = f"MTR-HIST-{idx:04d}"
                hist_mtr = Meter.objects.filter(serial_number=hist_sn).first()
                if not hist_mtr:
                    hist_mtr = Meter(
                        serial_number=hist_sn,
                        account=acc,
                        size="1/2 inch",
                        installation_date=date(2023, 6, 1),
                        initial_reading=Decimal("0.000"),
                        is_active=False,
                        retired_at=date(2026, 1, 10),
                        retirement_reason="Dial mechanism clouded; replaced in annual upgrade.",
                    )
                    hist_mtr.save()
                retired_meters.append(hist_mtr)

            if not active_mtr:
                active_mtr = Meter(
                    serial_number=active_sn,
                    account=acc,
                    size="1/2 inch",
                    installation_date=date(2026, 1, 15),
                    initial_reading=Decimal("10.000"),
                    is_active=True,
                )
                active_mtr.save()
            active_meters[acc.account_number] = active_mtr

        return active_meters, retired_meters

    def _provision_readings(
        self,
        rng: random.Random,
        accounts: list[WaterAccount],
        active_meters: dict[str, Meter],
        staff_users: dict[str, User],
    ) -> list[MeterReading]:
        """Create meter readings across multiple months (2026-06 to 2026-09)."""
        supervisor = staff_users["supervisor"]
        readings = []

        periods = [
            ("2026-06", date(2026, 6, 20)),
            ("2026-07", date(2026, 7, 20)),
            ("2026-08", date(2026, 8, 20)),
            ("2026-09", date(2026, 9, 18)),
        ]

        account_indices = {
            acc.account_number: active_meters[acc.account_number].initial_reading
            for acc in accounts
        }

        for p_idx, (period, rdate) in enumerate(periods):
            for acc in accounts:
                if acc.status == WaterAccount.Status.DISCONNECTED and p_idx >= 2:
                    continue  # Disconnected accounts stop accumulating readings

                meter = active_meters[acc.account_number]
                prev_reading = account_indices[acc.account_number]

                existing_rd = MeterReading.objects.filter(
                    account=acc, billing_period=period
                ).first()
                if existing_rd:
                    account_indices[acc.account_number] = existing_rd.current_reading
                    readings.append(existing_rd)
                    continue

                # Account ACC-2026-0002 has an abnormal reading in 2026-09 held from billing
                if acc.account_number == "ACC-2026-0002" and period == "2026-09":
                    consumption = Decimal("350.000")  # > 50.000 threshold
                    curr_reading = prev_reading + consumption
                    is_abnormal = True
                    status = MeterReading.Status.HELD
                    notes = "High usage spike (350 m³). Held from billing for site pipe check."
                    reviewed_by = supervisor
                    reviewed_at = datetime(2026, 9, 19, 9, 30, tzinfo=timezone.utc)
                else:
                    # Normal consumption based on classification
                    if acc.classification.name == "Residential":
                        raw_c = rng.randint(8, 22) + (rng.randint(100, 900) / 1000.0)
                    elif acc.classification.name == "Commercial":
                        raw_c = rng.randint(20, 45) + (rng.randint(100, 900) / 1000.0)
                    else:
                        raw_c = rng.randint(30, 48) + (rng.randint(100, 900) / 1000.0)

                    consumption = Decimal(f"{raw_c:.3f}")
                    curr_reading = (prev_reading + consumption).quantize(Decimal("0.001"))
                    is_abnormal = False
                    notes = "Regular analog meter reading."

                    # Status rules
                    if period in ["2026-06", "2026-07", "2026-08"]:
                        status = MeterReading.Status.APPROVED
                        reviewed_by = supervisor
                        reviewed_at = datetime(
                            rdate.year, rdate.month, rdate.day, 16, 0, tzinfo=timezone.utc
                        )
                    else:  # 2026-09
                        # Accounts 1..20 are approved; 21..100 are pending
                        acc_idx = int(acc.account_number.split("-")[-1])
                        if acc_idx <= 20:
                            status = MeterReading.Status.APPROVED
                            reviewed_by = supervisor
                            reviewed_at = datetime(
                                rdate.year, rdate.month, rdate.day, 16, 0, tzinfo=timezone.utc
                            )
                        else:
                            status = MeterReading.Status.PENDING
                            reviewed_by = None
                            reviewed_at = None

                rd = MeterReading(
                    account=acc,
                    meter=meter,
                    billing_period=period,
                    reading_date=rdate,
                    current_reading=curr_reading,
                    previous_reading=prev_reading,
                    consumption=consumption,
                    remarks=notes,
                    submitting_user=supervisor,
                    is_abnormal=is_abnormal,
                    status=status,
                    reviewed_by=reviewed_by,
                    reviewed_at=reviewed_at,
                    rejection_reason=notes if status == MeterReading.Status.HELD else "",
                )
                rd.save()
                account_indices[acc.account_number] = curr_reading
                readings.append(rd)

        return readings

    def _provision_bills(
        self,
        accounts: list[WaterAccount],
        readings: list[MeterReading],
        staff_users: dict[str, User],
    ) -> list[Bill]:
        """Generate bills for approved readings across billing periods."""
        billing_clerk = staff_users["billing_clerk"]
        bills = []

        # Index approved readings by (account_number, billing_period)
        approved_readings = {
            (r.account.account_number, r.billing_period): r
            for r in readings
            if r.status == MeterReading.Status.APPROVED
        }

        # Bills to generate:
        # 2026-06: All accounts with approved reading
        # 2026-07: All accounts with approved reading
        # 2026-08: Accounts 1..50 with approved reading
        # 2026-09: Account ACC-2026-0001 only (ACC-2026-0003 approved but unbilled for admin demo)
        target_bill_pairs = []
        for acc in accounts:
            acc_no = acc.account_number
            acc_idx = int(acc_no.split("-")[-1])

            if (acc_no, "2026-06") in approved_readings:
                target_bill_pairs.append((acc, "2026-06"))
            if (acc_no, "2026-07") in approved_readings:
                target_bill_pairs.append((acc, "2026-07"))
            if acc_idx <= 50 and (acc_no, "2026-08") in approved_readings:
                target_bill_pairs.append((acc, "2026-08"))
            if acc_idx == 1 and (acc_no, "2026-09") in approved_readings:
                target_bill_pairs.append((acc, "2026-09"))

        for acc, period in target_bill_pairs:
            existing_bill = Bill.objects.filter(account=acc, billing_period=period).first()
            if existing_bill:
                bills.append(existing_bill)
                continue

            reading = approved_readings[(acc.account_number, period)]
            tariff = TariffService.get_tariff_for_period(acc.classification, period)
            calc_result = TariffService.calculate_bill_amount(tariff, reading.consumption)

            bill_number = f"BIL-{period.replace('-', '')}-{acc.account_number}"
            bill = Bill.objects.create(
                bill_number=bill_number,
                account=acc,
                reading=reading,
                tariff=tariff,
                billing_period=period,
                current_reading=reading.current_reading,
                previous_reading=reading.previous_reading,
                consumption=reading.consumption,
                amount=calc_result["total_amount"],
                tariff_snapshot=calc_result["snapshot"],
                issuing_user=billing_clerk,
                payment_status=Bill.PaymentStatus.UNPAID,
                issue_date=reading.reading_date + timedelta(days=2),
                due_date=reading.reading_date + timedelta(days=17),
            )
            bills.append(bill)

        return bills

    def _provision_payments(
        self,
        rng: random.Random,
        bills: list[Bill],
        staff_users: dict[str, User],
    ) -> list[Payment]:
        """Post full and partial cashier payments against bills to establish derived balances."""
        cashier = staff_users["cashier"]
        payments = []

        payment_counter = 1

        for bill in bills:
            period = bill.billing_period
            acc_idx = int(bill.account.account_number.split("-")[-1])

            existing_payments = list(bill.payments.all())
            if existing_payments:
                payments.extend(existing_payments)
                continue

            # Payment distribution strategy:
            # 2026-06 bills: 100% fully paid
            # 2026-07 bills:
            #   Accounts 1..30: fully paid
            #   Accounts 31..60: partially paid (changing derived balance)
            #   Accounts 61..100: unpaid
            # 2026-08 bills:
            #   Accounts 1..10: partially paid
            #   Accounts 11..50: unpaid
            # 2026-09 bill (ACC-2026-0001): unpaid
            if period == "2026-06":
                pay_amount = bill.amount
                status = Bill.PaymentStatus.PAID
            elif period == "2026-07":
                if acc_idx <= 30:
                    pay_amount = bill.amount
                    status = Bill.PaymentStatus.PAID
                elif acc_idx <= 60:
                    # Partial payment of 60% of bill rounded to 2 decimals
                    pay_amount = (bill.amount * Decimal("0.60")).quantize(Decimal("0.01"))
                    status = Bill.PaymentStatus.PARTIALLY_PAID
                else:
                    continue  # Unpaid
            elif period == "2026-08":
                if acc_idx <= 10:
                    # Partial payment of 50%
                    pay_amount = (bill.amount * Decimal("0.50")).quantize(Decimal("0.01"))
                    status = Bill.PaymentStatus.PARTIALLY_PAID
                else:
                    continue  # Unpaid
            else:
                continue  # 2026-09 remains unpaid

            receipt_sn = f"OR-2026-{payment_counter:05d}"
            payment_counter += 1

            p = Payment.objects.filter(receipt_number=receipt_sn).first()
            if not p:
                p = Payment.objects.create(
                    bill=bill,
                    amount=pay_amount,
                    receipt_number=receipt_sn,
                    payment_date=bill.issue_date + timedelta(days=5),
                    posting_user=cashier,
                    remarks=f"Official receipt for bill {bill.bill_number}.",
                )
                bill.payment_status = status
                bill.save(update_fields=["payment_status"])

                AuditLog.objects.create(
                    actor=cashier,
                    action="post_payment",
                    target_type="billing.Payment",
                    target_id=p.pk,
                    reason=f"Posted {status} payment OR#{receipt_sn} for {bill.bill_number}.",
                    new_snapshot={
                        "receipt_number": p.receipt_number,
                        "amount": str(p.amount),
                        "bill_number": bill.bill_number,
                        "account_number": bill.account.account_number,
                    },
                )
            payments.append(p)

        return payments

    def _provision_import_batch_examples(self, staff_users: dict[str, User]) -> ReadingImportBatch:
        """Create previewed import batch with valid, abnormal, duplicate, and error rows."""
        supervisor = staff_users["supervisor"]
        filename = "demo_reading_import_exceptions.csv"

        batch = ReadingImportBatch.objects.filter(original_filename=filename).first()
        if batch:
            return batch

        csv_lines = [
            "account_number,meter_serial_number,billing_period,reading_date,current_reading,remarks",
            "ACC-2026-0001,MTR-2026-0001,2026-10,2026-10-18,175.000,Normal reading for October",
            "ACC-2026-0002,MTR-2026-0002,2026-10,2026-10-18,950.000,Abnormal spike usage reading",
            "ACC-2026-0001,MTR-2026-0001,2026-10,2026-10-18,175.000,Duplicate row in same batch",
            "ACC-2026-0003,MTR-2026-0003,2026-10,2026-10-18,10.000,Negative consumption reading",
            "ACC-2026-9999,MTR-2026-9999,2026-10,2026-10-18,120.000,Non-existent account",
            "ACC-2026-0004,MTR-WRONG-9999,2026-10,2026-10-18,130.000,Wrong meter for account",
        ]
        csv_content = "\n".join(csv_lines) + "\n"

        batch = ReadingImportBatch(
            original_filename=filename,
            uploader=supervisor,
            notes="Sample demo CSV batch with valid, abnormal, duplicate, and invalid rows.",
            status=ReadingImportBatch.Status.PREVIEWED,
            total_rows=6,
            valid_rows_count=2,
            error_rows_count=4,
        )
        batch.file.save(filename, ContentFile(csv_content.encode("utf-8")), save=False)
        batch.save()

        rows = [
            ReadingImportRow(
                batch=batch,
                row_number=1,
                status=ReadingImportRow.Status.VALID,
                account_number="ACC-2026-0001",
                meter_serial_number="MTR-2026-0001",
                billing_period="2026-10",
                reading_date=date(2026, 10, 18),
                current_reading=Decimal("175.000"),
                previous_reading=Decimal("158.500"),
                consumption=Decimal("16.500"),
                is_abnormal=False,
                remarks="Normal reading for October cycle",
                raw_data={"account_number": "ACC-2026-0001", "current_reading": "175.000"},
            ),
            ReadingImportRow(
                batch=batch,
                row_number=2,
                status=ReadingImportRow.Status.VALID,
                account_number="ACC-2026-0002",
                meter_serial_number="MTR-2026-0002",
                billing_period="2026-10",
                reading_date=date(2026, 10, 18),
                current_reading=Decimal("950.000"),
                previous_reading=Decimal("415.000"),
                consumption=Decimal("535.000"),
                is_abnormal=True,
                remarks="Abnormal spike consumption reading",
                raw_data={"account_number": "ACC-2026-0002", "current_reading": "950.000"},
            ),
            ReadingImportRow(
                batch=batch,
                row_number=3,
                status=ReadingImportRow.Status.INVALID,
                error_message=(
                    "Duplicate reading for account 'ACC-2026-0001' and period '2026-10' in file."
                ),
                account_number="ACC-2026-0001",
                meter_serial_number="MTR-2026-0001",
                billing_period="2026-10",
                reading_date=date(2026, 10, 18),
                current_reading=Decimal("175.000"),
                remarks="Duplicate row in same batch",
                raw_data={"account_number": "ACC-2026-0001", "current_reading": "175.000"},
            ),
            ReadingImportRow(
                batch=batch,
                row_number=4,
                status=ReadingImportRow.Status.INVALID,
                error_message=(
                    "Negative consumption: current (10.000) is less than previous (160.000)."
                ),
                account_number="ACC-2026-0003",
                meter_serial_number="MTR-2026-0003",
                billing_period="2026-10",
                reading_date=date(2026, 10, 18),
                current_reading=Decimal("10.000"),
                previous_reading=Decimal("160.000"),
                remarks="Negative consumption vs prior reading",
                raw_data={"account_number": "ACC-2026-0003", "current_reading": "10.000"},
            ),
            ReadingImportRow(
                batch=batch,
                row_number=5,
                status=ReadingImportRow.Status.INVALID,
                error_message="Account 'ACC-2026-9999' not found.",
                account_number="ACC-2026-9999",
                meter_serial_number="MTR-2026-9999",
                billing_period="2026-10",
                reading_date=date(2026, 10, 18),
                current_reading=Decimal("120.000"),
                remarks="Non-existent account",
                raw_data={"account_number": "ACC-2026-9999", "current_reading": "120.000"},
            ),
            ReadingImportRow(
                batch=batch,
                row_number=6,
                status=ReadingImportRow.Status.INVALID,
                error_message="Meter 'MTR-WRONG-9999' not found.",
                account_number="ACC-2026-0004",
                meter_serial_number="MTR-WRONG-9999",
                billing_period="2026-10",
                reading_date=date(2026, 10, 18),
                current_reading=Decimal("130.000"),
                remarks="Meter does not belong to account",
                raw_data={"account_number": "ACC-2026-0004", "current_reading": "130.000"},
            ),
        ]
        ReadingImportRow.objects.bulk_create(rows)
        return batch
