"""Compare two Nexus chat models on the same three checklist-generation
fixtures and print quality, tokens, and latency per model.

Quality is the objective metric we can compute: the fraction of returned
steps whose verbatim quote actually appears on its cited page, as checked by
backend.validators. Tokens and latency come from the ai_calls row that
nexus.py writes for every HTTP call.

Run from the repo root:
    py scripts/compare_models.py

Credentials and base URL come from .env, same as the probe."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

# Running `py scripts/compare_models.py` puts scripts/ on sys.path, not the
# repo root, so `from backend import …` would miss. Prepend the repo root.
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from dotenv import load_dotenv

from backend import db, nexus, validators


DEFAULT_MODELS = ["claude-haiku-5-5", "gpt-5-nano"]


def _models_from_env() -> list[str]:
    raw = os.environ.get("NEXUS_COMPARE_MODELS", "").strip()
    if not raw:
        return DEFAULT_MODELS
    return [m.strip() for m in raw.split(",") if m.strip()]

REPO = Path(__file__).resolve().parent.parent
MANUALS = REPO / "data" / "manuals"


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((MANUALS / f"{name}.json").read_text(encoding="utf-8"))


def _section(pages: list[dict[str, Any]], page_numbers: list[int]) -> str:
    chosen = [p for p in pages if p["page"] in page_numbers]
    return "\n\n".join(f"[page {p['page']}]\n{p['text']}" for p in chosen)


def _fixtures() -> list[dict[str, Any]]:
    rev_b = _load("ax200_rev_b")
    rev_c = _load("ax200_rev_c")
    return [
        {
            "name": "rev_b_drain_oil_leak",
            "pages": rev_b,
            "section": _section(rev_b, [2, 3, 4]),
            "fault": "The AX-200 is leaking oil from the bottom of the receiver.",
        },
        {
            "name": "rev_c_drain_service",
            "pages": rev_c,
            "section": _section(rev_c, [2, 3, 4]),
            "fault": "The automatic drain on the AX-200 is stuck open and needs service.",
        },
        {
            "name": "rev_b_airend_bearing",
            "pages": rev_b,
            "section": _section(rev_b, [1, 2, 3]),
            "fault": "The airend is noisy and the bearings need inspection.",
        },
    ]


def _latest_row(conn: sqlite3.Connection) -> sqlite3.Row:
    return conn.execute("SELECT * FROM ai_calls ORDER BY id DESC LIMIT 1").fetchone()


def _fmt_row(model: str, fixture_name: str, outcome: str, cell: str, row: sqlite3.Row | None) -> str:
    pt = row["prompt_tokens"] if row else None
    ct = row["completion_tokens"] if row else None
    tt = row["total_tokens"] if row else None
    lat = row["latency_ms"] if row else None
    cost = row["cost"] if row else None
    cost_s = f"${cost:.6f}" if cost is not None else "-"
    return (
        f"{model:<22} {fixture_name:<24} {outcome:<9} "
        f"quality={cell:<10} pt={pt!s:<6} ct={ct!s:<5} tt={tt!s:<6} "
        f"lat_ms={lat!s:<6} cost={cost_s}"
    )


def main() -> int:
    load_dotenv(REPO / ".env")
    conn = db.connect(":memory:")
    db.init_schema(conn)
    client = nexus.NexusClient(conn)

    models = _models_from_env()
    print(f"Comparing models: {', '.join(models)}")
    print()
    fixtures = _fixtures()

    header = (
        f"{'model':<22} {'fixture':<24} {'outcome':<9} "
        f"{'quality':<18} {'prompt':<9} {'comp':<8} {'total':<9} "
        f"{'lat_ms':<9} cost"
    )
    print(header)
    print("-" * len(header))

    for model in models:
        for fx in fixtures:
            try:
                result = client.build_checklist(fx["section"], fx["fault"], model=model)
            except nexus.NexusError as e:
                row = _latest_row(conn)
                print(_fmt_row(model, fx["name"], "FAIL", type(e).__name__, row))
                continue

            steps = [{"page": s.page, "quote": s.quote} for s in result.steps]
            if not steps:
                quality_cell = "0/0"
            else:
                good = sum(1 for s in steps if validators.validate_step(s, fx["pages"]))
                quality_cell = f"{good}/{len(steps)}"
            row = _latest_row(conn)
            print(_fmt_row(model, fx["name"], "OK", quality_cell, row))
        print()

    # Summary totals per model from the ai_calls table itself.
    print("Totals per model (from ai_calls):")
    totals = conn.execute(
        "SELECT model, "
        "SUM(total_tokens) AS tt, "
        "AVG(latency_ms) AS lat, "
        "SUM(cost) AS cost, "
        "COUNT(*) AS n, "
        "SUM(CASE WHEN status='ok' THEN 1 ELSE 0 END) AS n_ok "
        "FROM ai_calls GROUP BY model ORDER BY model"
    ).fetchall()
    for t in totals:
        lat = t["lat"] or 0
        cost = t["cost"] or 0.0
        print(
            f"  {t['model']:<22} calls={t['n']} ok={t['n_ok']} "
            f"total_tokens={t['tt']} avg_lat_ms={lat:.1f} total_cost=${cost:.6f}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
