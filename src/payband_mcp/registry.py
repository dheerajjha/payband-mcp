"""Verified tenant registry for boards whose tenant differs from the company name.

Keka and Workday tenants live on subdomains and site IDs that cannot be guessed
reliably from a company name (for example, Sony's Workday tenant is
``sonyglobal`` on ``wd1`` with site ``SonyGlobalCareers``, and India Health
Link's Keka tenant is ``ihl``). Rather than brute-forcing guesses, verified
mappings live in ``tenants.json`` and are consulted before slug guessing or
Workday host discovery.
"""

from __future__ import annotations

import functools
import json
import re
from importlib import resources
from typing import Any


def _normalise(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.strip().lower())


@functools.lru_cache(maxsize=1)
def load() -> dict[str, dict[str, Any]]:
    """Return the verified tenant table from ``tenants.json``."""
    raw = resources.files(__package__).joinpath("tenants.json").read_text(
        encoding="utf-8"
    )
    data = json.loads(raw)
    return {_normalise(k): dict(v) for k, v in data.items()}


def lookup(company: str, board: str | None = None) -> dict[str, Any] | None:
    """Look up a company in the verified tenant registry.

    When ``board`` is given (``"keka"`` or ``"workday"``), only entries for
    that board are returned. Returns ``None`` when no verified entry exists.
    """
    key = _normalise(company)
    if not key:
        return None
    entry = load().get(key)
    if not entry:
        return None
    if board and entry.get("board") != board:
        return None
    return dict(entry)
