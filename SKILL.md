---
name: direct-mail
description: >
  Orchestrates direct mail campaigns end-to-end: scraping Google Maps for business addresses
  (via Apify), designing postcards from a user-maintained HTML template library (previewed as
  PNGs before sending), and mailing them through PostGrid's API. Use this skill whenever the
  user wants to send postcards, mailers, or direct mail — including building target lists,
  picking or designing a new postcard template, previewing designs, or managing mail campaigns.
  Also triggers when the user mentions lead generation via physical mail, mailing lists,
  PostGrid, or wants to create or iterate on postcard designs.
---

# Direct Mail Campaign Assistant

This skill orchestrates direct mail campaigns for whoever is running it. The skill itself is
brand-agnostic — the sender's name, messaging, return address, and template library live in the
current project, outside the skill directory. Read them from the project root at the start of
any campaign.

## Project root resolution

Scripts auto-detect the project root by walking up from cwd to find `.claude/` or `.git/`.
Override with `--project-root <path>` or set `CLAUDE_PROJECT_ROOT=<path>`. The project is
expected to have `direct-mail-templates/`, optional `direct-mail-profile.yaml`, and
`output/direct-mail/` under its root.

## Project-local configuration

Before starting any campaign work, check the **project root** (the directory that contains
`.claude/`) for these files and load whatever exists:

- **`direct-mail-profile.yaml`** — sender identity and defaults (name, company, return address,
  phone, default messaging, any business context the user wants you to know). If this file is
  missing, ask the user for the values you need as they come up. Never invent them.
- **`direct-mail-templates/`** — the user's postcard template library. Each subdirectory is one
  reference design with `front.html`, `back.html`, and any co-located assets (headshots, logos).
  If the directory doesn't exist, tell the user — the skill can't scaffold a campaign without at
  least one template to copy from.
- **`direct-mail-assets/`** — optional shared assets (headshots, logos) that templates may
  reference via relative paths.

The skill ships no templates, no sender info, and no default messaging. It is pure plumbing.
Everything campaign-specific is the user's content in the project root.

## Data model

Before touching any files, understand the four entities you'll CRUD and how they live on disk.
This is how state persists across conversations — if you write to the right places, future-you
can pick up the campaign where it was left.

### Entities

1. **Template** — a reusable postcard design (front HTML + back HTML + co-located assets). Lives
   in the user's project at `direct-mail-templates/<name>/`. Shared across campaigns.
2. **Lead list** — a snapshot of an Apify scrape: target businesses with verified mailable
   addresses. Reusable across campaigns. Split into a `.yaml` metadata header and a `.csv` body
   of lead rows.
3. **Campaign** — one direct-mail project. Combines a template + a lead list + copy edits + a
   status. Self-contained directory you can zip up and understand in isolation.
4. **Send record** — one row in a campaign's append-only CSV audit log (one line per PostGrid
   postcard).

### Systems of record

Local files are a thin layer of pointers and caches over Apify (scraped data) and PostGrid
(contacts, postcards, delivery status). If there's ever a discrepancy, the external system
wins. We store the IDs locally so we can re-query.

| Entity        | System of record          | What we store locally |
|---------------|---------------------------|-----------------------|
| Template      | **Local** (project root)  | The HTML/assets — is the source |
| Lead data     | **Apify** (`datasetId`)   | Snapshot CSV + metadata pointing at the Apify run |
| Contact       | **PostGrid** (`contact_xxx`) | Just the ID in the send log |
| Postcard send | **PostGrid** (`postcard_xxx`) | Just the ID + last-known status in the send log |
| Campaign      | **Local** (campaign dir)  | Is the source |

### Directory layout

```
<project-root>/
├── direct-mail-profile.yaml                              ← SENDER IDENTITY + DEFAULTS
│
├── direct-mail-templates/                                ← TEMPLATE LIBRARY (user's)
│   ├── README.md                 (conventions + per-template notes)
│   └── <template-name>/          (front.html, back.html, any co-located assets)
│
├── direct-mail-assets/                                   ← OPTIONAL SHARED ASSETS
│   └── ...                       (headshots, logos, etc.)
│
└── output/direct-mail/
    │
    ├── leads/                                            ← LEAD LIBRARY (reusable)
    │   ├── 2026-04-11_miami-restaurants.yaml             (scrape metadata)
    │   └── 2026-04-11_miami-restaurants.csv              (lead rows)
    │
    └── campaigns/                                        ← CAMPAIGN WORKSPACE
        └── 2026-04-11_miami-restaurants/                 ← ONE CAMPAIGN (self-contained)
            ├── campaign.yaml     (manifest: status, template, leads ref, PostGrid refs)
            ├── front.html        (copied from template, edited for this campaign)
            ├── back.html
            ├── <asset>.png       (co-located assets, copied from the template)
            ├── front.png         (rendered preview — what the user approves)
            ├── front.pdf         (PostGrid-ready)
            ├── back.png
            ├── back.pdf
            └── sends.csv         (append-only audit log, one row per postcard)
```

### File formats

**Formats at a glance:**
- **YAML** for files humans read (`direct-mail-profile.yaml`, `campaign.yaml`, lead metadata)
- **CSV** for tabular data machines iterate over (`leads/*.csv`, `sends.csv`)
- **HTML/PNG/PDF** for postcard artifacts

Lead rows and send records don't need human readability on a row-by-row basis — they're
processed programmatically — so CSV saves tokens and parses trivially. Profile, campaign
manifest, and lead metadata ARE read by humans, so YAML's lower noise wins.

#### `campaign.yaml` — the manifest

One file per campaign. This is the canonical "what is this campaign" state. Every CRUD operation
on a campaign ultimately reads or writes this file.

```yaml
id: 2026-04-11_miami-restaurants
name: Miami Restaurants — first campaign
status: draft            # draft | previewing | approved | sending | sent | cancelled | error
size: 6x4                # 6x4 | 9x6 | 11x6

template:
  name: <template-name>
  source_path: direct-mail-templates/<template-name>

leads:
  metadata: output/direct-mail/leads/2026-04-11_miami-restaurants.yaml
  rows: output/direct-mail/leads/2026-04-11_miami-restaurants.csv
  count: 187
  filter: null           # optional string describing any subset applied

postgrid:
  mode: test             # test | live
  sent_count: 0
  last_sent_at: null
  errors: []

created_at: 2026-04-11T14:30:00Z
updated_at: 2026-04-11T14:30:00Z
notes: ""
```

**Status lifecycle:** `draft → previewing → approved → sending → sent`. Off-ramps: `cancelled`,
`error`. Always update `status` and `updated_at` together when transitioning.

#### Lead list — split YAML metadata + CSV rows

Co-located files share a stem name. Both are created together.

**`leads/<id>.yaml`** — scrape metadata (human-readable, a few dozen lines max):
```yaml
id: 2026-04-11_miami-restaurants
created_at: 2026-04-11T12:00:00Z
count: 187

source:
  type: apify
  actor: compass/crawler-google-places
  run_id: xyz123
  dataset_id: abc456
  query:
    searchStringsArray: [restaurants]
    locationQuery: Miami, FL
    countryCode: us
    maxCrawledPlacesPerSearch: 200
```

**`leads/<id>.csv`** — lead rows. Fixed column order so downstream code can rely on it:
```csv
business_name,category,address_line_1,city,state,postal_code,country,phone,website,rating,review_count,google_place_id
Mario's Pizzeria,Italian Restaurant,1234 Collins Ave,Miami,FL,33139,US,+13055551234,https://marios.example,4.5,230,ChIJ...
```

**Apify field mapping** (for reference — `scripts/apify_to_leads.py` applies this automatically;
you should not need to parse the JSON by hand):

| CSV column | Apify field |
|---|---|
| `business_name` | `title` |
| `category` | `categoryName` |
| `address_line_1` | `street` |
| `city` | `city` |
| `state` | `state` |
| `postal_code` | `postalCode` |
| `country` | `countryCode` (uppercased) |
| `phone` | `phone` |
| `website` | `website` |
| `rating` | `totalScore` |
| `review_count` | `reviewsCount` |
| `google_place_id` | `placeId` |

#### `sends.csv` — append-only audit log

One row per postcard creation attempt. Append only — never rewrite existing rows. If status
changes (e.g. a postcard later gets delivered), append a new row with the same `postcard_id` and
the new status.

```csv
ts,lead_idx,contact_id,postcard_id,status,mode,error
2026-04-11T15:00:01Z,0,contact_abc,postcard_xyz,created,test,
2026-04-11T15:00:02Z,1,contact_def,postcard_uvw,created,test,
2026-04-11T15:00:03Z,2,,,error,test,invalid_address
```

Columns: `ts` (ISO 8601 UTC), `lead_idx` (0-based row index into `leads.csv`), `contact_id`
(PostGrid), `postcard_id` (PostGrid), `status` (`created` | `error` | `delivered` | `returned`
| ...), `mode` (`test` | `live`), `error` (error message if any, else empty).

### CRUD cheat sheet

| Entity | Create | Read | Update | Delete |
|---|---|---|---|---|
| **Template** | Write HTML + assets into a new dir under `direct-mail-templates/<name>/` | Read the HTML; render to PNG for preview | Edit HTML in place | `rm -rf` the template dir |
| **Lead list** | Run Apify scrape → pipe the JSON output through `scripts/apify_to_leads.py` to produce `<id>.yaml` + `<id>.csv` in `output/direct-mail/leads/` | Read CSV, show sample, summarize metadata | Immutable — to subset, write a new filtered file | `rm` the two files (re-pullable from Apify via `dataset_id`) |
| **Campaign** | `mkdir campaigns/<id>/`, write `campaign.yaml`, copy template files, reference a leads file | Read `campaign.yaml`, `ls` the dir | Edit `campaign.yaml` (status, notes), re-render HTML/PDF as needed | `rm -rf campaigns/<id>/` — **only if `status` is `draft` or `cancelled`**. Never delete after `sending`. |
| **Send record** | Append a row to `sends.csv` after each PostGrid call | `awk`/Python over the CSV | Append a new row with the same `postcard_id` (don't rewrite) | **Never** — it's an audit log |

### Naming conventions

- **Campaign ID and lead list ID**: `<YYYY-MM-DD>_<short-label>`. Short label is kebab-case,
  describes the audience (`miami-restaurants`, `tampa-autobody`, `brooklyn-coffee-shops`). The
  date puts things in order and gives a natural handle.
- **Campaign directory name**: same as the campaign ID, so `ls campaigns/` is chronological.
- **Lead list file names**: `<id>.yaml` + `<id>.csv` as a pair (same stem).

### Scripts

Every repeatable step in the workflow has a script. Prefer these over hand-assembly so the
process stays deterministic and token-cheap:

| Script | Purpose |
|---|---|
| `scripts/apify_to_leads.py`   | Convert an Apify Google Places JSON dump into the standard `<id>.yaml` + `<id>.csv` lead list files. |
| `scripts/create_campaign.py`  | Scaffold a new campaign: resolve template from `<project-root>/direct-mail-templates/<name>/`, copy it, count leads, write a correct `campaign.yaml` manifest. |
| `scripts/render_postcard.py`  | Render `front.html` / `back.html` → matching `.png` preview + `.pdf` for PostGrid. |
| `scripts/preview_campaign.py` | Print the pre-send checklist: mode, lead sample, artifact status, placeholder detection. |
| `scripts/send_campaign.py`    | Push the campaign to PostGrid (test or live), append to `sends.csv`, update status. |
| `scripts/campaign_status.py`  | Print a status table across all campaigns under `output/direct-mail/campaigns/`. Supports `--filter <status>`. |

Run them with `uv run --offline` — all deps (`pyyaml`, `requests`, `pypdf`, `python-dotenv`,
`playwright`) are already in the uv cache, so offline mode avoids a pypi round-trip and works
even when the sandbox has no network. The one exception is `render_postcard.py`, which spawns
Chromium and needs sandbox loosening to launch the browser process.

## The workflow

A typical campaign has four phases. Walk the user through each one, getting approval before
moving to the next:

1. **Phase 1 — Build the target list**
2. **Phase 2 — Design the postcard**
3. **Phase 3 — Pre-send checklist and approval**
4. **Phase 4 — Send via PostGrid**

### Campaign state summaries

After every meaningful campaign step — lead scrape, lead filtering, template selection, design
edit, render, approval checkpoint, or send attempt — include a compact campaign state summary so
the user can see what changed and what is still unresolved:

```text
Campaign state:
- Phase: <1 lead list | 2 design | 3 approval | 4 sending>
- Leads: <source/count/status>
- Design: <not started | draft | rendered | approved>
- Send mode: <test | live | not set>
- Still needed: <missing info/placeholders/approvals, or "nothing">
- Next step: <specific next action>
```

Keep this short. It is a status guardrail, not a second checklist.

### Phase 1 — Build the target list

The user will say something like "I want to hit 200 restaurants in Miami" or "Send postcards to
auto body shops in Tampa." Your job is to turn that into a mailing list.

**How to scrape Google Maps:**

Apify is the required source for this skill's Google Maps lead generation. Do **not** silently
substitute another data source (OSM/Overpass, web search, scraped directories, etc.) just because
Apify is not immediately available. If the Apify MCP tools or token are missing, stop and ask the
user for the needed Apify access/configuration. Only use a free or less-complete fallback if the
user explicitly approves that fallback after you explain that it is not equivalent to Apify/Google
Maps coverage.

1. **Run the Apify Google Maps scraper** via the MCP tools:
   - Actor: `compass/crawler-google-places`
   - First fetch details with `mcp__apify__fetch-actor-details` if you need to check input params
   - Then call `mcp__apify__call-actor` with input like:
     ```json
     {
       "searchStringsArray": ["restaurants"],
       "locationQuery": "Miami, FL",
       "countryCode": "us",
       "maxCrawledPlacesPerSearch": 200
     }
     ```
   - Always set `countryCode` to `"us"` for US searches
   - **Capture the Apify `runId` and `datasetId` from the response** — these go into the lead
     list metadata

2. **Retrieve results** with `mcp__apify__get-actor-output`. When the dataset is large, the MCP
   tool will save the full JSON to a `tool-results/*.txt` file and print the path — grab that
   path, you'll feed it to the conversion script next.

3. **Convert the Apify JSON into a lead list** using `scripts/apify_to_leads.py`. This is the
   standard step — don't hand-parse the JSON inline. The script drops rows with missing
   addresses, de-dupes by Google place ID, writes both `<id>.yaml` (metadata) and `<id>.csv`
   (rows), and handles the state-name → USPS-code mapping.

   ```bash
   uv run --offline $SKILLS_DIR/direct-mail/scripts/apify_to_leads.py \
     --json <path-to-tool-results-json> \
     --id 2026-04-11_miami-restaurants \
     --run-id <apify-run-id> \
     --dataset-id <apify-dataset-id> \
     --search "restaurants" \
     --location "Miami, FL" \
     --max-per-search 200
   ```

   Pick the `--id` as `<YYYY-MM-DD>_<short-label>`. Pass `--search` as a comma-separated list
   matching the `searchStringsArray` you used. Use `--offline` to skip the pypi lookup — the
   dependencies are already in the uv cache.

4. **Present a summary to the user** in plain English:
   ```
   Found 187 restaurants in Miami, FL. Saved to leads/2026-04-11_miami-restaurants.

   First 5:
     1. Mario's Pizzeria — 1234 Collins Ave, Miami, FL 33139
     2. Havana Grill — 567 Calle Ocho, Miami, FL 33135
     3. ...

   Want to proceed with all 187, or filter this list first?
   ```

5. **Wait for the user to approve** before moving on. They might want to:
   - Filter by area (only certain zip codes) — write a filtered CSV as a new file alongside the
     original (e.g. `<id>_zip-33139.csv`) referencing the same YAML metadata
   - Remove specific businesses
   - Re-run with a minimum star rating filter (`placeMinimumStars` on the actor)
   - Re-run with `website: "withWebsite"` to drop places without an online presence

Lead list files are **immutable** — if you need a subset, write a new file, don't mutate the
original.

### Phase 2 — Design the postcard

Once the list is approved, design the postcard. This is the creative part — every campaign may
use a different design, and the user will often want to experiment.

**Default messaging** comes from `direct-mail-profile.yaml` if it exists. Read it at the start
of this phase and use those values unless the user overrides them for this campaign. If the file
doesn't exist, or doesn't specify the field you need, ask the user.

If the user sends an image asset (headshot, logo, product photo, etc.) along with text instructions,
explicitly acknowledge and process both the image and the text. Save/copy the image into the
campaign/template directory before referencing it from HTML, use a relative path such as
`./headshot.jpg`, then render and visually verify it. Do not drop or ignore the written campaign
details just because an image was included in the same message.

#### Step 2a: Pick a reference design (or build a new one)

`<project-root>/direct-mail-templates/` is the user's library of **reference designs**. Each
subdirectory is a complete, working HTML postcard with realistic example content already baked
in — no placeholders, no fill script, no template metadata. The reference HTML is its own
preview.

**Before touching anything, read `direct-mail-templates/README.md`.** It has the full
conventions: exact document dimensions per postcard size, safe zones, bleed areas, and the back
"reserved zones" that PostGrid stamps on. You cannot design a correct postcard without
understanding these — they're how PostGrid physically processes the mail.

To pick a design for this campaign:

1. List the subdirectories under `direct-mail-templates/` and present them briefly to the user,
   e.g.:
   ```
   I've got these postcard designs on hand:
     • <name-a> — <short description>
     • <name-b> — <short description>
   Which one? Or want me to build something new?
   ```
2. If the user wants something new, build it **before** creating the campaign files. Follow the
   rules in `direct-mail-templates/README.md`. Render it, show it, iterate until approved. Once
   approved, the new reference design lives in the library forever.
3. Building new reference designs is part of the job. Don't be precious — every campaign that
   asks for a new look enriches the library.

#### Step 2b: Create the campaign files

Once a reference design is chosen:

1. **Pick a campaign ID**: `<YYYY-MM-DD>_<short-label>`. Usually matches the lead list ID. If
   the campaign uses a different design than its name suggests, you can suffix with the template
   (e.g. `2026-04-11_miami-restaurants-personal-navy`) but keep it short.

2. **Scaffold the campaign directory** with `scripts/create_campaign.py`. This is the standard
   step — don't hand-assemble the directory or write `campaign.yaml` from scratch. The script
   validates that the template and lead list both exist, copies all template files (including
   co-located assets like headshots/logos), counts the leads, and writes a correct manifest with
   `status: draft` and current UTC timestamps.

   ```bash
   uv run --offline $SKILLS_DIR/direct-mail/scripts/create_campaign.py \
     --id <campaign-id> \
     --name "<human-readable campaign name>" \
     --leads <leads-id> \
     --template <template-name>
   ```

   Optional flags: `--size {6x4,9x6,11x6}` (default 6x4), `--mode {test,live}` (default test),
   `--notes "..."`, `--force` to overwrite an existing dir. Use `--offline` — pyyaml is in the
   uv cache, so this avoids a pypi round-trip.

3. **Edit the copied HTML files directly.** Open `campaigns/<campaign-id>/front.html` and change
   the baked-in example text to the real campaign values — headline, subhead, phone number, CTA,
   greeting, signature, whatever applies. Same for `back.html`: update the return address block,
   personal note, etc. You are writing HTML, not filling placeholders. Be thoughtful — add or
   remove elements as the campaign needs.

4. **Ask the user for any values you don't have** before editing. Don't guess the phone number,
   return address, or anything else. The postcard is their face to strangers — get it right.
   Pull defaults from `direct-mail-profile.yaml` if it exists; otherwise ask.
   (In test mode, leaving the template's placeholder values in place is fine — they'll be
   flagged in the pre-send checklist.)

5. **Update `campaign.yaml`** status to `previewing` once the HTML is written, ready for
   rendering. Edit the file in place and bump `updated_at` to the current UTC timestamp.

#### Step 2c: Render and preview

Run `render_postcard.py` on each side. It produces a PNG (for the user to review) and a PDF
(for PostGrid upload) from the same HTML in one shot:

```bash
uv run $SKILLS_DIR/direct-mail/scripts/render_postcard.py \
  output/direct-mail/campaigns/<campaign-id>/front.html \
  output/direct-mail/campaigns/<campaign-id>/front \
  --size 6x4
```

This writes `front.png` and `front.pdf` into the campaign directory. Repeat for the back.

**This script requires sandbox to be disabled** — run it via Bash with
`dangerouslyDisableSandbox: true`. Playwright launches a headless Chromium, which the default
sandbox blocks.

Show the user the PNGs using the Read tool (it renders images inline):
```
Here's the front and back. Want to tweak anything before we send?
```

During design iteration, send only the image previews (`front.png` and `back.png`). Do **not** send
PDF previews, ZIPs, or alternate image formats unless the user asks for them, you are debugging a
PostGrid upload/export issue, or the campaign has reached the final export/send step. The PDFs are
still generated for PostGrid, but the user-facing design review should stay visual and low-noise.

If they want changes, edit the HTML files directly and re-render. Iterate until they approve
both sides.

#### Step 2d: Postcard sizes

- `6x4` — standard (default, cheapest). Document size 1875×1275 px.
- `9x6` — larger, more impact. Document size 2775×1875 px.
- `11x6` — biggest option. Document size 3375×1875 px.

Default to `6x4` unless the user asks for something bigger. **Note:** the templates in the
user's library may be sized for a specific format — if the user wants a different size, you'll
need to either create a sized variant of the reference design (copy the template, adjust
dimensions and font sizes proportionally) or build a new template at that size. See
`references/postgrid-postcard-specs.md` for the exact dimensions and safe zones for each size.

#### Step 2e: Verifying correctness

After rendering, check the PNG preview with these eyes:

- **Does the background bleed edge-to-edge?** There should be no white gap around any edge of
  the document. If you see a gap, the background isn't extending into the bleed area.
- **Is all text comfortably inside the safe zone?** Anything close to the edge risks getting
  trimmed. For 6×4, text should be ≥97.5px from every edge. Use `render_postcard.py`'s WARNING
  output — if it warns about overflow, something is broken.
- **Back only: is the right column empty?** PostGrid stamps the address there. For 6×4, the
  right 720 px of trim must have no artwork. For 11×6, the right 33% (1080 px).
- **Back only: is the bottom barcode zone empty?** The bottom-left 4.75" × 0.625" (1425 × 187.5
  px for 6×4) must be clear for the USPS barcode.

If any of these are wrong, fix the HTML and re-render. Don't ship a broken postcard to PostGrid
— it'll print with overlapping addresses or cut-off content.

### Phase 3 — Pre-send checklist and approval

**THIS IS THE MOST IMPORTANT STEP.** Sending a campaign means real postcards arrive at real
businesses with the user's name on them. There is no undo. Before running `send_campaign.py` in
ANY mode — even test — you MUST walk through this checklist WITH the user and get explicit
approval for each item. Do not skip this. Do not auto-approve. Do not combine it with other
steps. Present it as its own distinct moment in the conversation.

#### Generating the checklist

Don't hand-assemble the checklist text — use `scripts/preview_campaign.py`. It loads
`campaign.yaml`, counts and samples the leads, verifies every postcard artifact exists, and
auto-detects common placeholder strings in the HTML and manifest. It exits with a non-zero code
if artifacts are missing or if live mode has placeholders, which doubles as a safety gate.

```bash
uv run --offline $SKILLS_DIR/direct-mail/scripts/preview_campaign.py \
  output/direct-mail/campaigns/<campaign-id>
```

The script prints the structured text portion of the checklist. You still have to:
1. Show the `front.png` and `back.png` inline (the script tells you the paths).
2. Add the cost estimate yourself if mode is live.
3. Wait for explicit user approval before moving on.

#### Checklist shape

The script produces this — present it verbatim, then inline the PNGs:

```
CAMPAIGN PRE-SEND CHECKLIST
============================

Campaign:    {campaign name}
Template:    {template name}
Size:        {size}
Mode:        {TEST or LIVE}

LEADS
  Source:    {lead list id}
  Count:    {N} businesses
  Filter:   {any filters applied, or "none"}
  Sample:   {show first 3 business names + addresses}

POSTCARD
  Front:    {show the front PNG inline}
  Back:     {show the back PNG inline}

SENDER
  Name:     {sender name}
  Address:  {sender address}
  Phone:    {phone on the postcard}

COST (if live mode)
  Postcards: {N} × ${per-piece cost} = ${total estimate}

⚠️  Does everything above look correct?
    Reply YES to proceed, or tell me what to change.
```

**Rules:**
- Always show both PNG previews inline (front AND back) — don't just reference them.
- **Placeholder data policy depends on mode:**
  - **TEST mode** — placeholders are OK. Test mode exists to exercise the pipeline without
    mailing anything, so `(555) 123-4567`, `123 Main Street`, `Your City ST 12345` etc. are
    fine. Flag them as placeholders in the checklist so the user sees what's provisional, but
    **do not block the send**. Proceed on approval.
  - **LIVE mode** — placeholders are a hard stop. If ANY field shows obviously fake data,
    refuse to send and ask the user for real values. Real businesses will receive this.
- If the mode is LIVE, emphasize that real mail will be sent and add the cost estimate.
- If the mode is TEST, note that no real mail will be sent but the PostGrid dashboard will show
  test entries.
- Wait for an explicit "yes" or equivalent. "ok", "looks good", "send it", "go" all count.
  Silence, ambiguity, or "let me think" do NOT count — wait.

#### After approval

Once the user approves, proceed to the send step below.

### Phase 4 — Send via PostGrid

**How to send:**

Use `scripts/send_campaign.py`. It handles the full loop: loads the API key from `.env`
internally (never exposing it), merges front+back PDFs, creates PostGrid contacts, creates
postcards, appends to `sends.csv`, and updates `campaign.yaml` status. You never need to call
curl or touch API keys.

```bash
# Dry run — shows what would happen without calling the API
uv run $SKILLS_DIR/direct-mail/scripts/send_campaign.py \
  output/direct-mail/campaigns/<campaign-id> --dry-run

# Test mode (default) — creates test objects in PostGrid, no real mail
uv run $SKILLS_DIR/direct-mail/scripts/send_campaign.py \
  output/direct-mail/campaigns/<campaign-id>

# Live mode — sends real mail (only after explicit user approval)
uv run $SKILLS_DIR/direct-mail/scripts/send_campaign.py \
  output/direct-mail/campaigns/<campaign-id> --live

# Limit to first N leads (useful for testing)
uv run $SKILLS_DIR/direct-mail/scripts/send_campaign.py \
  output/direct-mail/campaigns/<campaign-id> --limit 5
```

The script is resumable — if it crashes midway, re-running it skips leads that already have a
"created" row in `sends.csv`.

**This script requires `dangerouslyDisableSandbox: true`** in the Bash tool because it makes
outbound HTTPS calls to PostGrid's API.

**Why PDF and not raw HTML?** PostGrid can accept HTML, but then their server re-renders it with
their renderer, which means: (a) any local images (relative `./headshot.png` etc.) can't be
fetched because they're on our filesystem, and (b) what you saw in the preview might not match
what gets printed. By rendering HTML → PDF locally via Playwright, we lock in exactly what gets
printed. The PNG the user approved and the PDF we ship are the same render.

**Switching to LIVE mode:** When the user says "send for real" or "go live", swap
`POSTGRID_TEST_KEY` for `POSTGRID_API_KEY` in the API calls. Confirm one more time:
```
Switching to LIVE mode. This will send 187 real postcards.
Are you sure? (yes/no)
```

**PostGrid endpoint reference:** If you need to look up additional endpoint details
(cancellation, webhooks, tracking, return envelopes, etc.), use the `postgrid-api` skill at
`$SKILLS_DIR/postgrid-api/` — read its `references/endpoint_index.md` to find what you need.

## Important guidelines

- **NEVER skip the pre-send checklist.** Phase 3 exists for a reason — real postcards with the
  user's name go to real businesses. Show the checklist, show the previews, get explicit
  approval. Every time.
- **Never send LIVE mail with placeholder data.** In live mode, if you see "(555) 123-4567",
  "123 Main Street", "Your City", or any obviously fake values in the postcard or sender
  address, STOP and ask for real values. In test mode, placeholders are fine — flag them in the
  checklist so the user knows what's provisional, but proceed on approval.
- **Never send live mail without explicit approval.** Always start with the test key.
- **Show costs before sending.** PostGrid charges per piece — remind the user of the count.
- **Keep it conversational.** Don't dump raw JSON or API responses. Summarize results in plain
  English.
- **Ask for the phone number** if you don't have it. It's often the centerpiece of the postcard.
- **Log everything.** After a campaign, summarize what was sent: count, target industry,
  location, date. This helps the user track ROI.
- **Templates are a living library.** Don't treat `direct-mail-templates/` as fixed. Build new
  reference designs whenever the user wants something different — each one should follow the
  conventions in `direct-mail-templates/README.md`. Over time, the library becomes the user's
  personal postcard design system.
- **Show, don't describe.** When designing or tweaking a postcard, always render the PNG and
  show it instead of describing the design in words. Visual feedback is faster and less
  error-prone.
- **Render once, use twice.** `render_postcard.py` produces a PNG and a PDF from the same HTML
  render in one shot. What the user approves in the preview is exactly what gets mailed.
