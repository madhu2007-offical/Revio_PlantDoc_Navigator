"""Per-section retrieval. Send only the manual pages relevant to the fault,
not the whole manual.

The implementation is deliberately boring: a keyword table that maps fault
text to page numbers. For three revisions of one model this is correct and
auditable; a plant with hundreds of models would want proper retrieval, but
rolling that in now would hide the cost saving behind a retrieval-quality
story we have no data for.

Always includes the two safety preamble pages (energy isolation and
pressure release), because every procedure in AX-200 manuals depends on
them. Procedure pages are added on keyword match. If no procedure keyword
matches the fault, falls back to ALL pages — never send an empty section,
because that makes the model guess."""

from __future__ import annotations

import re


# Keyword → page numbers in the AX-200 manual family. Page numbers are the
# same across Rev A, B and C by construction (see data/manuals/*.json):
#   page 1 — applicability and identification
#   page 2 — hazardous energy isolation (safety preamble)
#   page 3 — pressure release (safety preamble)
#   page 4 — drain / condensate procedure
PROCEDURE_KEYWORDS: dict[int, re.Pattern[str]] = {
    4: re.compile(r"\b(drain|oil|leak|leakage|receiver|condensate|blowdown)\b", re.IGNORECASE),
    1: re.compile(r"\b(serial|nameplate|revision|model|year|identity|applicability)\b", re.IGNORECASE),
}

SAFETY_PAGES = (2, 3)


def select_pages(fault_text: str, pages: list[dict]) -> list[dict]:
    """Return the manual pages relevant to this fault.

    Safety pages 2 and 3 are always included. Procedure pages are added
    when a keyword in PROCEDURE_KEYWORDS matches the fault text. When no
    procedure keywords match, falls back to the full page list so the model
    has something concrete to cite from."""
    by_page = {int(p["page"]): p for p in pages if "page" in p}
    chosen: set[int] = set(SAFETY_PAGES) & set(by_page.keys())
    text = fault_text or ""
    for page_no, pattern in PROCEDURE_KEYWORDS.items():
        if page_no in by_page and pattern.search(text):
            chosen.add(page_no)
    # If no procedure page matched, fall back to every page we were given —
    # better to send more than to send nothing.
    if not (chosen - set(SAFETY_PAGES)):
        chosen = set(by_page.keys())
    return [by_page[i] for i in sorted(chosen)]
