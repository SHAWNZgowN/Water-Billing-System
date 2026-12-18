"""Private canonical payload and streaming image hashing for reading submission idempotency."""

import hashlib
import json
import logging
from datetime import date
from decimal import Decimal
from typing import Optional

from django.db.models.fields.files import FieldFile

from ..models import MeterReading

logger = logging.getLogger(__name__)


def compute_image_hash(image_file) -> str:
    """Compute SHA-256 hash of an uploaded image or stored file, preserving file pointer."""
    if not image_file:
        return ""
    pos = 0
    if hasattr(image_file, "tell"):
        try:
            pos = image_file.tell()
        except (OSError, ValueError):
            pos = 0
    if hasattr(image_file, "seek"):
        try:
            image_file.seek(0)
        except (OSError, ValueError):
            pass

    hasher = hashlib.sha256()
    try:
        if hasattr(image_file, "chunks"):
            for chunk in image_file.chunks():
                hasher.update(chunk)
        elif hasattr(image_file, "read"):
            while True:
                chunk = image_file.read(65536)
                if not chunk:
                    break
                if isinstance(chunk, str):
                    chunk = chunk.encode("utf-8")
                hasher.update(chunk)
        elif hasattr(image_file, "open"):
            with image_file.open("rb") as f:
                while True:
                    chunk = f.read(65536)
                    if not chunk:
                        break
                    hasher.update(chunk)
    finally:
        if hasattr(image_file, "seek"):
            try:
                image_file.seek(pos)
            except (OSError, ValueError):
                pass
        if isinstance(image_file, FieldFile):
            try:
                image_file.close()
            except (OSError, IOError) as exc:
                logger.debug("Failed to close FieldFile during hash calculation: %s", exc)
    return hasher.hexdigest()


def canonicalize_payload(
    *,
    account_number: str,
    meter_serial_number: str,
    billing_period: str,
    reading_date: date | str,
    current_reading: Decimal | str | float,
    remarks: str = "",
    image_hash: Optional[str] = None,
    meter_condition: str = "normal",
) -> dict:
    """Create a normalized canonical representation of a meter reading submission payload."""
    date_str = str(reading_date)
    if isinstance(reading_date, date):
        date_str = reading_date.isoformat()
    quantized_reading = Decimal(str(current_reading)).quantize(Decimal("0.001"))
    return {
        "account_number": str(account_number).strip(),
        "meter_serial_number": str(meter_serial_number).strip(),
        "billing_period": str(billing_period).strip(),
        "reading_date": date_str,
        "current_reading": str(quantized_reading),
        "remarks": (str(remarks) if remarks else "").strip(),
        "image_hash": str(image_hash).strip() if image_hash else "",
        "meter_condition": (str(meter_condition or "normal").strip().lower() or "normal"),
    }


def compute_canonical_payload_hash(canonical_payload: dict) -> str:
    """Compute SHA-256 hash for a canonical payload dictionary."""
    serialized = json.dumps(canonical_payload, sort_keys=True)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def is_payload_equivalent(reading: MeterReading, canonical_payload: dict) -> bool:
    """Verify whether an existing MeterReading matches a canonical submission payload."""
    payload_hash = compute_canonical_payload_hash(canonical_payload)
    if reading.canonical_payload_hash and reading.canonical_payload_hash == payload_hash:
        return True

    if reading.account.account_number != canonical_payload["account_number"]:
        return False
    if reading.meter.serial_number != canonical_payload["meter_serial_number"]:
        return False
    if reading.billing_period != canonical_payload["billing_period"]:
        return False
    if reading.reading_date.isoformat() != canonical_payload["reading_date"]:
        return False
    reading_quantized = Decimal(str(reading.current_reading)).quantize(Decimal("0.001"))
    payload_quantized = Decimal(canonical_payload["current_reading"]).quantize(Decimal("0.001"))
    if reading_quantized != payload_quantized:
        return False
    if (reading.remarks or "").strip() != canonical_payload["remarks"]:
        return False
    # Meter condition participates in idempotency: changed condition conflicts.
    expected_condition = (canonical_payload.get("meter_condition") or "normal").strip().lower()
    if (reading.meter_condition or "normal") != expected_condition:
        return False

    has_reading_image = bool(reading.meter_image and reading.meter_image.name)
    payload_img_hash = canonical_payload.get("image_hash") or ""
    has_payload_image = bool(payload_img_hash)
    if has_reading_image != has_payload_image:
        return False
    if has_reading_image:
        try:
            reading_img_hash = compute_image_hash(reading.meter_image)
            if reading_img_hash != payload_img_hash:
                return False
        except Exception:
            return False

    return True
