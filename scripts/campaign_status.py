# /// script
# requires-python = ">=3.9"
# dependencies = [
#   "pyyaml>=6.0",
# ]
# ///
"""
campaign_status.py — Show the status of every direct-mail campaign.

Scans output/direct-mail/campaigns/*/campaign.yaml and prints a compact status table sorted by
campaign ID (which is date-prefixed, so chronological). Use --filter <status> to narrow to one
status, --json for machine-readable output, or --campaign <id> to dump one campaign in detail.

Usage:
    uv run campaign_status.py
    uv run campaign_status.py --filter draft
    uv run campaign_status.py --filter sending,sent
    uv run campaign_status.py --campaign 2026-04-11_miami-restaurants
    uv run campaign_status.py --json

Run from the project root (where output/direct-mail/ lives), or pass --root <path>.
"""

import argparse
import json
import sys
from pathlib import Path

import yaml


def find_campaign_files(root: Path) -> list[Path]:
    campaigns_dir = root / "output" / "direct-mail" / "campaigns"
    if not campaigns_dir.exists():
        return []
    return sorted(campaigns_dir.glob("*/campaign.yaml"))


def load_campaign(path: Path) -> dict:
    try:
        with path.open() as f:
            data = yaml.safe_load(f) or {}
        data["_path"] = str(path)
        return data
    except Exception as e:
        return {
            "id": path.parent.name,
            "status": "error",
            "_path": str(path),
            "_load_error": str(e),
        }


def short(value, width: int) -> str:
    """Truncate a value to width, padding with spaces."""
    s = "" if value is None else str(value)
    if len(s) > width:
        return s[: width - 1] + "…"
    return s.ljust(width)


def print_table(campaigns: list[dict], filter_desc: str = "") -> None:
    if not campaigns:
        if filter_desc:
            print(f"No campaigns matching filter: {filter_desc}")
        else:
            print("No campaigns found under output/direct-mail/campaigns/")
        return

    headers = [
        ("id", 38),
        ("status", 11),
        ("template", 15),
        ("size", 5),
        ("leads", 6),
        ("sent", 6),
        ("mode", 5),
        ("updated_at", 20),
    ]

    # header row
    header_line = "  ".join(short(name.upper(), width) for name, width in headers)
    sep_line = "  ".join("-" * width for _, width in headers)
    print(header_line)
    print(sep_line)

    for c in campaigns:
        row = {
            "id": c.get("id", "?"),
            "status": c.get("status", "?"),
            "template": (c.get("template") or {}).get("name", "?"),
            "size": c.get("size", "?"),
            "leads": (c.get("leads") or {}).get("count", "?"),
            "sent": (c.get("postgrid") or {}).get("sent_count", 0),
            "mode": (c.get("postgrid") or {}).get("mode", "?"),
            "updated_at": c.get("updated_at", "?"),
        }
        print("  ".join(short(row[name], width) for name, width in headers))


def print_detail(campaign: dict) -> None:
    # Strip the internal fields before pretty-printing
    to_show = {k: v for k, v in campaign.items() if not k.startswith("_")}
    print(yaml.safe_dump(to_show, sort_keys=False, default_flow_style=False))


def main():
    parser = argparse.ArgumentParser(description="Show direct-mail campaign status")
    parser.add_argument("--root", default=".", help="Project root (default: cwd)")
    parser.add_argument(
        "--filter",
        default="",
        help="Comma-separated list of statuses to include (e.g. draft,sending). Empty = all.",
    )
    parser.add_argument(
        "--campaign",
        default="",
        help="Dump one campaign's full manifest by ID.",
    )
    parser.add_argument("--json", action="store_true", help="Output as JSON instead of table")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    files = find_campaign_files(root)
    campaigns = [load_campaign(p) for p in files]

    if args.campaign:
        match = next((c for c in campaigns if c.get("id") == args.campaign), None)
        if not match:
            print(f"Campaign not found: {args.campaign}", file=sys.stderr)
            sys.exit(1)
        if args.json:
            print(json.dumps({k: v for k, v in match.items() if not k.startswith("_")}, indent=2))
        else:
            print_detail(match)
        return

    filter_desc = ""
    if args.filter:
        wanted = {s.strip() for s in args.filter.split(",") if s.strip()}
        campaigns = [c for c in campaigns if c.get("status") in wanted]
        filter_desc = ", ".join(sorted(wanted))

    if args.json:
        out = [{k: v for k, v in c.items() if not k.startswith("_")} for c in campaigns]
        print(json.dumps(out, indent=2, default=str))
        return

    print_table(campaigns, filter_desc=filter_desc)


if __name__ == "__main__":
    main()
