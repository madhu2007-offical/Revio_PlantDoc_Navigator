"""Nexus API probe. Standalone — no backend imports.

Reads NEXUS_API_KEY and NEXUS_BASE_URL from .env, sends one minimal chat
completion, and prints the request URL, response status, response headers,
and raw response body unmodified. Optional NEXUS_MODEL env var overrides the
model name (default: gpt-4o-mini). On a non-200 the error body is printed
too; no exception is raised.

Run from the repo root:
    py scripts/probe_nexus.py
"""

import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    load_dotenv(repo_root / ".env")

    api_key = os.environ.get("NEXUS_API_KEY", "").strip()
    base_url = os.environ.get("NEXUS_BASE_URL", "").strip().rstrip("/")
    model = os.environ.get("NEXUS_MODEL", "gpt-4o-mini").strip()

    if not api_key:
        print("FATAL: NEXUS_API_KEY is empty or missing from .env", file=sys.stderr)
        return 2
    if not base_url:
        print("FATAL: NEXUS_BASE_URL is empty or missing from .env", file=sys.stderr)
        return 2

    url = f"{base_url}/chat/completions"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 5,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    print(f"REQUEST URL:    POST {url}")
    print(f"REQUEST MODEL:  {model}")
    print(f"REQUEST AUTH:   Bearer <redacted, length={len(api_key)}>")
    print()

    try:
        resp = httpx.post(url, json=payload, headers=headers, timeout=30.0)
    except httpx.HTTPError as e:
        print(f"TRANSPORT ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return 3

    print(f"RESPONSE STATUS: {resp.status_code} {resp.reason_phrase}")
    print()
    print("RESPONSE HEADERS:")
    for k, v in resp.headers.items():
        print(f"  {k}: {v}")
    print()
    print("RESPONSE BODY (raw, unmodified):")
    print(resp.text)
    return 0 if resp.status_code == 200 else 1


if __name__ == "__main__":
    sys.exit(main())
