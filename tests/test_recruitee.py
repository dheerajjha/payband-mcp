"""Recruitee public offers API adapter tests. Offline: literal payloads only."""

from __future__ import annotations

from payband_mcp import ats, recruitee


def test_structured_salary_parses_string_numbers_and_period():
    """Live Recruitee boards (e.g. channable) return min/max as strings."""
    offer = {
        "title": "Customer Success Manager France",
        "salary": {"min": "3750", "max": "5250", "period": "month", "currency": "EUR"},
    }
    assert recruitee.structured_pay(offer) == {
        "min": 3750.0,
        "max": 5250.0,
        "currency": "EUR",
        "interval": "month",
        "interval_stated": True,
        "basis": "base",
        "source": "structured",
    }


def test_structured_salary_without_period_does_not_guess_annual():
    offer = {
        "title": "Backend Engineer",
        "salary": {"min": "70000", "max": "90000", "period": None, "currency": "EUR"},
    }
    pay = recruitee.structured_pay(offer)
    assert pay is not None
    assert pay["interval"] is None
    assert pay["interval_stated"] is False


def test_structured_salary_without_currency_is_ignored():
    offer = {
        "title": "Backend Engineer",
        "salary": {"min": "70000", "max": "90000", "period": "year", "currency": None},
    }
    assert recruitee.structured_pay(offer) is None


def test_falls_back_to_description_and_requirements_with_location():
    offer = {
        "title": "Senior Software Engineer",
        "location": "Toronto, Ontario, Canada",
        "salary": {"min": None, "max": None, "period": None, "currency": None},
        "description": "<p>Build core platform services.</p>",
        "requirements": "<p>Compensation: $140,000 - $175,000 per year.</p>",
    }
    pay = recruitee.pay(offer, offer["location"])
    assert pay is not None
    assert (pay["min"], pay["max"], pay["currency"]) == (140000.0, 175000.0, "CAD")
    assert pay["interval"] == "year"
    assert pay["interval_stated"] is True
    assert pay["source"] == "posting_text"


def test_location_falls_back_to_city_state_country():
    assert (
        recruitee.location({"city": "Amsterdam", "state_name": "Noord-Holland", "country": "Netherlands"})
        == "Amsterdam, Noord-Holland, Netherlands"
    )
    assert recruitee.location({"location": "Utrecht, Netherlands", "city": "Utrecht"}) == "Utrecht, Netherlands"


def test_ats_recruitee_explicit_board_and_status_filtering(monkeypatch):
    payload = {
        "offers": [
            {
                "title": "Software Engineer",
                "status": "published",
                "company_name": "Channable",
                "location": "Utrecht, Netherlands",
                "careers_url": "https://jobs.channable.com/o/software-engineer",
                "salary": {"min": "4500", "max": "6000", "period": "month", "currency": "EUR"},
                "description": "",
                "requirements": "",
            },
            {
                "title": "Archived Role",
                "status": "closed",
                "company_name": "Channable",
                "location": "Utrecht, Netherlands",
                "careers_url": "https://jobs.channable.com/o/archived-role",
                "salary": {"min": "4000", "max": "5000", "period": "month", "currency": "EUR"},
            },
        ]
    }
    seen = []

    def fake_get(url):
        seen.append(url)
        return payload

    monkeypatch.setattr(ats, "_get", fake_get)
    board, postings = ats.fetch_postings("Channable", board="recruitee:channable")

    assert board == "recruitee:channable"
    assert seen == ["https://channable.recruitee.com/api/offers/"]
    assert len(postings) == 1
    assert postings[0] == {
        "title": "Software Engineer",
        "location": "Utrecht, Netherlands",
        "url": "https://jobs.channable.com/o/software-engineer",
        "pay": {
            "min": 4500.0,
            "max": 6000.0,
            "currency": "EUR",
            "interval": "month",
            "interval_stated": True,
            "basis": "base",
            "source": "structured",
        },
        "company": "Channable",
        "board": "recruitee",
    }
