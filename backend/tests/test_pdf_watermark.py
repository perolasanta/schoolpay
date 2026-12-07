from io import BytesIO

import pytest
from reportlab.lib.pagesizes import A4, letter
from reportlab.pdfgen import canvas

from app.utils.pdf_watermark import DEFAULT_WATERMARK_TEXT, draw_watermark


class RecordingCanvas:
    def __init__(self):
        self.calls = []

    def saveState(self):
        self.calls.append(("saveState",))

    def restoreState(self):
        self.calls.append(("restoreState",))

    def setFont(self, font, size):
        self.calls.append(("setFont", font, size))

    def setFillColor(self, color):
        self.calls.append(("setFillColor", str(color)))

    def setFillAlpha(self, alpha):
        self.calls.append(("setFillAlpha", alpha))

    def translate(self, x, y):
        self.calls.append(("translate", x, y))

    def rotate(self, degrees):
        self.calls.append(("rotate", degrees))

    def stringWidth(self, text, font, size):
        return len(text) * size * 0.6

    def drawCentredString(self, x, y, text):
        self.calls.append(("drawCentredString", x, y, text))


def test_draw_watermark_is_diagonal_centered_and_restores_state():
    record = RecordingCanvas()
    draw_watermark(record, None, text="TRIAL COPY")

    assert record.calls[0] == ("saveState",)
    assert record.calls[-1] == ("restoreState",)
    assert ("translate", A4[0] / 2, A4[1] / 2) in record.calls
    assert ("rotate", 35) in record.calls
    assert any(call[0] == "setFillAlpha" and 0 < call[1] < 1 for call in record.calls)
    drawn = [call for call in record.calls if call[0] == "drawCentredString"]
    assert len(drawn) == 1
    assert drawn[0][3] == "TRIAL COPY"


def test_draw_watermark_uses_doc_pagesize_and_default_text():
    record = RecordingCanvas()
    doc = type("Doc", (), {"pagesize": letter})()
    draw_watermark(record, doc)

    assert ("translate", letter[0] / 2, letter[1] / 2) in record.calls
    drawn = [call for call in record.calls if call[0] == "drawCentredString"]
    assert drawn[0][3] == DEFAULT_WATERMARK_TEXT


def test_draw_watermark_works_with_a_real_reportlab_canvas():
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4, pageCompression=0)
    for _ in range(2):
        pdf.drawString(72, 720, "Report content")
        draw_watermark(pdf, pdf)
        pdf.showPage()
    pdf.save()

    raw = buffer.getvalue()
    assert raw.startswith(b"%PDF")
    assert DEFAULT_WATERMARK_TEXT.encode("ascii") in raw
    assert raw.count(b"/Type /Page") >= 2


@pytest.mark.parametrize("size", [1, 12, 80])
def test_draw_watermark_handles_unusual_text_sizes(size):
    pdf = canvas.Canvas(BytesIO(), pagesize=A4)
    draw_watermark(pdf, pdf, text="W" * size)
    pdf.showPage()
    pdf.save()
