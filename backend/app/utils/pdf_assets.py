"""Safe, best-effort loading of remote assets used in generated PDFs."""

import logging
from io import BytesIO
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from reportlab.lib.utils import ImageReader

logger = logging.getLogger(__name__)

_MAX_LOGO_BYTES = 2 * 1024 * 1024


def get_school_logo_bytes(logo_url: str | None) -> bytes | None:
    """Download a school logo for ReportLab, returning ``None`` if unusable.

    Logos are optional branding. A bad or temporarily unavailable logo must not
    prevent a parent or school staff member from downloading a PDF.
    """
    if not logo_url:
        return None

    parsed = urlparse(logo_url)
    if parsed.scheme not in {"http", "https"}:
        logger.warning("Ignoring school logo with unsupported URL scheme")
        return None

    try:
        request = Request(logo_url, headers={"User-Agent": "SchoolPay-PDF/1.0"})
        with urlopen(request, timeout=10) as response:
            image_bytes = response.read(_MAX_LOGO_BYTES + 1)
        if not image_bytes or len(image_bytes) > _MAX_LOGO_BYTES:
            logger.warning("School logo is empty or exceeds the 2 MB limit")
            return None

        # Validate now so an invalid upload cannot fail ReportLab during build.
        ImageReader(BytesIO(image_bytes))
        return image_bytes
    except (HTTPError, URLError, OSError, ValueError) as exc:
        logger.warning(
            "Could not load school logo for PDF (url=%s): %r",
            logo_url,
            exc,
            exc_info=True,
        )
        return None
