#!/usr/bin/env python3
"""Health check for a running Call Analyzer instance.

Checks the /health and /api/status endpoints and reports the results.

Usage:
    python scripts/check_health.py [--base-url http://localhost:8000] [--output text|json]
"""

import argparse
import json
import sys
import time

import requests


def main() -> int:
    parser = argparse.ArgumentParser(description="Check the health of the Call Analyzer API.")
    parser.add_argument("--base-url", default="http://localhost:8000",
                        help="Base URL of the API (default: http://localhost:8000)")
    parser.add_argument("--output", choices=["text", "json"], default="text",
                        help="Output format (default: text)")
    parser.add_argument("--timeout", type=int, default=10,
                        help="Request timeout in seconds (default: 10)")
    args = parser.parse_args()

    base_url = args.base_url.rstrip("/")
    results: dict = {"base_url": base_url, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    overall = 0

    def get(path: str):
        response = requests.get(f"{base_url}{path}", timeout=args.timeout)
        response.raise_for_status()
        return response.json()

    try:
        health = get("/health")
        results["health"] = {"status": "healthy", "response": health}
    except Exception as e:
        results["health"] = {"status": "unhealthy", "error": str(e)}
        overall = 2

    try:
        results["status"] = get("/api/status")
    except Exception as e:
        results["status"] = {"error": str(e)}
        if overall == 0:
            overall = 1

    if args.output == "json":
        print(json.dumps(results, indent=2))
    else:
        health = results["health"]
        mark = "OK" if health["status"] == "healthy" else "FAIL"
        print(f"[{mark}] {base_url}/health -> {health.get('status')}")
        if "error" in health:
            print(f"       error: {health['error']}")
        status = results["status"]
        if "error" in status:
            print(f"[WARN] {base_url}/api/status is unavailable: {status['error']}")
        else:
            print(f"[ OK ] {base_url}/api/status")
            for key in ("status", "is_processing", "processed_segments", "total_segments", "percentage", "current_file"):
                if key in status:
                    print(f"       {key}: {status[key]}")

    return overall


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nInterrupted.")
        sys.exit(1)
