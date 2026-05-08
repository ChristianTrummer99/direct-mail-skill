# /// script
# requires-python = ">=3.9"
# dependencies = [
#   "pyyaml>=6.0",
# ]
# ///
"""
create_campaign.py — Scaffold a new direct-mail campaign from a template + lead list.

Performs the mechanical boilerplate that previously had to be hand-assembled:
  - validates that the template and lead list files exist
  - creates the campaign directory
  - copies the template's front.html, back.html, and any co-located assets
  - writes a fully populated campaign.yaml manifest with correct pointers,
    lead count, and status=draft

Usage:
    uv run .claude/skills/direct-mail/scripts/create_campaign.py \\
        --id 2026-04-14_portland-auto-shops \\
        --name "Portland Auto Shops" \\
        --leads 2026-04-14_portland-auto-shops \\
        --template personal-navy

Templates live at `<project-root>/direct-mail-templates/<template-name>/`. The
skill itself does not ship any templates — the user maintains their own
template library at that path.

Options:
    --size {6x4,9x6,11x6}   Postcard size (default: 6x4)
    --mode {test,live}      PostGrid mode to record in the manifest (default: test)
    --force                 Overwrite an existing campaign dir (default: fail)

After this runs, edit the copied front.html / back.html to customize the
campaign copy, then render previews with render_postcard.py.
"""

import argparse
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

SKILL_DIR = Path(__file__).resolve().parent.parent


def find_project_root() -> Path:
    """Walk up from the skill dir to find the project root (contains .claude/)."""
    cur = SKILL_DIR
    while cur != cur.parent:
        if (cur / ".claude").is_dir():
            return cur
        cur = cur.parent
    return Path.cwd()


def templates_dir(project_root: Path) -> Path:
    return project_root / "direct-mail-templates"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def copy_template(template_dir: Path, campaign_dir: Path) -> list[str]:
    copied = []
    for entry in sorted(template_dir.iterdir()):
        if entry.name.startswith("."):
            continue
        dest = campaign_dir / entry.name
        if entry.is_dir():
            shutil.copytree(entry, dest)
        else:
            shutil.copy2(entry, dest)
        copied.append(entry.name)
    return copied


def count_leads(csv_path: Path) -> int:
    """Count data rows in a leads CSV (excludes header)."""
    with csv_path.open() as f:
        total = sum(1 for _ in f)
    return max(0, total - 1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", required=True,
                        help="Campaign id, e.g. 2026-04-14_portland-auto-shops")
    parser.add_argument("--name", required=True,
                        help="Human-readable campaign name")
    parser.add_argument("--leads", required=True,
                        help="Lead list id (without the .yaml/.csv extension)")
    parser.add_argument("--template", required=True,
                        help="Template directory name under direct-mail-templates/ at the project root")
    parser.add_argument("--size", default="6x4", choices=["6x4", "9x6", "11x6"])
    parser.add_argument("--mode", default="test", choices=["test", "live"])
    parser.add_argument("--force", action="store_true",
                        help="Overwrite an existing campaign directory")
    parser.add_argument("--notes", default="", help="Optional notes for the manifest")
    args = parser.parse_args()

    project_root = find_project_root()
    tmpl_root = templates_dir(project_root)
    if not tmpl_root.is_dir():
        print(f"Error: templates directory not found at {tmpl_root}",
              file=sys.stderr)
        print("Create it and drop one or more template subdirectories inside.",
              file=sys.stderr)
        return 1

    template_dir = tmpl_root / args.template
    if not template_dir.is_dir():
        print(f"Error: template '{args.template}' not found at {template_dir}",
              file=sys.stderr)
        print(f"Available templates: {', '.join(sorted(p.name for p in tmpl_root.iterdir() if p.is_dir()))}",
              file=sys.stderr)
        return 1

    leads_dir = project_root / "output" / "direct-mail" / "leads"
    leads_yaml = leads_dir / f"{args.leads}.yaml"
    leads_csv = leads_dir / f"{args.leads}.csv"
    if not leads_yaml.exists() or not leads_csv.exists():
        print(f"Error: lead list '{args.leads}' not found", file=sys.stderr)
        print(f"  expected: {leads_yaml}", file=sys.stderr)
        print(f"  expected: {leads_csv}", file=sys.stderr)
        return 1

    campaigns_dir = project_root / "output" / "direct-mail" / "campaigns"
    campaign_dir = campaigns_dir / args.id

    if campaign_dir.exists():
        if not args.force:
            print(f"Error: campaign directory already exists: {campaign_dir}",
                  file=sys.stderr)
            print("Pass --force to overwrite.", file=sys.stderr)
            return 1
        shutil.rmtree(campaign_dir)

    campaign_dir.mkdir(parents=True, exist_ok=True)

    copied = copy_template(template_dir, campaign_dir)

    lead_count = count_leads(leads_csv)

    manifest = {
        "id": args.id,
        "name": args.name,
        "status": "draft",
        "size": args.size,
        "template": {
            "name": args.template,
            "source_path": str(template_dir.relative_to(project_root))
                if template_dir.is_relative_to(project_root) else str(template_dir),
        },
        "leads": {
            "metadata": str(leads_yaml.relative_to(project_root)),
            "rows": str(leads_csv.relative_to(project_root)),
            "count": lead_count,
            "filter": None,
        },
        "postgrid": {
            "mode": args.mode,
            "sent_count": 0,
            "last_sent_at": None,
            "errors": [],
        },
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "notes": args.notes,
    }

    with (campaign_dir / "campaign.yaml").open("w") as f:
        yaml.safe_dump(manifest, f, sort_keys=False, default_flow_style=False)

    print(f"created campaign: {campaign_dir.relative_to(project_root)}")
    print(f"  template:  {args.template} ({len(copied)} files copied)")
    print(f"  leads:     {args.leads} ({lead_count} rows)")
    print(f"  size:      {args.size}")
    print(f"  status:    draft")
    print()
    print("Next: edit front.html / back.html, then run render_postcard.py on each side.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
