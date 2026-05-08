# /// script
# requires-python = ">=3.9"
# dependencies = [
#   "pyyaml>=6.0",
# ]
# ///
"""
apify_to_leads.py — Convert an Apify Google Places scrape into a lead list.

Takes the JSON output from the compass/crawler-google-places Actor (either
the MCP tool-results file or a raw dataset export) and writes both the
lead list files the direct-mail skill expects:

    output/direct-mail/leads/<id>.yaml   — scrape metadata / provenance
    output/direct-mail/leads/<id>.csv    — one row per mailable business

Rows missing any part of a mailable address (street, city, state, postal
code) are dropped. Duplicate Google place IDs are de-duped.

Usage:
    uv run .claude/skills/direct-mail/scripts/apify_to_leads.py \\
        --json <path-to-apify-output.json> \\
        --id 2026-04-14_portland-auto-shops \\
        --run-id <apify-run-id> \\
        --dataset-id <apify-dataset-id> \\
        --search "auto repair shop,mechanic" \\
        --location "Portland, OR"

The JSON file can be either:
  - `{"items": [...]}` (the shape returned by the Apify MCP get-actor-output
    tool, which is what gets saved to disk when output is too large to inline)
  - A raw list `[...]` of Apify dataset items

Existing lead files with the same id are overwritten.
"""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

# Apify returns state names in full ("Oregon"); PostGrid wants USPS codes.
US_STATE_ABBR = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR",
    "California": "CA", "Colorado": "CO", "Connecticut": "CT", "Delaware": "DE",
    "Florida": "FL", "Georgia": "GA", "Hawaii": "HI", "Idaho": "ID",
    "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS",
    "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD",
    "Massachusetts": "MA", "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS",
    "Missouri": "MO", "Montana": "MT", "Nebraska": "NE", "Nevada": "NV",
    "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM", "New York": "NY",
    "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK",
    "Oregon": "OR", "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC",
    "South Dakota": "SD", "Tennessee": "TN", "Texas": "TX", "Utah": "UT",
    "Vermont": "VT", "Virginia": "VA", "Washington": "WA", "West Virginia": "WV",
    "Wisconsin": "WI", "Wyoming": "WY", "District of Columbia": "DC",
}

CSV_COLUMNS = [
    "business_name", "category", "address_line_1", "city", "state",
    "postal_code", "country", "phone", "website", "rating", "review_count",
    "google_place_id",
]


def load_items(json_path: Path) -> list[dict]:
    raw = json.loads(json_path.read_text())
    if isinstance(raw, dict) and "items" in raw:
        return raw["items"]
    if isinstance(raw, list):
        return raw
    print(f"Error: unrecognized JSON shape in {json_path}", file=sys.stderr)
    sys.exit(1)


def normalize_state(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    if value in US_STATE_ABBR:
        return US_STATE_ABBR[value]
    if len(value) == 2:
        return value.upper()
    return value[:2].upper()


def item_to_row(item: dict) -> dict | None:
    street = (item.get("street") or "").strip()
    city = (item.get("city") or "").strip()
    state = normalize_state(item.get("state") or "")
    postal = (item.get("postalCode") or "").strip()
    if not (street and city and state and postal):
        return None
    return {
        "business_name": (item.get("title") or "").strip(),
        "category": (item.get("categoryName") or "").strip(),
        "address_line_1": street,
        "city": city,
        "state": state,
        "postal_code": postal,
        "country": (item.get("countryCode") or "").strip().upper(),
        "phone": (item.get("phone") or "").strip(),
        "website": (item.get("website") or "").strip(),
        "rating": item.get("totalScore") or "",
        "review_count": item.get("reviewsCount") or "",
        "google_place_id": item.get("placeId") or "",
    }


def build_rows(items: list[dict]) -> list[dict]:
    rows = []
    seen_ids = set()
    for item in items:
        row = item_to_row(item)
        if row is None:
            continue
        pid = row["google_place_id"]
        if pid and pid in seen_ids:
            continue
        if pid:
            seen_ids.add(pid)
        rows.append(row)
    return rows


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def write_metadata(
    path: Path,
    lead_id: str,
    count: int,
    run_id: str,
    dataset_id: str,
    search_terms: list[str],
    location: str,
    max_per_search: int | None,
) -> None:
    query = {
        "searchStringsArray": search_terms,
        "locationQuery": location,
        "countryCode": "us",
    }
    if max_per_search is not None:
        query["maxCrawledPlacesPerSearch"] = max_per_search
    metadata = {
        "id": lead_id,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": count,
        "source": {
            "type": "apify",
            "actor": "compass/crawler-google-places",
            "run_id": run_id,
            "dataset_id": dataset_id,
            "query": query,
        },
    }
    with path.open("w") as f:
        yaml.safe_dump(metadata, f, sort_keys=False, default_flow_style=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, required=True,
                        help="Path to Apify dataset JSON (MCP tool-results file or raw export)")
    parser.add_argument("--id", required=True,
                        help="Lead list id, e.g. 2026-04-14_portland-auto-shops")
    parser.add_argument("--run-id", required=True, help="Apify run id")
    parser.add_argument("--dataset-id", required=True, help="Apify dataset id")
    parser.add_argument("--search", required=True,
                        help="Comma-separated search strings used for the scrape")
    parser.add_argument("--location", required=True,
                        help="locationQuery used for the scrape, e.g. 'Portland, OR'")
    parser.add_argument("--max-per-search", type=int, default=None,
                        help="maxCrawledPlacesPerSearch used for the scrape (optional)")
    parser.add_argument("--leads-dir", type=Path,
                        default=Path("output/direct-mail/leads"),
                        help="Where to write the lead files (default: output/direct-mail/leads)")
    args = parser.parse_args()

    if not args.json.exists():
        print(f"Error: {args.json} does not exist", file=sys.stderr)
        return 1

    items = load_items(args.json)
    rows = build_rows(items)

    leads_dir = args.leads_dir
    leads_dir.mkdir(parents=True, exist_ok=True)
    csv_path = leads_dir / f"{args.id}.csv"
    yaml_path = leads_dir / f"{args.id}.yaml"

    write_csv(csv_path, rows)
    search_terms = [s.strip() for s in args.search.split(",") if s.strip()]
    write_metadata(
        yaml_path, args.id, len(rows), args.run_id, args.dataset_id,
        search_terms, args.location, args.max_per_search,
    )

    dropped = len(items) - len(rows)
    print(f"wrote {len(rows)} leads to {csv_path.name} "
          f"({dropped} dropped for missing address or duplicate place id)")
    print(f"wrote metadata to {yaml_path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
