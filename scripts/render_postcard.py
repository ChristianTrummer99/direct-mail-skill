# /// script
# requires-python = ">=3.9"
# dependencies = [
#   "playwright>=1.40",
# ]
# ///
"""
render_postcard.py — Render a postcard HTML to both a PNG (for preview) and a PDF (for PostGrid).

One HTML → one PNG preview + one PDF send-ready file. Both use the same Playwright render so they
always match visually.

The HTML must have a root element with id="capture-this" sized to the full document dimensions
(trim + bleed). See <project-root>/direct-mail-templates/README.md and the skill's
references/postgrid-postcard-specs.md for the exact pixel dimensions per postcard size.

Usage:
    uv run render_postcard.py input.html out_basename
    uv run render_postcard.py input.html out_basename --size 6x4

Produces:
    out_basename.png   (the preview — same pixel resolution as the HTML canvas)
    out_basename.pdf   (PostGrid-ready PDF at the exact physical document size)
"""

import argparse
import subprocess
import sys
from pathlib import Path

# Each size maps to (CSS pixel dimensions at 300 DPI including bleed,
# physical PDF dimensions with bleed).
#
# Document size (with bleed) = trim + 0.125" margin on all sides.
# 6x4  trim → 6.25" × 4.25" doc
# 9x6  trim → 9.25" × 6.25" doc
# 11x6 trim → 11.25" × 6.25" doc
SIZES = {
    "6x4":  {"px": (1875, 1275), "inches": (6.25, 4.25)},
    "9x6":  {"px": (2775, 1875), "inches": (9.25, 6.25)},
    "11x6": {"px": (3375, 1875), "inches": (11.25, 6.25)},
}


def ensure_browsers():
    """Install Chromium if not already present."""
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            p.chromium.launch(headless=True).close()
    except Exception:
        print("Installing Playwright Chromium browser...")
        subprocess.run(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            check=True,
        )


def render(html_path: str, out_basename: str, size: str = "6x4") -> tuple[Path, Path]:
    ensure_browsers()

    from playwright.sync_api import sync_playwright

    if size not in SIZES:
        raise ValueError(f"Unknown size '{size}'. Choose from: {', '.join(SIZES)}")

    width_px, height_px = SIZES[size]["px"]
    width_in, height_in = SIZES[size]["inches"]

    html_path = Path(html_path).resolve()
    if not html_path.exists():
        raise FileNotFoundError(f"HTML file not found: {html_path}")

    out_base = Path(out_basename)
    out_base.parent.mkdir(parents=True, exist_ok=True)
    png_path = out_base.with_suffix(".png")
    pdf_path = out_base.with_suffix(".pdf")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(
            viewport={"width": width_px, "height": height_px},
            device_scale_factor=1,  # HTML is already sized at 300 DPI natively
        )

        page.goto(f"file://{html_path}", wait_until="networkidle")
        page.wait_for_selector("#capture-this", timeout=5000)

        element = page.query_selector("#capture-this")
        if not element:
            browser.close()
            raise RuntimeError('Could not find element with id="capture-this"')

        # Check for overflow — text spilling outside the document bounds means the template is wrong.
        dims = page.evaluate("""() => {
            const el = document.getElementById('capture-this');
            return {
                scrollWidth: el.scrollWidth,
                scrollHeight: el.scrollHeight,
                clientWidth: el.clientWidth,
                clientHeight: el.clientHeight,
            };
        }""")
        if dims["scrollWidth"] > dims["clientWidth"] or dims["scrollHeight"] > dims["clientHeight"]:
            overflow_w = max(0, dims["scrollWidth"] - dims["clientWidth"])
            overflow_h = max(0, dims["scrollHeight"] - dims["clientHeight"])
            print(f"WARNING: content overflows #capture-this by {overflow_w}w × {overflow_h}h px")

        # PNG preview — screenshot the #capture-this element at native pixel size
        element.screenshot(path=str(png_path), type="png")
        print(f"PNG: {png_path}")

        # PDF for PostGrid — exact physical dimensions with bleed, zero margins, backgrounds on.
        # Our HTML uses 300 DPI pixel dimensions (e.g. 1875x1275 CSS px for 6x4), but Playwright's
        # PDF renderer treats CSS pixels at 96 DPI. Without scaling, the content would span multiple
        # pages. Scale factor = 96/300 ≈ 0.32 shrinks the CSS pixels to match the physical page.
        pdf_scale = 96 / 300
        page.pdf(
            path=str(pdf_path),
            width=f"{width_in}in",
            height=f"{height_in}in",
            scale=pdf_scale,
            print_background=True,
            margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
            prefer_css_page_size=False,
        )
        print(f"PDF: {pdf_path}")

        browser.close()

    return png_path, pdf_path


def main():
    parser = argparse.ArgumentParser(description="Render postcard HTML → PNG preview + PDF for PostGrid")
    parser.add_argument("input", help="Path to input HTML file")
    parser.add_argument("output", help="Output basename (extensions .png and .pdf will be added)")
    parser.add_argument("--size", default="6x4", choices=SIZES.keys(),
                        help="Postcard size (default: 6x4)")
    args = parser.parse_args()

    render(args.input, args.output, args.size)


if __name__ == "__main__":
    main()
