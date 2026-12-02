"""Tests for the keyword-driven per-section retrieval."""

from backend.retrieval import select_pages


PAGES = [
    {"page": 1, "text": "applicability"},
    {"page": 2, "text": "energy isolation"},
    {"page": 3, "text": "pressure release"},
    {"page": 4, "text": "drain procedure"},
]


def test_drain_fault_picks_safety_plus_drain_page():
    r = select_pages("the receiver is leaking oil", PAGES)
    assert [p["page"] for p in r] == [2, 3, 4]


def test_identity_fault_picks_safety_plus_page_one():
    r = select_pages("the serial on the nameplate is illegible", PAGES)
    assert 1 in [p["page"] for p in r]
    assert 2 in [p["page"] for p in r]
    assert 3 in [p["page"] for p in r]


def test_unknown_fault_falls_back_to_all_pages():
    r = select_pages("the airend is noisy and the bearings need inspection", PAGES)
    assert [p["page"] for p in r] == [1, 2, 3, 4]


def test_empty_fault_falls_back_to_all_pages():
    assert [p["page"] for p in select_pages("", PAGES)] == [1, 2, 3, 4]


def test_safety_pages_always_included_when_present():
    r = select_pages("leaking oil", PAGES)
    assert 2 in [p["page"] for p in r]
    assert 3 in [p["page"] for p in r]


def test_only_present_pages_returned():
    # Caller may pass a manual that's missing a page — we must not fabricate.
    short = [{"page": 2, "text": "x"}, {"page": 4, "text": "y"}]
    r = select_pages("oil leak", short)
    assert [p["page"] for p in r] == [2, 4]
