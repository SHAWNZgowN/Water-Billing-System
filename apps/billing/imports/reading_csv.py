import csv
from typing import Optional

from django.core.exceptions import ValidationError

REQUIRED_HEADERS = {
    "account_number": ["account_number", "account", "account_no"],
    "meter_serial_number": [
        "meter_serial_number",
        "meter_serial",
        "meter_number",
        "serial_number",
    ],
    "billing_period": ["billing_period", "period"],
    "reading_date": ["reading_date", "date"],
    "current_reading": ["current_reading", "reading"],
}


def read_content_bytes(file) -> bytes:
    """Extract bytes from supported uploaded-file representations."""
    if isinstance(file, bytes):
        return file
    if isinstance(file, str):
        return file.encode("utf-8")
    if hasattr(file, "read"):
        content = file.read()
        if isinstance(content, str):
            return content.encode("utf-8")
        return content
    raise ValidationError("Invalid file object provided.")


def validate_file_metadata(
    content_bytes: bytes, original_filename: str, max_size: int
) -> None:
    """Validate the CSV trust-boundary metadata."""
    if not original_filename or not original_filename.lower().endswith(".csv"):
        raise ValidationError("Only CSV files (.csv) are supported.")

    if not content_bytes or not content_bytes.strip():
        raise ValidationError("The uploaded CSV file is empty.")

    if len(content_bytes) > max_size:
        raise ValidationError(
            f"File size ({len(content_bytes)} bytes) exceeds limit of {max_size} bytes."
        )


def parse_csv_content(content_bytes: bytes):
    """Decode CSV content and return its reader plus canonical column mapping."""
    try:
        decoded_text = content_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            decoded_text = content_bytes.decode("latin-1")
        except Exception as exc:
            raise ValidationError(f"Unable to decode CSV file: {exc}")

    lines = decoded_text.splitlines()
    if not lines:
        raise ValidationError("The uploaded CSV file contains no content.")

    reader = csv.reader(lines)
    try:
        raw_headers = next(reader)
    except StopIteration:
        raise ValidationError("The uploaded CSV file is empty.")

    header_map = {
        idx: header.strip().lower().replace(" ", "_").replace("-", "_")
        for idx, header in enumerate(raw_headers)
    }

    field_to_col = {}
    missing = []
    for canon, aliases in REQUIRED_HEADERS.items():
        found_col = next(
            (idx for idx, norm_name in header_map.items() if norm_name in aliases),
            None,
        )
        if found_col is None:
            missing.append(canon)
        else:
            field_to_col[canon] = found_col

    if missing:
        raise ValidationError(f"Missing required CSV headers: {', '.join(missing)}.")

    remarks_col = next(
        (
            idx
            for idx, norm_name in header_map.items()
            if norm_name in ["remarks", "remark", "notes"]
        ),
        None,
    )
    return reader, header_map, field_to_col, remarks_col


def extract_row(
    row_values: list[str],
    header_map: dict[int, str],
    field_to_col: dict[str, int],
    remarks_col: Optional[int],
) -> tuple[dict[str, str], dict[str, str]]:
    """Return ``(raw_data, values)`` for a single CSV data row.

    ``raw_data`` keeps every header/value pair verbatim for traceability.
    ``values`` is keyed by the canonical names in :data:`REQUIRED_HEADERS` plus
    ``remarks``, with values stripped and missing columns empty.
    """
    raw_data = {
        header_map.get(col_idx, f"col_{col_idx}"): (
            row_values[col_idx] if col_idx < len(row_values) else ""
        )
        for col_idx in range(len(header_map))
    }
    values = {
        canon: row_values[col_idx].strip() if col_idx < len(row_values) else ""
        for canon, col_idx in field_to_col.items()
    }
    values["remarks"] = (
        row_values[remarks_col].strip()
        if remarks_col is not None and remarks_col < len(row_values)
        else ""
    )
    return raw_data, values
