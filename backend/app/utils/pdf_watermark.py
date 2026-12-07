# app/utils/pdf_watermark.py
#
# ReportLab-compatible watermark for module trial output.
#
# Usage in any reportlab platypus document:
#
#   from app.utils.pdf_watermark import draw_watermark
#   doc.build(story, onFirstPage=draw_watermark, onLaterPages=draw_watermark)
#
# Or with a custom message:
#
#   from functools import partial
#   on_page = partial(draw_watermark, text="TRIAL - NOT FOR RELEASE")
#
# This helper is intentionally standalone. No report is wired to it yet.

from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4

DEFAULT_WATERMARK_TEXT = "TRIAL - NOT FOR RELEASE"
_FONT = "Helvetica-Bold"
_GREY = colors.HexColor("#B7BDC7")


def draw_watermark(canvas: Any, doc: Any, text: str = DEFAULT_WATERMARK_TEXT) -> None:
    """
    Draw a large, diagonal, light-grey watermark across the current page.

    Compatible with ReportLab's onPage / onFirstPage / onLaterPage callbacks:
    the callback receives (canvas, doc). Uses doc.pagesize when available and
    falls back to A4. Saves/restores canvas state so report content that
    follows is unaffected.
    """
    page_size = getattr(doc, "pagesize", None) or A4
    width, height = float(page_size[0]), float(page_size[1])
    message = str(text or DEFAULT_WATERMARK_TEXT)

    canvas.saveState()
    try:
        # Keep the text inside the page diagonal at any page size/length.
        max_width = (width**2 + height**2) ** 0.5 * 0.85
        font_size = 52.0
        proposed = canvas.stringWidth(message, _FONT, font_size)
        if proposed > max_width and proposed > 0:
            font_size = max(12.0, font_size * max_width / proposed)

        canvas.setFont(_FONT, font_size)
        canvas.setFillColor(_GREY)
        canvas.setFillAlpha(0.45)
        canvas.translate(width / 2.0, height / 2.0)
        canvas.rotate(35)
        canvas.drawCentredString(0, -font_size / 3.0, message)
    finally:
        canvas.restoreState()
