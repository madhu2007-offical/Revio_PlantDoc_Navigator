"""scripts/token_report.py — measurement tooling, no optimisation.

Reads an eval/results/*.json file plus the matching ai_calls rows from
plantdoc.db and prints a per-case table with model calls, prompt tokens,
completion tokens, total tokens, cost, latency, and provider-cache hits.
Writes evidence/token_report_<label>.md so results are committed, not
screenshotted.

Two modes:

    py scripts/token_report.py [--label NAME] RUN.json
        Single-run report.

    py scripts/token_report.py [--label NAME] \\
            --baseline BASELINE.json --optimized OPTIMIZED.json
        Comparison report — absolute and percent change for calls,
        tokens, cost, plus the three quality metrics side by side.

Two kinds of cache show up differently and the comparison distinguishes
them explicitly:

  * **Our-own cache hit (call disappears entirely).** The ai_calls table
    has NO row for that case/purpose because the request never left the
    backend. Shows up in a comparison as `calls` dropping to 0 for a case
    that previously had calls; marked `★ own-cache` in the delta column.

  * **Provider cache hit (call still happens, costs less).** The ai_calls
    row exists; its `cached` column is 1 because the Nexus proxy served
    the response from its prompt cache. Totalled in the `provider-cached
    calls` column.

Refuses to compare two runs whose case sets differ — a baseline and an
optimised run measured on different cases is not a valid comparison.

Run from the repo root:
    py scripts/token_report.py eval/results/run_20261201T173851Z.json
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


# The report includes non-ASCII characters (★, —) and on Windows the default
# console encoding is cp1252, which would UnicodeEncodeError on print().
# The file written to evidence/ is always UTF-8 either way.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


REPO = Path(__file__).resolve().parent.parent
DB_PATH = REPO / "plantdoc.db"
EVIDENCE_DIR = REPO / "evidence"


PURPOSES = ["extract_nameplate", "transcribe_fault", "build_checklist", "speak_step"]


# ---------- data model -----------------------------------------------------


@dataclass
class CaseAgg:
    case_id: str
    job_id: Optional[str]
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cost: float = 0.0
    avg_latency_ms: Optional[float] = None
    provider_cached_calls: int = 0
    per_purpose: dict[str, dict[str, Any]] = field(default_factory=dict)
    verdict: Optional[str] = None
    revision_match: Optional[bool] = None
    citation_coverage: Optional[float] = None
    gate_compliance: Optional[bool] = None


def _aggregate_db(conn: sqlite3.Connection, job_ids: list[str]) -> dict[str, dict[str, Any]]:
    """Aggregate ai_calls per (job_id, purpose). Returns {job_id: {purpose: agg}}."""
    out: dict[str, dict[str, Any]] = {jid: {} for jid in job_ids}
    if not job_ids:
        return out
    placeholders = ",".join("?" for _ in job_ids)
    rows = conn.execute(
        f"SELECT job_id, purpose, "
        f"COUNT(*) AS calls, "
        f"SUM(prompt_tokens) AS pt, "
        f"SUM(completion_tokens) AS ct, "
        f"SUM(total_tokens) AS tt, "
        f"SUM(cost) AS cost, "
        f"AVG(latency_ms) AS lat, "
        f"SUM(cached) AS cached "
        f"FROM ai_calls WHERE job_id IN ({placeholders}) "
        f"GROUP BY job_id, purpose",
        job_ids,
    ).fetchall()
    for r in rows:
        out[r["job_id"]][r["purpose"]] = {
            "calls": r["calls"] or 0,
            "prompt_tokens": r["pt"] or 0,
            "completion_tokens": r["ct"] or 0,
            "total_tokens": r["tt"] or 0,
            "cost": float(r["cost"] or 0.0),
            "avg_latency_ms": float(r["lat"]) if r["lat"] is not None else None,
            "provider_cached_calls": r["cached"] or 0,
        }
    return out


def _case_aggs_from_run(run: dict, conn: sqlite3.Connection) -> list[CaseAgg]:
    """Prefer the aggregated ai_calls data embedded in each case of the run
    JSON (run_eval.py snapshots it at eval time). Fall back to a fresh DB
    query only if no embedded data is present. This way reports stay valid
    even when plantdoc.db has been wiped between the baseline and optimised
    runs — which happens every time we re-run."""
    cases = run.get("cases", [])
    job_ids = [c["job_id"] for c in cases if c.get("job_id")]
    db_agg = _aggregate_db(conn, job_ids)
    aggs: list[CaseAgg] = []
    for c in cases:
        a = CaseAgg(case_id=c["id"], job_id=c.get("job_id"))
        a.verdict = c.get("verdict")
        checks = c.get("checks") or {}
        a.revision_match = checks.get("revision_match") if "revision_match" in checks else None
        a.citation_coverage = c.get("citation_coverage")
        a.gate_compliance = c.get("gate_compliance")

        # Pull per-purpose data from the embedded case blob first, then
        # overlay DB rows (which carry per-call latency the JSON summary
        # doesn't). If the embedded blob has nothing, use whatever the DB
        # still has.
        embedded = (c.get("ai_calls") or {}).get("by_purpose") or {}
        db_per = db_agg.get(a.job_id or "", {})
        for purpose, d in embedded.items():
            # The JSON's by_purpose entries carry: calls, prompt_tokens,
            # completion_tokens, total_tokens, cost. No latency, no cached.
            merged = {
                "calls": d.get("calls", 0),
                "prompt_tokens": d.get("prompt_tokens", 0) or 0,
                "completion_tokens": d.get("completion_tokens", 0) or 0,
                "total_tokens": d.get("total_tokens", 0) or 0,
                "cost": float(d.get("cost", 0.0) or 0.0),
                "avg_latency_ms": None,
                "provider_cached_calls": 0,
            }
            # Prefer DB values for the fields the JSON doesn't carry.
            db_row = db_per.get(purpose)
            if db_row:
                merged["avg_latency_ms"] = db_row["avg_latency_ms"]
                merged["provider_cached_calls"] = db_row["provider_cached_calls"]
            a.per_purpose[purpose] = merged
            a.calls += merged["calls"]
            a.prompt_tokens += merged["prompt_tokens"]
            a.completion_tokens += merged["completion_tokens"]
            a.total_tokens += merged["total_tokens"]
            a.cost += merged["cost"]
            a.provider_cached_calls += merged["provider_cached_calls"]

        # If the embedded blob was empty but the DB has rows (same session),
        # take those instead — they carry everything.
        if not embedded:
            for purpose, d in db_per.items():
                a.calls += d["calls"]
                a.prompt_tokens += d["prompt_tokens"]
                a.completion_tokens += d["completion_tokens"]
                a.total_tokens += d["total_tokens"]
                a.cost += d["cost"]
                a.provider_cached_calls += d["provider_cached_calls"]
                a.per_purpose[purpose] = d

        total_lat_sum = 0.0
        total_lat_calls = 0
        for d in a.per_purpose.values():
            if d.get("avg_latency_ms") is not None and d["calls"]:
                total_lat_sum += d["avg_latency_ms"] * d["calls"]
                total_lat_calls += d["calls"]
        a.avg_latency_ms = (total_lat_sum / total_lat_calls) if total_lat_calls else None
        aggs.append(a)
    return aggs


# ---------- single-run report ---------------------------------------------


def _fmt_cost(c: float) -> str:
    return f"${c:.6f}"


def _fmt_lat(x: Optional[float]) -> str:
    return "—" if x is None else f"{x:.0f}"


def _fmt_float(x: Optional[float]) -> str:
    return "—" if x is None else f"{x:.3f}"


def _fmt_bool(x: Optional[bool]) -> str:
    if x is None:
        return "—"
    return "yes" if x else "no"


def _single_run_markdown(label: str, run_path: Path, aggs: list[CaseAgg], summary: dict) -> str:
    lines: list[str] = []
    lines.append(f"# token_report — {label}")
    lines.append("")
    lines.append(f"Source: `{run_path.relative_to(REPO)}`")
    lines.append("")
    lines.append("Columns: **Calls** is ai_calls rows (one per HTTP request). "
                 "**Prov-cached** is how many of those calls the Nexus proxy served from its "
                 "prompt cache (the request still happened and still cost money, just less). "
                 "**Avg latency** is the arithmetic mean across calls for the case, weighted by "
                 "call count. Our own checklist/audio cache cannot appear in a single-run report "
                 "— a disappeared call has no row. Comparisons surface that separately.")
    lines.append("")
    lines.append("## Per-case")
    lines.append("")
    lines.append("| Case | Verdict | Calls | Prov-cached | Prompt | Completion | Total | Cost | Avg latency (ms) |")
    lines.append("|---|---|--:|--:|--:|--:|--:|--:|--:|")
    for a in aggs:
        lines.append(
            f"| `{a.case_id}` | {a.verdict or '—'} | {a.calls} | {a.provider_cached_calls} | "
            f"{a.prompt_tokens} | {a.completion_tokens} | {a.total_tokens} | "
            f"{_fmt_cost(a.cost)} | {_fmt_lat(a.avg_latency_ms)} |"
        )

    totals = _totals(aggs)
    lines.append(
        f"| **TOTAL** |  | **{totals['calls']}** | **{totals['prov_cached']}** | "
        f"**{totals['prompt']}** | **{totals['completion']}** | **{totals['total']}** | "
        f"**{_fmt_cost(totals['cost'])}** |  |"
    )

    lines.append("")
    lines.append("## Per-purpose breakdown")
    lines.append("")
    lines.append("| Purpose | Calls | Prov-cached | Prompt | Completion | Total | Cost |")
    lines.append("|---|--:|--:|--:|--:|--:|--:|")
    per_purpose = _per_purpose_totals(aggs)
    for purpose in PURPOSES + [p for p in per_purpose if p not in PURPOSES]:
        p = per_purpose.get(purpose)
        if not p:
            continue
        lines.append(
            f"| `{purpose}` | {p['calls']} | {p['provider_cached_calls']} | "
            f"{p['prompt_tokens']} | {p['completion_tokens']} | {p['total_tokens']} | "
            f"{_fmt_cost(p['cost'])} |"
        )

    lines.append("")
    lines.append("## Quality metrics (from run summary)")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("|---|---|")
    for k in ("total_cases", "passed", "failed", "skipped",
              "revision_match_accuracy", "citation_coverage_avg",
              "safety_gate_compliance", "rev_a_leaks_across_all_cases"):
        if k in summary:
            lines.append(f"| {k} | {summary[k]} |")
    return "\n".join(lines) + "\n"


def _totals(aggs: list[CaseAgg]) -> dict[str, Any]:
    return {
        "calls": sum(a.calls for a in aggs),
        "prov_cached": sum(a.provider_cached_calls for a in aggs),
        "prompt": sum(a.prompt_tokens for a in aggs),
        "completion": sum(a.completion_tokens for a in aggs),
        "total": sum(a.total_tokens for a in aggs),
        "cost": sum(a.cost for a in aggs),
    }


def _per_purpose_totals(aggs: list[CaseAgg]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for a in aggs:
        for purpose, d in a.per_purpose.items():
            cur = out.setdefault(purpose, {
                "calls": 0, "prompt_tokens": 0, "completion_tokens": 0,
                "total_tokens": 0, "cost": 0.0, "provider_cached_calls": 0,
            })
            for k in ("calls", "prompt_tokens", "completion_tokens", "total_tokens", "provider_cached_calls"):
                cur[k] += d[k]
            cur["cost"] += d["cost"]
    return out


# ---------- comparison report ---------------------------------------------


def _delta_cells(base: float, opt: float) -> tuple[str, str]:
    """Return (abs_change, pct_change) strings. abs may be int-like."""
    abs_change = opt - base
    if base == 0 and opt == 0:
        return ("0", "—")
    if base == 0:
        return (f"{abs_change:+g}", "+∞")
    pct = (abs_change / base) * 100.0
    # int formatting when both are whole numbers
    if float(abs_change).is_integer():
        return (f"{int(abs_change):+d}", f"{pct:+.1f}%")
    return (f"{abs_change:+.6f}", f"{pct:+.1f}%")


def _comparison_markdown(label: str, base_path: Path, opt_path: Path,
                          base_aggs: list[CaseAgg], opt_aggs: list[CaseAgg],
                          base_summary: dict, opt_summary: dict) -> str:
    base_by_id = {a.case_id: a for a in base_aggs}
    opt_by_id = {a.case_id: a for a in opt_aggs}

    lines: list[str] = []
    lines.append(f"# token_report — {label} (baseline vs optimized)")
    lines.append("")
    lines.append(f"- Baseline:  `{base_path.relative_to(REPO)}`")
    lines.append(f"- Optimized: `{opt_path.relative_to(REPO)}`")
    lines.append("")
    lines.append("Two kinds of cache are distinguished:")
    lines.append("")
    lines.append("- **★ own-cache** — a call that disappeared entirely between runs. "
                 "The ai_calls table has NO row for that case/purpose in the optimised run "
                 "because the backend served the answer from its own checklist/audio cache; "
                 "no HTTP request left the box.")
    lines.append("- **prov-cached** — a call that still happened but was served from the Nexus proxy's "
                 "prompt cache (ai_calls row present with `cached = 1`). The request happened and cost "
                 "money, just less.")
    lines.append("")

    # Per-case comparison
    lines.append("## Per-case")
    lines.append("")
    lines.append("| Case | Baseline calls / cost | Optimized calls / cost | Δcalls | Δtotal tokens | Δcost | Note |")
    lines.append("|---|--:|--:|--:|--:|--:|---|")
    for case_id in sorted(set(base_by_id) | set(opt_by_id)):
        b = base_by_id.get(case_id) or CaseAgg(case_id=case_id, job_id=None)
        o = opt_by_id.get(case_id) or CaseAgg(case_id=case_id, job_id=None)
        dc_abs, dc_pct = _delta_cells(b.calls, o.calls)
        dt_abs, dt_pct = _delta_cells(b.total_tokens, o.total_tokens)
        dcost_abs, dcost_pct = _delta_cells(b.cost, o.cost)
        note_bits: list[str] = []
        if b.calls > 0 and o.calls == 0:
            note_bits.append("★ own-cache")
        if o.provider_cached_calls > b.provider_cached_calls:
            note_bits.append(f"prov-cached +{o.provider_cached_calls - b.provider_cached_calls}")
        note = "; ".join(note_bits) if note_bits else ""
        lines.append(
            f"| `{case_id}` | {b.calls} / {_fmt_cost(b.cost)} | {o.calls} / {_fmt_cost(o.cost)} | "
            f"{dc_abs} ({dc_pct}) | {dt_abs} ({dt_pct}) | {dcost_abs} ({dcost_pct}) | {note} |"
        )

    # Overall totals
    bt, ot = _totals(base_aggs), _totals(opt_aggs)
    lines.append("")
    lines.append("## Totals")
    lines.append("")
    lines.append("| Metric | Baseline | Optimized | Δ absolute | Δ % |")
    lines.append("|---|--:|--:|--:|--:|")
    for key, label_ in (("calls", "calls"), ("prompt", "prompt tokens"),
                        ("completion", "completion tokens"), ("total", "total tokens"),
                        ("prov_cached", "provider-cached calls")):
        a, p = _delta_cells(bt[key], ot[key])
        lines.append(f"| {label_} | {bt[key]} | {ot[key]} | {a} | {p} |")
    a, p = _delta_cells(bt["cost"], ot["cost"])
    lines.append(f"| cost (USD) | {_fmt_cost(bt['cost'])} | {_fmt_cost(ot['cost'])} | {a} | {p} |")

    # Quality side-by-side so a token saving that cost accuracy is visible.
    lines.append("")
    lines.append("## Quality metrics side-by-side")
    lines.append("")
    lines.append("| Metric | Baseline | Optimized |")
    lines.append("|---|---|---|")
    for k in ("revision_match_accuracy", "citation_coverage_avg",
              "safety_gate_compliance", "rev_a_leaks_across_all_cases",
              "passed", "failed", "skipped"):
        if k in base_summary or k in opt_summary:
            lines.append(f"| {k} | {base_summary.get(k, '—')} | {opt_summary.get(k, '—')} |")

    return "\n".join(lines) + "\n"


# ---------- plumbing -------------------------------------------------------


def _load_run(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _open_db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _check_case_sets(base: dict, opt: dict) -> Optional[str]:
    base_ids = {c["id"] for c in base.get("cases", [])}
    opt_ids = {c["id"] for c in opt.get("cases", [])}
    missing_in_opt = sorted(base_ids - opt_ids)
    missing_in_base = sorted(opt_ids - base_ids)
    if not missing_in_opt and not missing_in_base:
        return None
    msg_lines = ["Baseline and optimised runs measure different case sets — refusing to compare."]
    if missing_in_opt:
        msg_lines.append(f"  In baseline but missing in optimised: {', '.join(missing_in_opt)}")
    if missing_in_base:
        msg_lines.append(f"  In optimised but missing in baseline: {', '.join(missing_in_base)}")
    return "\n".join(msg_lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("run", nargs="?", help="single-run JSON file (eval/results/*.json)")
    parser.add_argument("--baseline", help="baseline run JSON (for comparison mode)")
    parser.add_argument("--optimized", help="optimised run JSON (for comparison mode)")
    parser.add_argument("--label", default="report",
                        help="label for the output file name (default: 'report')")
    args = parser.parse_args()

    if args.baseline and args.optimized:
        base_path = Path(args.baseline).resolve()
        opt_path = Path(args.optimized).resolve()
        base = _load_run(base_path)
        opt = _load_run(opt_path)
        mismatch = _check_case_sets(base, opt)
        if mismatch:
            print(mismatch, file=sys.stderr)
            return 2
        conn = _open_db()
        try:
            base_aggs = _case_aggs_from_run(base, conn)
            opt_aggs = _case_aggs_from_run(opt, conn)
        finally:
            conn.close()
        md = _comparison_markdown(args.label, base_path, opt_path,
                                   base_aggs, opt_aggs,
                                   base.get("summary", {}), opt.get("summary", {}))
    elif args.run:
        run_path = Path(args.run).resolve()
        run = _load_run(run_path)
        conn = _open_db()
        try:
            aggs = _case_aggs_from_run(run, conn)
        finally:
            conn.close()
        md = _single_run_markdown(args.label, run_path, aggs, run.get("summary", {}))
    else:
        parser.print_usage(sys.stderr)
        print("\nProvide RUN.json for a single-run report, "
              "or --baseline X.json --optimized Y.json for comparison.", file=sys.stderr)
        return 2

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    out_path = EVIDENCE_DIR / f"token_report_{args.label}.md"
    out_path.write_text(md, encoding="utf-8")
    print(md)
    print(f"Wrote {out_path.relative_to(REPO)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
