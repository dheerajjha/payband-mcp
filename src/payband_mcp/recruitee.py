"""Recruitee's public offers API, used widely by European employers.

Recruitee exposes an unauthenticated JSON feed at
``https://{slug}.recruitee.com/api/offers/`` with ``Allow: /`` in
``robots.txt``. Each offer carries a structured ``salary`` object alongside
HTML ``description`` and ``requirements`` fields.

Two quirks verified against live boards (e.g. ``channable`` and ``bunq``):

* **Numeric strings.** ``salary.min`` and ``salary.max`` arrive as strings
  (``"3750"``, ``"5250"``), not JSON numbers, or ``None`` when omitted.
* **Period may be absent.** When ``salary.period`` is missing or unrecognised,
  we report ``interval: None`` and ``interval_stated: False`` rather than
  guessing annual, matching Keka's honesty rule.
"""

from __future__ import annotations

from typing import Any

from . import money

BASE = "https://{board}.recruitee.com/api/offers/"

_PERIOD = {
    "year": "year",
    "yearly": "year",
    "annual": "year",
    "annually": "year",
    "month": "month",
    "monthly": "month",
    "week": "week",
    "weekly": "week",
    "day": "day",
    "daily": "day",
    "hour": "hour",
    "hourly": "hour",
}


def _to_number(raw: Any) -> float | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw) if raw > 0 else None
    if isinstance(raw, str):
        cleaned = raw.strip().replace(",", "")
        if not cleaned:
            return None
        try:
            val = float(cleaned)
        except ValueError:
            return None
        return val if val > 0 else None
    return None


def structured_pay(offer: dict[str, Any]) -> dict[str, Any] | None:
    """Extract Recruitee's structured salary object, or None when absent."""
    band = offer.get("salary")
    if not isinstance(band, dict):
        return None
    low = _to_number(band.get("min"))
    high = _to_number(band.get("max"))
    if low is None and high is None:
        return None
    if low is None:
        low = high
    if high is None:
        high = low
    if high < low:
        low, high = high, low

    currency = (band.get("currency") or "").strip().upper()
    if not currency:
        return None

    raw_period = (band.get("period") or "").strip().lower()
    interval = _PERIOD.get(raw_period)
    return {
        "min": low,
        "max": high,
        "currency": currency,
        "interval": interval,
        "interval_stated": interval is not None,
        "basis": "base",
        "source": "structured",
    }


def pay(offer: dict[str, Any], location_text: str = "") -> dict[str, Any] | None:
    """Structured salary when present, else parsed from description/requirements."""
    structured = structured_pay(offer)
    if structured:
        return structured
    body = (offer.get("description") or "") + " " + (offer.get("requirements") or "")
    return money.parse(body, location=location_text)


def location(offer: dict[str, Any]) -> str:
    """Human-readable location string from a Recruitee offer."""
    if offer.get("location"):
        return str(offer["location"])
    parts = [
        str(offer[k]).strip()
        for k in ("city", "state_name", "country")
        if offer.get(k)
    ]
    return ", ".join(parts)
