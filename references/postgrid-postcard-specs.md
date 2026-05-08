# PostGrid Postcard PDF Specs

Extracted from PostGrid's official design guideline PDFs (archived in this folder as
`postgrid-spec-6x4.pdf`, `postgrid-spec-9x6.pdf`, `postgrid-spec-11x6.pdf`). These are the authoritative
values to target when rendering postcard PDFs for upload.

## Global rules (apply to every size)

- **Bleed**: 0.125" on all four sides. Background artwork must extend all the way to the document edge,
  past the trim line.
- **Color mode**: CMYK preferred for print, but PostGrid accepts RGB PDFs and converts.
- **DPI**: 300 DPI minimum for any raster imagery (photos, PNGs). Vector/text has no DPI requirement.
- **Format**: Single-page PDF per side (front is one PDF, back is another — PostGrid takes `pdf` as the
  combined file, so typically we'd merge front+back into one 2-page PDF OR upload them separately via
  separate API calls; verify at implementation time).
- **PostGrid auto-adds on the back**: postage indicia (stamp area), return address, recipient address,
  USPS barcode. Our design must leave their zones clear of artwork.

## Per-size dimensions

### 6" × 4" (standard)

| Attribute               | Value                          | At 300 DPI (pixels) |
|-------------------------|--------------------------------|---------------------|
| Document size (w/bleed) | 6.25" × 4.25"                  | 1875 × 1275         |
| Trim size (final)       | 6" × 4"                        | 1800 × 1200         |
| Bleed margin            | 0.125" all sides               | 37.5 px             |
| **Safe zone** (front)   | 0.2" from trim edge            | 60 px from trim     |
| Text-safe distance      | 0.325" from document edge      | 97.5 px             |

**Back-only constraints** (zones that MUST be clear of artwork):
- **Right 40%** — width `2.4"` (`720 px`) on the right side of the trim area — reserved for recipient
  address, return address, postage indicia.
- **Bottom barcode zone** — `4.75" × 0.625"` (`1425 × 187.5 px`) in the bottom-left of the trim area,
  reserved for USPS barcode.

### 9" × 6"

| Attribute               | Value                          | At 300 DPI (pixels) |
|-------------------------|--------------------------------|---------------------|
| Document size (w/bleed) | 9.25" × 6.25"                  | 2775 × 1875         |
| Trim size (final)       | 9" × 6"                        | 2700 × 1800         |
| Bleed margin            | 0.125" all sides               | 37.5 px             |
| **Safe zone** (front)   | 0.125" from trim edge          | 37.5 px from trim   |
| Text-safe distance      | 0.25" from document edge       | 75 px               |

**Back-only constraints:**
- **Right 40%** — width `3.59"` (`~1077 px`) — clear of artwork
- **Bottom barcode zone** — `4.75" × 0.625"` (`1425 × 187.5 px`) — clear of artwork

### 11" × 6"

| Attribute               | Value                          | At 300 DPI (pixels) |
|-------------------------|--------------------------------|---------------------|
| Document size (w/bleed) | 11.25" × 6.25"                 | 3375 × 1875         |
| Trim size (final)       | 11" × 6"                       | 3300 × 1800         |
| Bleed margin            | 0.125" all sides               | 37.5 px             |
| **Safe zone** (front)   | 0.125" from trim edge          | 37.5 px from trim   |
| Text-safe distance      | 0.25" from document edge       | 75 px               |

**Back-only constraints:**
- **Right 33%** — width `3.6"` (`~1080 px`) — clear of artwork
- **Bottom barcode zone** — `4.75" × 0.625"` (`1425 × 187.5 px`) — clear of artwork

## Implementation notes for HTML→PDF

When building a postcard HTML:

1. **Size `#capture-this` to the full document size (with bleed)**, not just the trim. E.g. for a 6×4:
   ```css
   #capture-this {
     width: 1875px;   /* 6.25" at 300 DPI */
     height: 1275px;  /* 4.25" at 300 DPI */
   }
   ```
2. **Extend backgrounds (colors, gradients, photos) to the document edge.** Anything inside the 37.5px
   bleed margin may be trimmed off in printing.
3. **Keep all text, logos, and important content inside the safe zone.** For 6×4, that's 97.5px (0.325")
   from every document edge. For 9×6 and 11×6, it's 75px (0.25").
4. **On the back, reserve the PostGrid-managed zones.** Do not put artwork in:
   - The right 40% (6×4, 9×6) or right 33% (11×6) of the trim area
   - The bottom 0.625" × left 4.75" of the trim area (USPS barcode)
   Think of the back as "only the left half is yours to design."
5. **For rendering to PDF via Playwright:**
   ```python
   page.pdf(
       path=out_path,
       width="6.25in",
       height="4.25in",
       print_background=True,
       margin={"top": 0, "right": 0, "bottom": 0, "left": 0},
   )
   ```
   Set the viewport to match the document size in pixels (e.g. 1875×1275 for 6×4) so images render at
   300 DPI in the output PDF.
6. **For rendering to PNG for preview**, use the same viewport and screenshot `#capture-this` directly —
   the preview will be 300 DPI equivalent, which is useful for both visual review and debugging.

## Source files

- `postgrid-spec-6x4.pdf` — official PostGrid 6×4 template
- `postgrid-spec-9x6.pdf` — official PostGrid 9×6 template
- `postgrid-spec-11x6.pdf` — official PostGrid 11×6 template
