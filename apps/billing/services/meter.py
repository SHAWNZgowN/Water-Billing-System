from datetime import date
from typing import Optional

from django.db import transaction

from ..models import Meter, WaterAccount


class MeterService:
    """Service layer for meter lifecycle and business rules."""

    @classmethod
    @transaction.atomic
    def install_meter(
        cls,
        account: WaterAccount,
        serial_number: str,
        size: str,
        installation_date: date,
        initial_reading: float = 0,
    ) -> Meter:
        """Install a new active meter on a water account."""
        meter = Meter(
            account=account,
            serial_number=serial_number,
            size=size,
            installation_date=installation_date,
            initial_reading=initial_reading,
            is_active=True,
        )
        meter.save()
        return meter

    @staticmethod
    @transaction.atomic
    def retire_meter(
        meter: Meter,
        retired_at: Optional[date] = None,
        reason: str = "",
    ) -> Meter:
        """Retire an active meter."""
        retirement_date = retired_at or date.today()
        meter.is_active = False
        meter.retired_at = retirement_date
        meter.retirement_reason = reason
        meter.save()
        return meter
