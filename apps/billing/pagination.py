"""Pagination helpers for REST API list endpoints."""

from rest_framework.pagination import PageNumberPagination


class StandardPageNumberPagination(PageNumberPagination):
    """Default page-number pagination for DRF ViewSets (e.g. Payments)."""

    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200


def parse_limit_offset(
    query_params,
    *,
    default_limit: int = 100,
    max_limit: int = 200,
) -> tuple[int, int]:
    """Parse and validate optional limit/offset query parameters for v1 array endpoints."""
    raw_limit = query_params.get("limit")
    if raw_limit is None:
        limit = default_limit
    else:
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid limit. Expected a positive integer.") from exc
        if limit < 1 or limit > max_limit:
            raise ValueError(
                f"Invalid limit '{limit}'. Expected an integer between 1 and {max_limit}."
            )

    raw_offset = query_params.get("offset")
    if raw_offset is None:
        offset = 0
    else:
        try:
            offset = int(raw_offset)
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid offset. Expected a non-negative integer.") from exc
        if offset < 0:
            raise ValueError(f"Invalid offset '{offset}'. Expected a non-negative integer.")

    return limit, offset
