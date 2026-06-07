"""In-memory store for CSV-serializable results with TTL expiry.

Results are stored as CSV text keyed by a UUID, with metadata for
resource-template retrieval via the MCP server.
"""

from __future__ import annotations

import csv
import io
import time
import uuid
from dataclasses import dataclass
from typing import Any

TTL = 600  # seconds

RESERVED_PUT_KEYS: frozenset[str] = frozenset({
    "result_id",
    "format",
    "resource_uri",
    "row_count",
    "columns",
    "expires_at",
})


@dataclass
class StoredResult:
    """A stored result with metadata and CSV text."""

    result_id: str
    csv_text: str
    row_count: int
    columns: list[str]
    created_at: float
    expires_at: float
    metadata: dict[str, Any]


_store: dict[str, StoredResult] = {}


def put(
    *,
    rows: list[dict[str, Any]],
    resource_prefix: str,
    **extra_meta: Any,
) -> tuple[dict[str, Any], str]:
    """Serialize *rows* to CSV, store, and return (metadata, csv_text).

    Parameters
    ----------
    rows : list[dict]
        List of rows to store as CSV.
    resource_prefix : str
        Prefix for the resource URI (e.g. ``"option-chain"`` produces
        ``mm://option-chain/{result_id}``).
    **extra_meta
        Extra keyword arguments included in the returned metadata dict.

    Returns
    -------
    tuple[dict, str]
        (metadata dict, csv_text). The metadata dict has keys:
        result_id, format, resource_uri, row_count, columns, expires_at,
        plus all ``**extra_meta`` kwargs.
    """
    if bad_keys := RESERVED_PUT_KEYS & extra_meta.keys():
        raise ValueError(
            f"extra_meta contains reserved key(s): {', '.join(sorted(bad_keys))}"
        )

    # Purge expired entries before inserting
    now = time.time()
    expired = [k for k, v in _store.items() if now > v.expires_at]
    for k in expired:
        del _store[k]

    if not rows:
        columns: list[str] = []
        csv_text = ""
    else:
        columns = list(rows[0].keys())
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
        csv_text = buf.getvalue()

    result_id = uuid.uuid4().hex
    stored = StoredResult(
        result_id=result_id,
        csv_text=csv_text,
        row_count=len(rows),
        columns=columns,
        created_at=now,
        expires_at=now + TTL,
        metadata=extra_meta,
    )
    store_key = f"{resource_prefix}:{result_id}"
    _store[store_key] = stored

    metadata = {
        "result_id": result_id,
        "resource_prefix": resource_prefix,
        "format": "csv",
        "resource_uri": f"mm://{resource_prefix}/{result_id}",
        "row_count": stored.row_count,
        "columns": columns,
        "expires_at": stored.expires_at,
        **extra_meta,
    }
    return metadata, csv_text


def get(result_id: str, resource_prefix: str) -> StoredResult | None:
    """Retrieve a stored result if it exists and hasn't expired.

    Parameters
    ----------
    result_id : str
        UUID hex string returned by ``put``.
    resource_prefix : str
        Prefix that was used when storing (e.g. ``"option-chain"``).
        This enforces namespace separation — a result stored under one
        prefix cannot be retrieved under another.
    """
    store_key = f"{resource_prefix}:{result_id}"
    stored = _store.get(store_key)
    if stored is None:
        return None
    if time.time() > stored.expires_at:
        del _store[store_key]
        return None
    return stored
