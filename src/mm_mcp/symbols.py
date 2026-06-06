"""Symbol normalisation helpers for Moomoo security codes.

In v1 only US equities are supported. Plain ticker symbols (e.g. ``AAPL``)
are normalised to the ``US.<ticker>`` format. Already-qualified codes are
preserved. Non-US codes are rejected.
"""

from __future__ import annotations

from typing import NamedTuple


class NormalizedResult(NamedTuple):
    codes: list[str]
    original: list[str]
    errors: list[str]


_US_PREFIX = "US."


def normalize_symbol(symbol: str) -> str:
    """Normalise a single symbol.

    * ``AAPL`` → ``US.AAPL``
    * ``US.AAPL`` → ``US.AAPL`` (unchanged)
    * ``HK.0001`` → raises ``ValueError`` (non-US market in v1)

    Raises
    ------
    ValueError
        If the symbol is already qualified with a non-US market prefix.
    """
    stripped = symbol.strip()
    if not stripped:
        raise ValueError("Symbol must not be empty")

    if "." in stripped:
        market, _ = stripped.split(".", 1)
        if market.upper() != "US":
            raise ValueError(
                f"Unsupported market '{market.upper()}' for symbol '{stripped}'. "
                "Only US market is supported in v1."
            )
        return stripped.upper()

    return f"{_US_PREFIX}{stripped.upper()}"


def normalize_symbols(symbols: list[str]) -> NormalizedResult:
    """Normalise a list of symbols.

    Returns a ``NormalizedResult`` with successfully normalised codes,
    the original inputs, and any errors.
    """
    codes: list[str] = []
    errors: list[str] = []

    for symbol in symbols:
        try:
            codes.append(normalize_symbol(symbol))
        except ValueError as exc:
            errors.append(str(exc))

    return NormalizedResult(codes=codes, original=symbols, errors=errors)
