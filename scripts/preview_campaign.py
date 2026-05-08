# /// script
# requires-python = ">=3.9"
# dependencies = [
#   "pyyaml>=6.0",
# ]
# ///
"""
preview_campaign.py — Print the pre-send checklist for a campaign.

Loads campaign.yaml + the leads CSV and prints the deterministic parts of
the pre-send checklist: mode, counts, sample leads, postcard file paths,
and automatic placeholder detection on both the rendered postcard HTML and
the sender block in campaign.yaml.

The caller (usually Claude) still needs to display the PNG previews inline
and wait for explicit user approval before sending — this script only
handles the structured text portion.

Usage:
    uv run .claude/skills/direct-mail/scripts/preview_campaign.py \\
        output/direct-mail/campaigns/2026-04-14_portland-auto-shops

    # Sample N leads instead of the default 3
    uv run .claude/skills/direct-mail/scripts/preview_campaign.py <dir> --sample 5
"""

import argparse
import csv
import re
import sys
from pathlib import Path

import yaml

# Regexes that catch the placeholder values the skill ships with or that
# Claude commonly drops in when a real value is missing. Matches are
# case-insensitive and anchored to meaningful substrings so they don't
# misfire on real content.
PLACEHOLDER_PATTERNS = [
    (r"\(555\)\s*\d{3}-?\d{4}", "555-prefix phone number"),
    (r"\b555-\d{3}-\d{4}\b", "555-prefix phone number"),
    (r"\b123\s+Main\s+St(?:reet)?\b", "123 Main Street"),
    (r"\bYour\s+City\b", "'Your City' placeholder"),
    (r"\bYour\s+ST\b", "'Your ST' placeholder"),
    (r"\bST\s+12345\b", "'ST 12345' placeholder"),
    (r"\bexample\.(com|org|net)\b", "example.com domain"),
    (r"\blorem\s+ipsum\b", "lorem ipsum"),
    (r"\{\{\s*\w+\s*\}\}", "unfilled {{ placeholder }}"),
]


def detect_placeholders(text: str) -> list[str]:
    hits = []
    for pattern, label in PLACEHOLDER_PATTERNS:
        if re.search(pattern, text, flags=re.IGNORECASE):
            hits.append(label)
    return hits


def load_campaign(campaign_dir: Path) -> dict:
    manifest_path = campaign_dir / "campaign.yaml"
    if not manifest_path.exists():
        print(f"Error: campaign.yaml not found in {campaign_dir}", file=sys.stderr)
        sys.exit(1)
    with manifest_path.open() as f:
        return yaml.safe_load(f)


def load_leads(project_root: Path, manifest: dict) -> tuple[Path, list[dict]]:
    rows_rel = manifest["leads"]["rows"]
    rows_path = (project_root / rows_rel).resolve()
    if not rows_path.exists():
        rows_path = Path(rows_rel).resolve()
    if not rows_path.exists():
        print(f"Error: leads CSV not found: {manifest['leads']['rows']}",
              file=sys.stderr)
        sys.exit(1)
    with rows_path.open() as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    return rows_path, rows


def format_address(row: dict) -> str:
    parts = [row.get("address_line_1", ""), row.get("city", ""),
             f"{row.get('state', '')} {row.get('postal_code', '')}".strip()]
    return ", ".join(p for p in parts if p)


def format_sample(rows: list[dict], n: int) -> list[str]:
    lines = []
    for i, row in enumerate(rows[:n], start=1):
        name = row.get("business_name", "(unnamed)")
        addr = format_address(row)
        lines.append(f"    {i}. {name} — {addr}")
    return lines


def find_project_root() -> Path:
    cur = Path(__file__).resolve().parent
    while cur != cur.parent:
        if (cur / ".claude").is_dir():
            return cur
        cur = cur.parent
    return Path.cwd()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign_dir", type=Path,
                        help="Path to the campaign directory")
    parser.add_argument("--sample", type=int, default=3,
                        help="How many sample leads to show (default: 3)")
    args = parser.parse_args()

    campaign_dir = args.campaign_dir.resolve()
    if not campaign_dir.is_dir():
        print(f"Error: {campaign_dir} is not a directory", file=sys.stderr)
        return 1

    project_root = find_project_root()
    manifest = load_campaign(campaign_dir)
    rows_path, rows = load_leads(project_root, manifest)

    front_html = campaign_dir / "front.html"
    back_html = campaign_dir / "back.html"
    front_png = campaign_dir / "front.png"
    back_png = campaign_dir / "back.png"
    front_pdf = campaign_dir / "front.pdf"
    back_pdf = campaign_dir / "back.pdf"

    placeholder_hits: list[tuple[str, list[str]]] = []
    for html_path in (front_html, back_html):
        if html_path.exists():
            hits = detect_placeholders(html_path.read_text())
            if hits:
                placeholder_hits.append((html_path.name, sorted(set(hits))))

    manifest_hits = detect_placeholders(yaml.safe_dump(manifest))
    if manifest_hits:
        placeholder_hits.append(("campaign.yaml", sorted(set(manifest_hits))))

    mode = manifest.get("postgrid", {}).get("mode", "test").upper()

    out = []
    out.append("CAMPAIGN PRE-SEND CHECKLIST")
    out.append("=" * 40)
    out.append("")
    out.append(f"Campaign:   {manifest.get('name', manifest.get('id', '(unknown)'))}")
    out.append(f"Id:         {manifest.get('id', '(unknown)')}")
    out.append(f"Template:   {manifest.get('template', {}).get('name', '(unknown)')}")
    out.append(f"Size:       {manifest.get('size', '(unknown)')}")
    out.append(f"Status:     {manifest.get('status', '(unknown)')}")
    out.append(f"Mode:       {mode}")
    out.append("")
    out.append("LEADS")
    out.append(f"  Source:   {manifest.get('leads', {}).get('metadata', '(unknown)')}")
    out.append(f"  Count:    {len(rows)} businesses")
    filt = manifest.get("leads", {}).get("filter")
    out.append(f"  Filter:   {filt if filt else 'none'}")
    out.append("  Sample:")
    out.extend(format_sample(rows, args.sample))
    out.append("")
    out.append("POSTCARD FILES")
    for label, path in [
        ("front.html", front_html), ("back.html", back_html),
        ("front.png", front_png), ("back.png", back_png),
        ("front.pdf", front_pdf), ("back.pdf", back_pdf),
    ]:
        mark = "OK" if path.exists() else "MISSING"
        out.append(f"  [{mark:7s}] {path.relative_to(project_root) if path.is_relative_to(project_root) else path}")
    out.append("")
    if placeholder_hits:
        out.append("PLACEHOLDERS DETECTED")
        for source, hits in placeholder_hits:
            out.append(f"  {source}:")
            for hit in hits:
                out.append(f"    - {hit}")
        out.append("")
        if mode == "LIVE":
            out.append("  -> LIVE MODE + PLACEHOLDERS. Refuse to send. Ask for real values.")
        else:
            out.append("  -> Test mode — placeholders are OK but confirm the user sees them.")
        out.append("")
    else:
        out.append("PLACEHOLDERS: none detected")
        out.append("")

    out.append("-> Show the front.png and back.png to the user and wait for explicit approval.")
    print("\n".join(out))

    missing_artifacts = any(not p.exists() for p in (front_png, back_png, front_pdf, back_pdf))
    if missing_artifacts:
        return 2
    if placeholder_hits and mode == "LIVE":
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
