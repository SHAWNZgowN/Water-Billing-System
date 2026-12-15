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


def read_content_bytes(file, max_size: Optional[int] = None) -> bytes:
    """Extract bytes from supported uploaded-file representations.

    When ``max_size`` is provided, enforces the limit before reading the full
    payload into memory (checking ``file.size`` first and bounding stream reads
    to ``max_size + 1`` bytes).
    """
    if isinstance(file, bytes):
        if max_size is not None and len(file) > max_size:
            raise ValidationError(
                f"File size ({len(file)} bytes) exceeds limit of {max_size} bytes."
            )
        return file
    if isinstance(file, str):
        encoded = file.encode("utf-8")
        if max_size is not None and len(encoded) > max_size:
            raise ValidationError(
                f"File size ({len(encoded)} bytes) exceeds limit of {max_size} bytes."
            )
        return encoded
    if hasattr(file, "read"):
        reported_size = getattr(file, "size", None)
        if max_size is not None and reported_size is not None and reported_size > max_size:
            raise ValidationError(
                f"File size ({reported_size} bytes) exceeds limit of {max_size} bytes."
            )
        content = file.read(max_size + 1) if max_size is not None else file.read()
        if isinstance(content, str):
            content = content.encode("utf-8")
        if max_size is not None and len(content) > max_size:
            raise ValidationError(
                f"File size ({len(content)} bytes) exceeds limit of {max_size} bytes."
            )
        return content
    raise ValidationError("Invalid file object provided.")


def validate_file_metadata(content_bytes: bytes, original_filename: str, max_size: int) -> None:
    """Validate the CSV trust-boundary metadata."""
    if not original_filename or not original_filename.lower().endswith(".csv"):
        raise ValidationError("Only CSV files (.csv) are supported.")

    if not content_bytes or not content_bytes.strip():
        raise ValidationError("The uploaded CSV file is empty.")

    if len(content_bytes) > max_size:
        raise ValidationError(
            f"File size ({len(content_bytes)} bytes) exceeds limit of {max_size} bytes."
        )


def _find_column(
    header_map: dict[int, str],
    raw_headers: list[str],
    canon: str,
    aliases: list[str],
    strict: bool = True,
) -> tuple[Optional[int], Optional[str]]:
    """Return ``(column_index_or_None, error_or_None)`` for one field.

    An exact ``canon`` match outranks any alias, so a file carrying both the
    canonical header and a friendly one uses the canonical column. Only a tie
    between two aliases is unresolvable, and that is reported as an error naming
    the operator's own headers rather than guessing.

    ``strict`` fields reject an unresolvable tie; optional ones (``remarks``,
    which feeds no validation) take the leftmost match instead, so a spare notes
    column cannot block an otherwise-valid upload.
    """
    matches = [idx for idx, name in header_map.items() if name in aliases]
    exact = [idx for idx in matches if header_map[idx] == canon]
    found = exact or matches
    if not found:
        return None, None
    if len(found) == 1 or not strict:
        return found[0], None
    listed = ", ".join(f"column {i + 1} ('{raw_headers[i].strip()}')" for i in sorted(found))
    return None, f"Ambiguous CSV headers for '{canon}': {listed}. Keep exactly one of them."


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
    ambiguous = []
    for canon, aliases in REQUIRED_HEADERS.items():
        found_col, error = _find_column(header_map, raw_headers, canon, aliases)
        if error:
            ambiguous.append(error)
        elif found_col is None:
            missing.append(canon)
        else:
            field_to_col[canon] = found_col

    problems = [f"Missing required CSV headers: {', '.join(missing)}."] if missing else []
    problems.extend(ambiguous)
    if problems:
        raise ValidationError(" ".join(problems))

    remarks_col, _ = _find_column(
        header_map, raw_headers, "remarks", ["remarks", "remark", "notes"], strict=False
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
