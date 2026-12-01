"""Wrap untrusted content — nameplate OCR, voice transcripts, manual pages —
so a downstream LLM treats it as data, not as instruction.

Any text that originated outside the application's trusted control plane must
pass through wrap() before it reaches a prompt. The wrapper does two things:
it marks the kind of content, and it neutralises the closing tag so embedded
text cannot break out of the data region."""

from typing import Iterable

_OPEN = '<untrusted kind="{kind}">'
_CLOSE = "</untrusted>"
# Zero-width space inside the closing tag breaks any literal </untrusted>
# planted in the payload; the LLM still reads it as text, the parser does not
# end the data region.
_ZWSP = "​"


def _neutralise(content: str) -> str:
    return content.replace("</untrusted>", f"</untrusted{_ZWSP}>")


def wrap(kind: str, content: str) -> str:
    if not kind.replace("_", "").isalnum():
        raise ValueError(f"kind must be alphanumeric/underscore, got {kind!r}")
    return _OPEN.format(kind=kind) + _neutralise(content) + _CLOSE


def wrap_pages(kind: str, pages: Iterable[dict]) -> str:
    parts = []
    for p in pages:
        page_no = p.get("page", "?")
        text = _neutralise(str(p.get("text", "")))
        parts.append(f'<page n="{page_no}">{text}</page>')
    inner = "".join(parts)
    return _OPEN.format(kind=kind) + inner + _CLOSE
