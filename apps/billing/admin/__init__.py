"""Admin registrations for apps.billing."""

from .account import WaterAccountAdmin
from .audit import AuditLogAdmin
from .bill import BillAdmin
from .classification import AccountClassificationAdmin
from .customer import CustomerAdmin
from .meter import MeterAdmin
from .payment import PaymentAdmin
from .reading import MeterReadingAdmin
from .reading_import import ReadingImportBatchAdmin, ReadingImportRowInline
from .route import RouteAdmin, RouteAssignmentAdmin, RouteStopAdmin
from .tariff import TariffAdmin, TariffBracketAdmin, TariffBracketInline

__all__ = [
    "AccountClassificationAdmin",
    "AuditLogAdmin",
    "BillAdmin",
    "CustomerAdmin",
    "MeterAdmin",
    "MeterReadingAdmin",
    "PaymentAdmin",
    "ReadingImportBatchAdmin",
    "ReadingImportRowInline",
    "RouteAdmin",
    "RouteAssignmentAdmin",
    "RouteStopAdmin",
    "TariffAdmin",
    "TariffBracketAdmin",
    "TariffBracketInline",
    "WaterAccountAdmin",
]
