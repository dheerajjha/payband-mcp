"""Pay-transparency jurisdiction classifier for posting location strings.

An employer posting a Denver role with no salary range and an employer posting
a Bengaluru role with no range are not doing the same thing: Colorado requires
a range on covered postings, while India requires none.

Modeled on ``levels.py``: keys off explicit location markers only, returns
``"unknown"`` rather than guessing (for example, ``"Remote - US"`` does not
name a state), carries the matched evidence, and respects each law's
``effective_date`` rather than treating a missing band as a compliance verdict.
"""

from __future__ import annotations

import functools
import json
import re
from datetime import date
from importlib import resources
from typing import Any

# Non-US countries whose names collide with 2-letter US postal codes
# (e.g. CA=Canada, CO=Colombia, WA=Western Australia, IN=India, IL=Israel).
_NON_US_COUNTRY = re.compile(
    r"\b(?:india|canada|australia|colombia|germany|israel|united kingdom|uk"
    r"|singapore|japan|south korea|france|netherlands|poland|ireland|spain"
    r"|italy|sweden|switzerland|brazil|mexico|china|taiwan)\b",
    re.I,
)

# Non-Canada countries, to guard Canadian province codes like BC/ON.
_NON_CA_COUNTRY = re.compile(
    r"\b(?:united states|usa|u\.s\.a?\.|india|australia|united kingdom|uk"
    r"|singapore|japan|germany|france|netherlands)\b",
    re.I,
)


@functools.lru_cache(maxsize=1)
def load() -> list[dict[str, Any]]:
    """Return the jurisdiction table from ``jurisdictions.json``."""
    raw = resources.files(__package__).joinpath("jurisdictions.json").read_text(
        encoding="utf-8"
    )
    return json.loads(raw)


def _compiled_entries() -> list[tuple[dict[str, Any], list[re.Pattern[str]], re.Pattern[str] | None, re.Pattern[str] | None]]:
    return _build_compiled()


@functools.lru_cache(maxsize=1)
def _build_compiled():
    out = []
    for entry in load():
        text_patterns: list[re.Pattern[str]] = []
        for phrase in list(entry.get("names") or []) + list(entry.get("cities") or []):
            # Escape and match on word boundaries; phrases ending in a dot
            # (e.g. "Washington, D.C.") need lookahead rather than \b.
            esc = re.escape(phrase)
            end = r"(?!\w)" if not phrase[-1].isalnum() else r"\b"
            text_patterns.append(re.compile(rf"\b{esc}{end}", re.I))
        if entry.get("country_code"):
            cc = re.escape(entry["country_code"])
            text_patterns.append(re.compile(rf"(?:^|[\s,(-]){cc}(?:$|[\s,)-])"))

        us_code = entry.get("us_state_code")
        us_pat = (
            re.compile(
                rf"(?:,\s*|\(\s*|\b-\s*){re.escape(us_code)}(?=\s*(?:$|[,;)/|-]|US\b|USA\b|United States\b))"
            )
            if us_code
            else None
        )
        ca_code = entry.get("ca_province_code")
        ca_pat = (
            re.compile(
                rf"(?:,\s*|\(\s*|\b-\s*){re.escape(ca_code)}(?=\s*(?:$|[,;)/|-]|Canada\b|CA\b))"
            )
            if ca_code
            else None
        )
        out.append((entry, text_patterns, us_pat, ca_pat))
    return out


def _is_required_on(entry: dict[str, Any], as_of: date) -> bool:
    if not entry.get("required"):
        return False
    eff = entry.get("effective_date")
    if not eff:
        return True
    return date.fromisoformat(eff) <= as_of


def _match_segment(segment: str) -> list[tuple[dict[str, Any], str]]:
    """Return every (entry, matched_text) that explicitly matches one location segment."""
    has_non_us = bool(_NON_US_COUNTRY.search(segment))
    has_non_ca = bool(_NON_CA_COUNTRY.search(segment))
    hits: list[tuple[dict[str, Any], str]] = []
    for entry, text_patterns, us_pat, ca_pat in _compiled_entries():
        matched = None
        for pat in text_patterns:
            m = pat.search(segment)
            if m:
                matched = m.group(0).strip()
                break
        if matched is None and us_pat is not None and not has_non_us:
            m = us_pat.search(segment)
            if m:
                matched = entry["us_state_code"]
        if matched is None and ca_pat is not None and not has_non_ca:
            m = ca_pat.search(segment)
            if m:
                matched = entry["ca_province_code"]
        if matched is not None:
            hits.append((entry, matched))
    return hits


def classify(location: str | None, as_of: date | None = None) -> dict[str, Any]:
    """Classify whether a posting's location names a range-requiring jurisdiction.

    Returns a dict with:
    - ``status``: ``"required"``, ``"not_required"``, or ``"unknown"``
    - ``jurisdiction``: jurisdiction id (e.g. ``"US-CO"``, ``"IN"``) or ``None``
    - ``matched``: the explicit location marker that matched, or ``None``
    - ``effective_date``: ISO date string when the law took effect, or ``None``

    Never guesses on ambiguous strings like ``"Remote - US"`` or ``"United States"``,
    and returns ``"unknown"`` if a multi-location string mixes conflicting rules.
    """
    if not location or not location.strip():
        return {
            "status": "unknown",
            "jurisdiction": None,
            "matched": None,
            "effective_date": None,
        }

    today = as_of or date.today()
    segments = [s.strip() for s in re.split(r"[;|/]+", location) if s.strip()]
    all_hits: list[tuple[dict[str, Any], str]] = []
    seen_ids: set[str] = set()
    for seg in segments:
        for entry, matched in _match_segment(seg):
            if entry["id"] not in seen_ids:
                seen_ids.add(entry["id"])
                all_hits.append((entry, matched))

    if not all_hits:
        return {
            "status": "unknown",
            "jurisdiction": None,
            "matched": None,
            "effective_date": None,
        }

    statuses = {
        "required" if _is_required_on(entry, today) else "not_required"
        for entry, _ in all_hits
    }
    if len(statuses) > 1:
        # Multi-location posting spanning both required and non-required
        # jurisdictions: stay honest rather than silently picking one side.
        return {
            "status": "unknown",
            "jurisdiction": None,
            "matched": ", ".join(m for _, m in all_hits),
            "effective_date": None,
        }

    status = next(iter(statuses))
    primary, matched = all_hits[0]
    return {
        "status": status,
        "jurisdiction": primary["id"],
        "matched": matched,
        "effective_date": primary.get("effective_date"),
    }
