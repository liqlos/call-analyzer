#!/usr/bin/env python3
"""Try the Call Analyzer semantic search endpoint against a running instance.

Usage:
    python scripts/test_search.py --query "billing question" [--limit 5]
    python scripts/test_search.py --queries-file queries.txt
"""

import argparse
import sys
import time

import requests


def search(base_url: str, query: str, limit: int, timeout: int) -> list | None:
    try:
        response = requests.get(
            f"{base_url}/api/search",
            params={"q": query, "limit": limit},
            timeout=timeout,
        )
        response.raise_for_status()
        return response.json()
    except requests.RequestException as e:
        detail = ""
        if e.response is not None:
            detail = f": {e.response.text[:200]}"
        print(f"Search failed for '{query}': {e}{detail}", file=sys.stderr)
        return None


def print_results(query: str, elapsed: float, results: list) -> None:
    print(f"\nResults for '{query}' ({elapsed:.2f}s):")
    print("-" * 70)
    if not results:
        print("  No results.")
        return
    for i, r in enumerate(results, 1):
        text = r.get("text", "").replace("\n", " ")
        if len(text) > 120:
            text = text[:120] + "..."
        speaker = r.get("speaker") or "Unknown"
        start = r.get("start_time", 0)
        file_name = r.get("audio_file") or r.get("file_name") or "unknown"
        print(f"{i}. [{speaker}] {file_name} @ {start:.1f}s (score {r.get('score', 0):.3f})")
        print(f"   {text}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Test the Call Analyzer search API.")
    parser.add_argument("--base-url", default="http://localhost:8000",
                        help="Base URL of the API (default: http://localhost:8000)")
    parser.add_argument("--query", action="append", default=[],
                        help="Search query (repeatable)")
    parser.add_argument("--queries-file",
                        help="File with queries, one per line")
    parser.add_argument("--limit", type=int, default=5,
                        help="Max results per query (default: 5)")
    parser.add_argument("--timeout", type=int, default=30,
                        help="Request timeout in seconds (default: 30)")
    args = parser.parse_args()

    queries = list(args.query)
    if args.queries_file:
        with open(args.queries_file, encoding="utf-8") as f:
            queries += [line.strip() for line in f if line.strip() and not line.startswith("#")]
    if not queries:
        parser.error("Provide at least one query via --query or --queries-file")

    failed = False
    for query in queries:
        start = time.time()
        results = search(args.base_url.rstrip("/"), query, args.limit, args.timeout)
        elapsed = time.time() - start
        if results is None:
            failed = True
            continue
        print_results(query, elapsed, results)

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
