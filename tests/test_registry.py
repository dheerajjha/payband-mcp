"""Verified Keka and Workday tenant registry tests. Offline."""

from __future__ import annotations

import pytest

from payband_mcp import ats, keka, registry, workday


def test_registry_entries_have_valid_shape():
    table = registry.load()
    assert table, "tenants.json must not be empty"
    for key, entry in table.items():
        assert key == key.lower() and key.isalnum()
        assert entry["board"] in {"keka", "workday"}
        assert entry.get("tenant")
        if entry["board"] == "workday":
            assert entry.get("site")
            assert entry.get("host")


def test_keka_registry_resolves_company_name_without_guessing(monkeypatch):
    """India Health Link's Keka tenant is 'ihl', which slug guessing cannot find."""
    seen = []

    def fake_keka(tenant, portal=keka.DEFAULT_PORTAL, role=""):
        seen.append((tenant, portal, role))
        return [
            {
                "id": "101",
                "title": "Backend Engineer",
                "jobLocations": [{"city": "Bengaluru", "countryName": "India"}],
                "salaryRange": {
                    "minimum": 1_200_000,
                    "maximum": 1_800_000,
                    "currency": "INR",
                    "salaryPeriod": 4,
                },
            }
        ]

    def fail_get(url):
        pytest.fail(f"registry hit must not probe other boards: {url}")

    monkeypatch.setattr(keka, "list_postings", fake_keka)
    monkeypatch.setattr(ats, "_get", fail_get)

    board, postings = ats.fetch_postings("India Health Link", role="engineer")
    assert board == "keka:ihl"
    assert len(postings) == 1
    assert postings[0]["board"] == "keka"
    assert postings[0]["pay"]["currency"] == "INR"
    assert seen == [("ihl", keka.DEFAULT_PORTAL, "engineer")]


def test_workday_registry_short_circuits_discover(monkeypatch):
    """Sony's Workday tenant is 'sonyglobal', not 'sony'; registry skips discover()."""
    listed = []

    def fail_discover(tenant, user_agent=""):
        pytest.fail(f"workday.discover must not be called for registered tenant: {tenant}")

    def fake_list(host, tenant, site, role="", user_agent=""):
        listed.append((host, tenant, site, role))
        return [
            {
                "title": "Software Engineer",
                "locationsText": "San Diego, CA",
                "externalPath": "/job/San-Diego/Software-Engineer_JR-1",
            }
        ]

    monkeypatch.setattr(workday, "discover", fail_discover)
    monkeypatch.setattr(workday, "list_postings", fake_list)

    board, postings = ats.fetch_postings("Sony", role="engineer")
    assert board == "workday:sonyglobal/SonyGlobalCareers"
    assert len(postings) == 1
    assert listed == [
        ("sonyglobal.wd1.myworkdayjobs.com", "sonyglobal", "SonyGlobalCareers", "engineer")
    ]

    # Explicit board="workday:sony" also short-circuits discover().
    listed.clear()
    board2, postings2 = ats.fetch_postings("Sony", board="workday:sony", role="engineer")
    assert board2 == "workday:sonyglobal/SonyGlobalCareers"
    assert len(postings2) == 1
    assert listed == [
        ("sonyglobal.wd1.myworkdayjobs.com", "sonyglobal", "SonyGlobalCareers", "engineer")
    ]


def test_registry_matches_with_legal_suffix(monkeypatch):
    monkeypatch.setattr(
        keka,
        "list_postings",
        lambda tenant, portal=keka.DEFAULT_PORTAL, role="": [
            {"id": "1", "title": "QA Engineer", "jobLocations": []}
        ],
    )
    board, postings = ats.fetch_postings("Wingify Inc.")
    assert board == "keka:wingify"
    assert len(postings) == 1


def test_stale_registry_entry_falls_through_to_normal_probing(monkeypatch):
    """If a registered tenant errors, fetch_postings must fall back rather than crash."""
    monkeypatch.setattr(
        keka,
        "list_postings",
        lambda tenant, portal=keka.DEFAULT_PORTAL, role="": (_ for _ in ()).throw(
            keka.KekaNotFound(tenant)
        ),
    )
    monkeypatch.setattr(
        ats,
        "_get",
        lambda url: (
            {
                "jobs": [
                    {
                        "title": "Software Engineer",
                        "location": {"name": "Remote"},
                        "absolute_url": "https://boards.greenhouse.io/cars24/jobs/1",
                        "content": "",
                        "company_name": "Cars24",
                    }
                ]
            }
            if "greenhouse.io/v1/boards/cars24/" in url
            else (_ for _ in ()).throw(ats.BoardNotFound(url))
        ),
    )
    board, postings = ats.fetch_postings("Cars24")
    assert board == "greenhouse:cars24"
    assert len(postings) == 1
