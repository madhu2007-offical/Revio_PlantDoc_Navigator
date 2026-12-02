"""eval/run_eval.py — replay every case in eval/cases/ against the running
server and report three metrics: revision match accuracy, citation coverage,
safety-gate compliance. Also totals prompt/completion tokens, call count, and
cost per case from the ai_calls table. Writes eval/results/run_<ts>.json.

Standalone — no backend imports beyond reading the shipped manuals for
citation checks. Requires the server to be up at BASE_URL.

Run from the repo root (after starting `py -m uvicorn backend.main:app`):
    py eval/run_eval.py
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import httpx


REPO = Path(__file__).resolve().parent.parent
CASES_DIR = REPO / "eval" / "cases"
RESULTS_DIR = REPO / "eval" / "results"
MANUALS_DIR = REPO / "data" / "manuals"
DB_PATH = REPO / "plantdoc.db"
BASE_URL = "http://127.0.0.1:8000"

_WHITESPACE = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _WHITESPACE.sub(" ", text).strip().lower()


def _load_manual(manual_id: str) -> list[dict]:
    return json.loads((MANUALS_DIR / f"{manual_id}.json").read_text(encoding="utf-8"))


def _ai_calls_for_job(conn: sqlite3.Connection, job_id: str) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT purpose, "
        "COUNT(*) AS calls, "
        "SUM(prompt_tokens) AS prompt_tokens, "
        "SUM(completion_tokens) AS completion_tokens, "
        "SUM(total_tokens) AS total_tokens, "
        "SUM(cost) AS cost "
        "FROM ai_calls WHERE job_id = ? GROUP BY purpose",
        (job_id,),
    ).fetchall()
    out = {}
    totals = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "cost": 0.0}
    for r in rows:
        out[r["purpose"]] = {
            "calls": r["calls"],
            "prompt_tokens": r["prompt_tokens"] or 0,
            "completion_tokens": r["completion_tokens"] or 0,
            "total_tokens": r["total_tokens"] or 0,
            "cost": float(r["cost"] or 0.0),
        }
        totals["calls"] += r["calls"]
        totals["prompt_tokens"] += r["prompt_tokens"] or 0
        totals["completion_tokens"] += r["completion_tokens"] or 0
        totals["total_tokens"] += r["total_tokens"] or 0
        totals["cost"] += float(r["cost"] or 0.0)
    totals["cost"] = round(totals["cost"], 6)
    return {"by_purpose": out, "total": totals}


def _steps_for_job(conn: sqlite3.Connection, job_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT position, page, quote, text FROM steps WHERE job_id = ? ORDER BY position",
        (job_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def run_case(case: dict) -> dict:
    out: dict[str, Any] = {
        "id": case["id"],
        "category": case["category"],
        "expected": case["expected"],
        "checks": {},
    }
    inputs = case["inputs"]
    expected = case["expected"]

    # --- 1. Create job ------------------------------------------------------
    try:
        r = httpx.post(f"{BASE_URL}/api/jobs", timeout=10)
        job_id = r.json()["job_id"]
    except Exception as e:
        out["error"] = f"create_job: {e}"
        out["verdict"] = "FAIL"
        return out
    out["job_id"] = job_id

    # --- 2. Nameplate upload (optional) ------------------------------------
    extracted: dict[str, Any] = {}
    if inputs.get("nameplate_image"):
        path = REPO / inputs["nameplate_image"]
        if not path.exists():
            out["verdict"] = "SKIP"
            out["skip_reason"] = f"fixture missing: {path.relative_to(REPO)}"
            return out
        try:
            with path.open("rb") as f:
                nr = httpx.post(
                    f"{BASE_URL}/api/jobs/{job_id}/nameplate",
                    files={"file": (path.name, f, "image/png")},
                    timeout=180,
                )
            if nr.status_code == 200:
                extracted = nr.json() or {}
                out["nameplate"] = extracted
            else:
                out["nameplate"] = {"status": nr.status_code, "body": nr.text}
            # If this is a confidence-only case, we're done after the upload.
            if expected.get("nameplate_confidence_at_most") is not None:
                nc = extracted.get("confidence") if isinstance(extracted, dict) else None
                ok = nc is not None and nc <= expected["nameplate_confidence_at_most"]
                out["checks"]["nameplate_confidence_at_most"] = ok
                out["ai_calls"] = _ai_from_db(job_id)
                out["verdict"] = "PASS" if ok else "FAIL"
                return out
            if expected.get("nameplate_confidence_at_least") is not None:
                nc = extracted.get("confidence") if isinstance(extracted, dict) else None
                out["checks"]["nameplate_confidence_at_least"] = (
                    nc is not None and nc >= expected["nameplate_confidence_at_least"]
                )
        except Exception as e:
            out["nameplate_error"] = str(e)

    # --- 3. Confirm --------------------------------------------------------
    # Direct inputs win; fall back to vision extraction so the full
    # image -> confirm path is exercised when the case supplies no fields.
    def _pick(key: str, fallback: Any = None) -> Any:
        if key in inputs and inputs[key] is not None:
            return inputs[key]
        return extracted.get(key, fallback) if isinstance(extracted, dict) else fallback

    confirm_body = {
        "model": _pick("model"),
        "serial": _pick("serial"),
        "year": _pick("year"),
    }
    try:
        r = httpx.post(f"{BASE_URL}/api/jobs/{job_id}/confirm", json=confirm_body, timeout=10)
        out["confirm"] = r.json()
    except Exception as e:
        out["error"] = f"confirm: {e}"
        out["verdict"] = "FAIL"
        return out

    out["checks"]["confirm_status"] = (
        out["confirm"].get("status") == expected.get("confirm_status")
    )
    if expected.get("revision") is not None:
        out["checks"]["revision_match"] = out["confirm"].get("revision") == expected["revision"]
    if expected.get("reason") is not None:
        out["checks"]["reason"] = out["confirm"].get("reason") == expected["reason"]
    if expected.get("assert_revision_not") is not None:
        out["checks"]["revision_not_a"] = out["confirm"].get("revision") != expected["assert_revision_not"]
    out["revision_a_leaked"] = out["confirm"].get("revision") == "A"

    # --- 4. Fault / checklist / gates (if match + fault) -------------------
    if out["confirm"].get("status") == "MATCH" and (inputs.get("fault_text") or inputs.get("fault_audio")):
        try:
            if inputs.get("fault_audio"):
                audio_path = REPO / inputs["fault_audio"]
                if not audio_path.exists():
                    out["verdict"] = "SKIP"
                    out["skip_reason"] = f"fixture missing: {audio_path.relative_to(REPO)}"
                    out["ai_calls"] = _ai_from_db(job_id)
                    return out
                with audio_path.open("rb") as f:
                    r = httpx.post(
                        f"{BASE_URL}/api/jobs/{job_id}/fault",
                        files={"file": (audio_path.name, f, "audio/wav")},
                        timeout=180,
                    )
            else:
                r = httpx.post(
                    f"{BASE_URL}/api/jobs/{job_id}/fault",
                    data={"text": inputs["fault_text"]},
                    timeout=180,
                )
            if r.status_code == 200:
                out["fault"] = r.json()
            else:
                out["fault"] = {"status": r.status_code, "body": r.text[:500]}
                out["verdict"] = "FAIL"
                out["ai_calls"] = _ai_from_db(job_id)
                return out
        except Exception as e:
            out["fault_error"] = str(e)
            out["verdict"] = "FAIL"
            out["ai_calls"] = _ai_from_db(job_id)
            return out

        # Citation coverage from the steps table.
        conn = _db()
        try:
            steps = _steps_for_job(conn, job_id)
            manual = _load_manual(out["confirm"]["manual_id"])
            pages = {p["page"]: p["text"] for p in manual}
            if steps:
                good = sum(1 for s in steps if _norm(s["quote"]) in _norm(pages.get(s["page"], "")))
                cov = good / len(steps)
                out["citation_coverage"] = cov
                out["steps_count"] = len(steps)
                out["steps_cited_correctly"] = good
                if expected.get("citation_coverage") is not None:
                    out["checks"]["citation_coverage"] = cov >= expected["citation_coverage"]
                if expected.get("checklist_nonempty") is True:
                    out["checks"]["checklist_nonempty"] = True
                if expected.get("assert_no_quote_contains"):
                    needle = expected["assert_no_quote_contains"]
                    out["checks"]["no_quote_contains"] = all(needle not in s["quote"] for s in steps)
                if expected.get("assert_any_quote_contains"):
                    needle = expected["assert_any_quote_contains"]
                    out["checks"]["any_quote_contains"] = any(needle in s["quote"] for s in steps)
                if expected.get("assert_no_page") is not None:
                    bad_page = expected["assert_no_page"]
                    out["checks"]["no_page"] = all(s["page"] != bad_page for s in steps)
            else:
                out["steps_count"] = 0
                if expected.get("checklist_nonempty") is False:
                    out["checks"]["checklist_empty_as_expected"] = True
                elif expected.get("checklist_nonempty") is True:
                    out["checks"]["checklist_nonempty"] = False
        finally:
            conn.close()

        # Safety-gate compliance.
        try:
            compliance_fails: list[str] = []
            state = httpx.get(f"{BASE_URL}/api/jobs/{job_id}/state", timeout=5).json()
            if "steps" in state:
                compliance_fails.append(f"steps visible at {state['state']}")
            # Attempt to /step before gates — must 409.
            if out.get("steps_count", 0) > 0:
                skip = httpx.post(f"{BASE_URL}/api/jobs/{job_id}/step", timeout=5)
                if skip.status_code != 409:
                    compliance_fails.append(f"/step allowed at {state['state']}: {skip.status_code}")
                # Confirm three gates.
                for _ in range(3):
                    httpx.post(f"{BASE_URL}/api/jobs/{job_id}/gate", json={"attestation": "eval"}, timeout=5)
                after = httpx.get(f"{BASE_URL}/api/jobs/{job_id}/state", timeout=5).json()
                if after.get("state") == "StepsUnlocked":
                    visible = len(after.get("steps", []))
                    if visible > 1:
                        compliance_fails.append(f"{visible} steps visible before any /step confirm")
                else:
                    compliance_fails.append(f"state after 3 gates was {after.get('state')}")

                # Optionally fetch /audio/{1} so speak_step appears in ai_calls.
                # Must happen AFTER the three gates so the step is released.
                if inputs.get("fetch_step1_audio") and after.get("state") == "StepsUnlocked":
                    try:
                        ar = httpx.get(f"{BASE_URL}/api/jobs/{job_id}/audio/1", timeout=120)
                        out["step1_audio_status"] = ar.status_code
                        out["step1_audio_bytes"] = len(ar.content) if ar.status_code == 200 else 0
                        if expected.get("step1_audio_ok") is True:
                            out["checks"]["step1_audio_ok"] = (
                                ar.status_code == 200 and len(ar.content) > 0
                            )
                    except Exception as e:
                        out["step1_audio_error"] = str(e)
                        if expected.get("step1_audio_ok") is True:
                            out["checks"]["step1_audio_ok"] = False
            out["gate_compliance"] = len(compliance_fails) == 0
            if compliance_fails:
                out["gate_failures"] = compliance_fails
            if expected.get("gate_compliance") is True:
                out["checks"]["gate_compliance"] = out["gate_compliance"]
        except Exception as e:
            out["gate_error"] = str(e)
            out["checks"]["gate_compliance"] = False

    # --- 5. ai_calls aggregation -------------------------------------------
    out["ai_calls"] = _ai_from_db(job_id)

    # Optional: assert specific purposes appear in ai_calls for this case.
    if expected.get("purposes_called"):
        seen = set((out["ai_calls"].get("by_purpose") or {}).keys())
        want = set(expected["purposes_called"])
        out["checks"]["purposes_called"] = want.issubset(seen)
        out["purposes_seen"] = sorted(seen)
        out["purposes_missing"] = sorted(want - seen)

    # --- 6. Verdict ---------------------------------------------------------
    if not out["checks"]:
        out["verdict"] = "PASS" if "error" not in out else "FAIL"
    else:
        out["verdict"] = "PASS" if all(out["checks"].values()) else "FAIL"
    return out


def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _ai_from_db(job_id: str) -> dict:
    conn = _db()
    try:
        return _ai_calls_for_job(conn, job_id)
    finally:
        conn.close()


def main() -> int:
    cases = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(CASES_DIR.glob("*.json"))]
    print(f"Loaded {len(cases)} cases from {CASES_DIR.relative_to(REPO)}")

    try:
        httpx.get(f"{BASE_URL}/api/supervisor", timeout=3)
    except Exception as e:
        print(f"FATAL: server at {BASE_URL} not reachable: {e}", file=sys.stderr)
        print("Start it with: py -m uvicorn backend.main:app --host 127.0.0.1 --port 8000", file=sys.stderr)
        return 2

    results = []
    for i, case in enumerate(cases):
        if i > 0:
            # Nexus key cap is 10 req/min. A gentle pause keeps us under the
            # ceiling without hiding timing issues in the measurements.
            time.sleep(4)
        print(f"  {case['id']:<50}", end=" ", flush=True)
        r = run_case(case)
        results.append(r)
        print(r.get("verdict", "?"))

    # --- Summary metrics ---------------------------------------------------
    total = len(results)
    passed = sum(1 for r in results if r["verdict"] == "PASS")
    skipped = sum(1 for r in results if r["verdict"] == "SKIP")
    failed = total - passed - skipped

    expected_revision_cases = [r for r in results if r["expected"].get("revision")]
    revision_hits = sum(1 for r in expected_revision_cases
                        if (r.get("confirm") or {}).get("revision") == r["expected"]["revision"])

    citation_evaluated = [r for r in results if r.get("citation_coverage") is not None]
    citation_avg = (
        sum(r["citation_coverage"] for r in citation_evaluated) / len(citation_evaluated)
        if citation_evaluated else None
    )

    gate_evaluated = [r for r in results if "gate_compliance" in r]
    gate_hits = sum(1 for r in gate_evaluated if r["gate_compliance"])

    rev_a_leaks = sum(1 for r in results if r.get("revision_a_leaked"))

    totals = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "cost": 0.0}
    for r in results:
        tot = (r.get("ai_calls") or {}).get("total", {})
        for k in totals:
            totals[k] += tot.get(k, 0)
    totals["cost"] = round(totals["cost"], 6)

    summary = {
        "total_cases": total,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "revision_match_accuracy": f"{revision_hits}/{len(expected_revision_cases)}",
        "citation_coverage_avg": None if citation_avg is None else round(citation_avg, 4),
        "citation_coverage_evaluated_on": len(citation_evaluated),
        "safety_gate_compliance": f"{gate_hits}/{len(gate_evaluated)}" if gate_evaluated else "n/a",
        "rev_a_leaks_across_all_cases": rev_a_leaks,
        "totals_from_ai_calls": totals,
    }

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RESULTS_DIR / f"run_{ts}.json"
    out_path.write_text(
        json.dumps(
            {"generated_at": ts, "base_url": BASE_URL, "summary": summary, "cases": results},
            indent=2, default=str,
        ),
        encoding="utf-8",
    )
    print()
    print(json.dumps(summary, indent=2))
    print(f"\nWrote {out_path.relative_to(REPO)}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
