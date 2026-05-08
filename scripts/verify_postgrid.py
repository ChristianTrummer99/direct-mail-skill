# /// script
# requires-python = ">=3.9"
# dependencies = [
#   "requests>=2.28",
#   "python-dotenv>=1.0",
# ]
# ///
"""
verify_postgrid.py — Verify PostGrid API connectivity and key validity.

Creates a test contact, confirms the response, then deletes it. Prints
success/failure. Never prints the API key.

Usage:
    uv run verify_postgrid.py          # uses POSTGRID_TEST_KEY
    uv run verify_postgrid.py --live   # uses POSTGRID_API_KEY
"""

import argparse
import sys
from pathlib import Path

import requests
from dotenv import dotenv_values

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _project_root import find_project_root

POSTGRID_BASE = "https://api.postgrid.com/print-mail/v1"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--project-root", default=None,
                        help="Override project root; defaults to CLAUDE_PROJECT_ROOT env var or walking up from cwd to find .claude/ or .git/")
    args = parser.parse_args()

    project_root = find_project_root(override=args.project_root)
    env = dotenv_values(project_root / ".env")
    key_name = "POSTGRID_API_KEY" if args.live else "POSTGRID_TEST_KEY"
    key = env.get(key_name)

    if not key:
        print(f"FAIL: {key_name} not found in .env")
        sys.exit(1)

    mode = "live" if args.live else "test"
    print(f"Verifying {key_name} ({mode} mode)...")

    # Step 1: Create a test contact
    resp = requests.post(
        f"{POSTGRID_BASE}/contacts",
        headers={"x-api-key": key},
        data={
            "companyName": "PostGrid Verify Test",
            "addressLine1": "123 Test Street",
            "city": "Seattle",
            "provinceOrState": "WA",
            "postalOrZip": "98101",
            "countryCode": "US",
        },
    )

    if not resp.ok:
        try:
            detail = resp.json()
        except Exception:
            detail = resp.text
        print(f"FAIL: {resp.status_code} — {detail}")
        sys.exit(1)

    contact = resp.json()
    contact_id = contact.get("id", "?")
    print(f"  Created contact: {contact_id}")
    print(f"  Live mode: {contact.get('live', '?')}")

    # Step 2: Delete the test contact
    del_resp = requests.delete(
        f"{POSTGRID_BASE}/contacts/{contact_id}",
        headers={"x-api-key": key},
    )
    if del_resp.ok:
        print(f"  Cleaned up: deleted {contact_id}")
    else:
        print(f"  Warning: cleanup failed ({del_resp.status_code})")

    print(f"\nSUCCESS: {key_name} is valid and working ({mode} mode).")


if __name__ == "__main__":
    main()
