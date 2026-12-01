"""Verify that each step's quote appears verbatim on its cited page of the
cited manual, after whitespace-and-case normalisation. One bad step rejects
the whole checklist."""

import re
from dataclasses import dataclass
from typing import Optional


_WHITESPACE = re.compile(r"\s+")


def normalize(text: str) -> str:
    return _WHITESPACE.sub(" ", text).strip().lower()


def _page_text(manual_pages: list[dict], page: int) -> Optional[str]:
    for p in manual_pages:
        if p.get("page") == page:
            return p.get("text", "")
    return None


def validate_step(step: dict, manual_pages: list[dict]) -> bool:
    page = step.get("page")
    quote = step.get("quote")
    if page is None or quote is None:
        return False
    page_text = _page_text(manual_pages, page)
    if page_text is None:
        return False
    return normalize(quote) in normalize(page_text)


@dataclass(frozen=True)
class ChecklistResult:
    ok: bool
    bad_index: Optional[int] = None
    reason: Optional[str] = None


def validate_checklist(steps: list[dict], manual_pages: list[dict]) -> ChecklistResult:
    """Short-circuit on the first failure. A single bad step rejects the lot,
    because a partially-trustworthy checklist is not a trustworthy checklist."""
    for i, step in enumerate(steps):
        if not validate_step(step, manual_pages):
            page = step.get("page")
            return ChecklistResult(
                ok=False,
                bad_index=i,
                reason=f"step {i} quote not found on page {page}",
            )
    return ChecklistResult(ok=True)
