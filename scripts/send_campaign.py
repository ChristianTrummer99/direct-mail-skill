# /// script
# requires-python = ">=3.9"
# dependencies = [
#   "pyyaml>=6.0",
#   "requests>=2.28",
#   "python-dotenv>=1.0",
#   "pypdf>=4.0",
# ]
# ///
"""
send_campaign.py — Send a direct-mail campaign through PostGrid.

Reads a campaign directory, iterates over the leads CSV, creates PostGrid
contacts and postcards (uploading front/back PDFs), and appends results to
sends.csv. Updates campaign.yaml status as it goes.

Usage:
    uv run send_campaign.py <campaign-dir>
    uv run send_campaign.py <campaign-dir> --live    # switch to live API key
    uv run send_campaign.py <campaign-dir> --dry-run  # print what would happen, don't call API
    uv run send_campaign.py <campaign-dir> --limit 5  # only send first N

The script loads POSTGRID_TEST_KEY or POSTGRID_API_KEY from .env in the
project root. It never prints the key.
"""

import argparse
import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

import tempfile

import requests
import yaml
from dotenv import dotenv_values
from pypdf import PdfReader, PdfWriter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _project_root import find_project_root

POSTGRID_BASE = "https://api.postgrid.com/print-mail/v1"


def load_api_key(project_root: Path, live: bool) -> str:
    env = dotenv_values(project_root / ".env")
    key_name = "POSTGRID_API_KEY" if live else "POSTGRID_TEST_KEY"
    key = env.get(key_name)
    if not key:
        print(f"Error: {key_name} not found in .env", file=sys.stderr)
        sys.exit(1)
    return key


def load_campaign(campaign_dir: Path) -> dict:
    manifest = campaign_dir / "campaign.yaml"
    if not manifest.exists():
        print(f"Error: campaign.yaml not found in {campaign_dir}", file=sys.stderr)
        sys.exit(1)
    with manifest.open() as f:
        return yaml.safe_load(f)


def update_campaign(campaign_dir: Path, updates: dict):
    manifest = campaign_dir / "campaign.yaml"
    with manifest.open() as f:
        data = yaml.safe_load(f)
    data.update(updates)
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    with manifest.open("w") as f:
        yaml.safe_dump(data, f, sort_keys=False, default_flow_style=False)


def load_leads(campaign: dict, project_root: Path) -> list[dict]:
    leads_path = project_root / campaign["leads"]["rows"]
    if not leads_path.exists():
        print(f"Error: leads CSV not found: {leads_path}", file=sys.stderr)
        sys.exit(1)
    with leads_path.open() as f:
        return list(csv.DictReader(f))


def already_sent(campaign_dir: Path) -> set[int]:
    """Return lead indices that have already been sent (from sends.csv)."""
    sends_path = campaign_dir / "sends.csv"
    if not sends_path.exists():
        return set()
    done = set()
    with sends_path.open() as f:
        for row in csv.DictReader(f):
            if row.get("status") == "created" and row.get("lead_idx"):
                done.add(int(row["lead_idx"]))
    return done


def append_send(campaign_dir: Path, row: dict):
    sends_path = campaign_dir / "sends.csv"
    is_new = not sends_path.exists()
    fieldnames = ["ts", "lead_idx", "contact_id", "postcard_id", "status", "mode", "error"]
    with sends_path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        if is_new:
            w.writeheader()
        w.writerow(row)


def create_contact(api_key: str, lead: dict) -> str:
    """Create a PostGrid contact. Returns the contact ID."""
    resp = requests.post(
        f"{POSTGRID_BASE}/contacts",
        headers={"x-api-key": api_key},
        data={
            "companyName": lead["business_name"],
            "addressLine1": lead["address_line_1"],
            "city": lead["city"],
            "provinceOrState": lead["state"],
            "postalOrZip": lead["postal_code"],
            "countryCode": lead["country"],
        },
    )
    resp.raise_for_status()
    return resp.json()["id"]


def merge_pdfs(front_pdf: Path, back_pdf: Path) -> Path:
    """Merge front and back PDFs into a single 2-page PDF. Returns path to temp file."""
    writer = PdfWriter()
    for pdf_path in (front_pdf, back_pdf):
        reader = PdfReader(str(pdf_path))
        for page in reader.pages:
            writer.add_page(page)
    tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
    writer.write(tmp)
    tmp.close()
    return Path(tmp.name)


def create_sender_contact(api_key: str, sender: dict) -> str:
    """Create (or reuse) a PostGrid contact for the sender. Returns the contact ID."""
    resp = requests.post(
        f"{POSTGRID_BASE}/contacts",
        headers={"x-api-key": api_key},
        data={k: v for k, v in sender.items() if v},
    )
    resp.raise_for_status()
    return resp.json()["id"]


def create_postcard(api_key: str, to_id: str, from_id: str | None, merged_pdf: Path, size: str) -> str:
    """Create a PostGrid postcard with a 2-page PDF (front=p1, back=p2). Returns the postcard ID."""
    form_data = {"to": to_id, "size": size}
    if from_id:
        form_data["from"] = from_id
    with merged_pdf.open("rb") as f:
        resp = requests.post(
            f"{POSTGRID_BASE}/postcards",
            headers={"x-api-key": api_key},
            data=form_data,
            files={
                "pdf": ("postcard.pdf", f, "application/pdf"),
            },
        )
    if not resp.ok:
        # Log the full error body for debugging
        try:
            detail = resp.json()
        except Exception:
            detail = resp.text
        raise RuntimeError(f"{resp.status_code}: {detail}")
    return resp.json()["id"]


def main():
    parser = argparse.ArgumentParser(description="Send a direct-mail campaign via PostGrid")
    parser.add_argument("campaign_dir", help="Path to the campaign directory")
    parser.add_argument("--live", action="store_true", help="Use live API key (sends real mail!)")
    parser.add_argument("--dry-run", action="store_true", help="Print what would happen without calling the API")
    parser.add_argument("--limit", type=int, default=0, help="Only send first N leads (0 = all)")
    parser.add_argument("--project-root", default=None,
                        help="Override project root; defaults to CLAUDE_PROJECT_ROOT env var or walking up from cwd to find .claude/ or .git/")
    args = parser.parse_args()

    campaign_dir = Path(args.campaign_dir).resolve()
    project_root = find_project_root(override=args.project_root)

    campaign = load_campaign(campaign_dir)
    mode = "live" if args.live else "test"
    size = campaign.get("size", "6x4")

    front_pdf = campaign_dir / "front.pdf"
    back_pdf = campaign_dir / "back.pdf"
    for pdf in (front_pdf, back_pdf):
        if not pdf.exists():
            print(f"Error: {pdf.name} not found in campaign dir. Render first.", file=sys.stderr)
            sys.exit(1)

    leads = load_leads(campaign, project_root)
    done = already_sent(campaign_dir)

    if args.limit > 0:
        leads = leads[:args.limit]

    remaining = [(i, lead) for i, lead in enumerate(leads) if i not in done]

    if not remaining:
        print("All leads in this batch have already been sent.")
        return

    print(f"Campaign: {campaign.get('id', '?')}")
    print(f"Mode: {mode}")
    print(f"Size: {size}")
    print(f"Leads: {len(remaining)} to send ({len(done)} already done)")
    if args.dry_run:
        print("\n[DRY RUN] Would send postcards to:")
        for i, lead in remaining[:10]:
            print(f"  {i}: {lead['business_name']} — {lead['address_line_1']}, {lead['city']}, {lead['state']} {lead['postal_code']}")
        if len(remaining) > 10:
            print(f"  ... and {len(remaining) - 10} more")
        return

    api_key = load_api_key(project_root, args.live)

    # Merge front + back PDFs into a single 2-page PDF (PostGrid expects one file)
    print("Merging front + back PDFs...")
    merged_pdf = merge_pdfs(front_pdf, back_pdf)

    # Create sender contact if campaign has a sender section
    sender_id = None
    sender = campaign.get("sender")
    if sender:
        sender_id = create_sender_contact(api_key, sender)
        print(f"Sender: {sender.get('firstName', '')} {sender.get('lastName', '')} → {sender_id}")
    else:
        print("Warning: no 'sender' in campaign.yaml — postcards will have no return address")

    # Update campaign status
    update_campaign(campaign_dir, {"status": "sending", "postgrid": {
        "mode": mode, "sent_count": len(done), "last_sent_at": None, "errors": []
    }})

    errors = []
    sent = 0
    for i, lead in remaining:
        ts = datetime.now(timezone.utc).isoformat()
        try:
            contact_id = create_contact(api_key, lead)
            postcard_id = create_postcard(api_key, contact_id, sender_id, merged_pdf, size)
            append_send(campaign_dir, {
                "ts": ts, "lead_idx": i, "contact_id": contact_id,
                "postcard_id": postcard_id, "status": "created", "mode": mode, "error": ""
            })
            sent += 1
            print(f"  [{sent}/{len(remaining)}] {lead['business_name']} → {postcard_id}")
        except Exception as e:
            error_msg = str(e)
            append_send(campaign_dir, {
                "ts": ts, "lead_idx": i, "contact_id": "",
                "postcard_id": "", "status": "error", "mode": mode, "error": error_msg
            })
            errors.append((i, lead["business_name"], error_msg))
            print(f"  [{sent}/{len(remaining)}] ERROR {lead['business_name']}: {error_msg}")

    # Update campaign status
    total_sent = len(done) + sent
    update_campaign(campaign_dir, {
        "status": "sent" if not errors else "error",
        "postgrid": {
            "mode": mode,
            "sent_count": total_sent,
            "last_sent_at": datetime.now(timezone.utc).isoformat(),
            "errors": [f"idx {i}: {msg}" for i, _, msg in errors],
        }
    })

    # Clean up temp merged PDF
    merged_pdf.unlink(missing_ok=True)

    print(f"\nDone. {sent} sent, {len(errors)} errors.")
    if errors:
        print("Errors:")
        for i, name, msg in errors:
            print(f"  [{i}] {name}: {msg}")


if __name__ == "__main__":
    main()
