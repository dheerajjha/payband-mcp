"""Pay-transparency jurisdiction classification and pay_bands split tests. Offline."""

from __future__ import annotations

from datetime import date

from payband_mcp import ats, jurisdictions, server


def test_jurisdiction_data_file_has_valid_effective_dates():
    rows = jurisdictions.load()
    assert rows
    for row in rows:
        assert row.get("id") and row.get("name")
        assert isinstance(row.get("required"), bool)
        if row["required"]:
            assert row.get("effective_date"), f"{row['id']} missing effective_date"
            date.fromisoformat(row["effective_date"])


def test_required_jurisdictions_are_classified():
    as_of = date(2026, 6, 1)
    cases = [
        ("Denver, CO", "US-CO"),
        ("San Francisco, CA", "US-CA"),
        ("New York, NY", "US-NY"),
        ("Seattle, WA", "US-WA"),
        ("Chicago, IL", "US-IL"),
        ("Boston, MA", "US-MA"),
        ("Washington, DC", "US-DC"),
        ("Vancouver, BC, Canada", "CA-BC"),
        ("Toronto, ON, Canada", "CA-ON"),
    ]
    for loc, expected_id in cases:
        res = jurisdictions.classify(loc, as_of=as_of)
        assert res["status"] == "required", f"{loc!r} -> {res}"
        assert res["jurisdiction"] == expected_id
        assert res["matched"]


def test_not_required_jurisdictions_are_classified():
    as_of = date(2026, 6, 1)
    cases = [
        ("Bengaluru, India", "IN"),
        ("Hyderabad, TS, India", "IN"),
        ("Singapore", "SG"),
        ("London, United Kingdom", "GB"),
        ("Austin, TX", "US-TX"),
        ("Perth, WA, Australia", "AU"),
    ]
    for loc, expected_id in cases:
        res = jurisdictions.classify(loc, as_of=as_of)
        assert res["status"] == "not_required", f"{loc!r} -> {res}"
        assert res["jurisdiction"] == expected_id


def test_ambiguous_locations_return_unknown_never_a_guess():
    as_of = date(2026, 6, 1)
    for loc in (
        "",
        None,
        "Remote",
        "Remote - US",
        "United States",
        "USA",
        "Remote - Canada",
        "Canada",
        "EMEA",
        "Global",
    ):
        res = jurisdictions.classify(loc, as_of=as_of)
        assert res["status"] == "unknown", f"{loc!r} -> {res}"
        assert res["jurisdiction"] is None


def test_effective_dates_are_respected():
    # Illinois HB 3129 took effect 2025-01-01.
    assert jurisdictions.classify("Chicago, IL", as_of=date(2024, 12, 31))["status"] == "not_required"
    assert jurisdictions.classify("Chicago, IL", as_of=date(2025, 1, 1))["status"] == "required"

    # Ontario Working for Workers Four Act took effect 2026-01-01.
    assert jurisdictions.classify("Toronto, ON, Canada", as_of=date(2025, 12, 31))["status"] == "not_required"
    assert jurisdictions.classify("Toronto, ON, Canada", as_of=date(2026, 1, 1))["status"] == "required"


def test_multi_location_strings_only_classify_when_jurisdictions_agree():
    as_of = date(2026, 6, 1)
    agree = jurisdictions.classify("San Francisco, CA; New York, NY", as_of=as_of)
    assert agree["status"] == "required"

    conflict = jurisdictions.classify("Denver, CO; Bengaluru, India", as_of=as_of)
    assert conflict["status"] == "unknown"
    assert conflict["matched"]  # evidence preserved


def test_pay_bands_splits_no_range_count_by_jurisdiction(monkeypatch):
    def silent(title, location):
        return {
            "title": title,
            "location": location,
            "url": f"https://example.com/{title}",
            "company": "Acme",
            "board": "greenhouse",
            "pay_known": True,
            "pay": None,
        }

    priced = {
        "title": "Senior Engineer",
        "location": "San Francisco, CA",
        "url": "https://example.com/priced",
        "company": "Acme",
        "board": "greenhouse",
        "pay_known": True,
        "pay": {
            "min": 180_000.0,
            "max": 220_000.0,
            "currency": "USD",
            "interval": "year",
            "interval_stated": True,
            "basis": "base",
            "source": "posting_text",
        },
    }

    postings = [
        priced,
        silent("Backend Engineer", "Denver, CO"),
        silent("Staff Engineer", "New York, NY"),
        silent("Frontend Engineer", "Bengaluru, India"),
        silent("Platform Engineer", "Singapore"),
        silent("Systems Engineer", "Remote - US"),
    ]
    monkeypatch.setattr(ats, "fetch_postings", lambda c, b=None, role="": ("greenhouse:acme", postings))
    monkeypatch.setattr(ats, "matching", lambda ps, role: ps)
    monkeypatch.setattr(ats, "enrich_pay", lambda ps, limit=40: None)

    out = server.pay_bands("Acme", "engineer")
    assert out["no_range_count"] == 5
    assert out["no_range_where_required"] == 2
    assert out["no_range_where_not_required"] == 2
    assert out["no_range_jurisdiction_unknown"] == 1
    assert (
        out["no_range_where_required"]
        + out["no_range_where_not_required"]
        + out["no_range_jurisdiction_unknown"]
        == out["no_range_count"]
    )
    by_loc = {row["location"]: row for row in out["publishes_no_range"]}
    assert by_loc["Denver, CO"]["jurisdiction"] == "US-CO"
    assert by_loc["Denver, CO"]["range_required"] == "required"
    assert by_loc["Bengaluru, India"]["jurisdiction"] == "IN"
    assert by_loc["Bengaluru, India"]["range_required"] == "not_required"
    assert by_loc["Remote - US"]["jurisdiction"] is None
    assert by_loc["Remote - US"]["range_required"] == "unknown"
