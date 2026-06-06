"""In-memory store for option chain results with TTL expiry.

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


@dataclass
class StoredResult:
    """A stored option chain result with metadata and CSV text."""

    result_id: str
    csv_text: str
    underlying: str
    row_count: int
    columns: list[str]
    created_at: float
    expires_at: float


_store: dict[str, StoredResult] = {}


def put(
    *,
    rows: list[dict[str, Any]],
    underlying: str,
    option_type: str | None,
    option_cond_type: str | None,
) -> dict[str, Any]:
    """Serialize *rows* to CSV, store, and return metadata dict.

    Returns a dict with keys: result_id, format, resource_uri,
    row_count, columns, expires_at, underlying, option_type,
    option_cond_type.
    """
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

    now = time.time()
    result_id = uuid.uuid4().hex
    stored = StoredResult(
        result_id=result_id,
        csv_text=csv_text,
        underlying=underlying,
        row_count=len(rows),
        columns=columns,
        created_at=now,
        expires_at=now + TTL,
    )
    _store[result_id] = stored

    return {
        "result_id": result_id,
        "format": "csv",
        "resource_uri": f"mm://option-chain/{result_id}",
        "row_count": stored.row_count,
        "columns": columns,
        "expires_at": stored.expires_at,
        "underlying": underlying,
        "option_type": option_type,
        "option_cond_type": option_cond_type,
    }


def get(result_id: str) -> StoredResult | None:
    """Retrieve a stored result if it exists and hasn't expired."""
    stored = _store.get(result_id)
    if stored is None:
        return None
    if time.time() > stored.expires_at:
        del _store[result_id]
        return None
    return stored
