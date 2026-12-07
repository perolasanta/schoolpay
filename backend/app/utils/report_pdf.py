# app/utils/report_pdf.py
#
# ReportLab rendering of report-card preview cards.
# Consumes template-ready cards from report_templates.build_card().
# When the module guard reports watermark=true, every page is stamped.

from io import BytesIO
from typing import Any, Optional
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from app.utils.pdf_watermark import DEFAULT_WATERMARK_TEXT, draw_watermark

WATERMARK_TEXT = DEFAULT_WATERMARK_TEXT


def _style(name: str, size: float, color: str = "#1a2a4a", bold: bool = False, align: int = 0):
    return ParagraphStyle(
        name, fontName="Helvetica-Bold" if bold else "Helvetica",
        fontSize=size, leading=size + 2.5, textColor=colors.HexColor(color),
        alignment=align, spaceAfter=2,
    )


def _text(value: Any, style) -> Paragraph:
    text = escape(str(value if value not in (None, "") else "—")).replace("\n", "<br/>")
    return Paragraph(text, style)


def _accent(settings: dict[str, Any]) -> colors.Color:
    value = (settings or {}).get("accent_color") or "#D4A843"
    try:
        return colors.HexColor(value)
    except Exception:
        return colors.HexColor("#D4A843")


def _subject_table(card: dict[str, Any], body_style, head_style) -> Table:
    template = card.get("template") or {}
    compact = bool(template.get("compact"))
    columns = template.get("columns") or ["subject", "total", "percent", "grade"]
    labels = {
        "subject": "Subject", "components": "Components", "total": "Total",
        "percent": "%", "grade": "Grade", "position": "Pos",
    }
    header = [_text(labels[key], head_style) for key in columns]
    rows = [header]

    for subject in card.get("subjects") or []:
        components = ", ".join(
            f"{item.get('name') or '—'}: {item.get('score') if item.get('score') is not None else '—'}/{item.get('max_score')}"
            for item in subject.get("components") or []
        )
        values = {
            "subject": subject.get("name"),
            "components": components,
            "total": subject.get("total"),
            "percent": subject.get("percent"),
            "grade": subject.get("grade"),
            "position": subject.get("position"),
        }
        rows.append([_text(values.get(key), body_style) for key in columns])
    if len(rows) == 1:
        rows.append([_text("No subjects configured", body_style)] + [
            _text("", body_style) for _ in columns[1:]
        ])

    avail = A4[0] - 32 * mm
    if compact:
        widths = [avail * 0.42, avail * 0.18, avail * 0.18, avail * 0.22]
    else:
        widths = [avail * 0.20, avail * 0.40, avail * 0.10, avail * 0.10, avail * 0.10, avail * 0.10]
    widths = widths[:len(columns)]

    table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a2a4a")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#c9ced6")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f6f8")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]))
    return table


def _logo_flowable(card: dict[str, Any]):
    logo = card.get("logo_bytes")
    if not logo:
        return None
    try:
        image = Image(BytesIO(logo))
        image.drawWidth = 18 * mm
        image.drawHeight = min(18 * mm, image.imageHeight * image.drawWidth / max(1, image.imageWidth))
        return image
    except Exception:
        return None


def _card_story(card: dict[str, Any]) -> list[Any]:
    settings = card.get("settings") or {}
    school = card.get("school") or {}
    student = card.get("student") or {}
    template = card.get("template") or {}
    compact = bool(template.get("compact"))
    accent = _accent(settings)

    count = len(card.get("subjects") or [])
    body_size = 8.5
    if count > 12:
        body_size = 7.0
    elif count > 8:
        body_size = 7.6
    body = _style("body", body_size)
    head = _style("head", body_size, "#ffffff", bold=True)
    title = _style("title", 13 if compact else 16, "#1a2a4a", bold=True)
    sub = _style("sub", 8.5, "#4a5568")
    label = _style("label", 8, "#4a5568", bold=True)
    note = _style("note", 7.5, "#4a5568")
    accent_style = _style("accent", 9, "#b8860b", bold=True)

    story: list[Any] = []
    if card.get("sample_marker"):
        marker_style = _style("sample-marker", 10, "#b42318", bold=True)
        story.append(_text(card["sample_marker"], marker_style))
        story.append(Spacer(1, 2 * mm))
    logo = _logo_flowable(card)
    identity = [
        _text(school.get("name") or "SchoolPay", title),
        _text(settings.get("school_motto") or "", sub),
        _text(f"{card.get('term', {}).get('name') or 'Term'} · {card.get('session', {}).get('name') or ''}", sub),
    ]
    if logo is not None:
        head_table = Table([[logo, identity]], colWidths=[22 * mm, A4[0] - 54 * mm], hAlign="LEFT")
        head_table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story.append(head_table)
    else:
        story.extend(identity)

    story.append(Spacer(1, 4 * mm))
    info_rows = [
        [_text("Student", label), _text(student.get("full_name"), body),
         _text("Admission No.", label), _text(student.get("admission_number"), body)],
        [_text("Class", label), _text(
            f"{card.get('class', {}).get('name') or ''}{' ' + card['arm'] if card.get('arm') else ''}", body
        ), _text("Number in class", label), _text(card.get("number_in_class", 0), body)],
    ]
    info = Table(info_rows, colWidths=[28 * mm, 62 * mm, 32 * mm, 62 * mm], hAlign="LEFT")
    info.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#c9ced6")),
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef1f5")),
        ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#eef1f5")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(info)
    story.append(Spacer(1, 3 * mm))

    story.append(_subject_table(card, body, head))
    story.append(Spacer(1, 3 * mm))

    summary = [
        [_text("Overall total", label), _text(student.get("total"), body),
         _text("Average %", label), _text(student.get("average_percent"), body)],
    ]
    summary_widths = [26 * mm, 30 * mm, 26 * mm, 30 * mm]
    if card.get("show_position", True):
        summary[0].extend([
            _text("Position", label), _text(student.get("position"), body)
        ])
        summary_widths.extend([22 * mm, 30 * mm])
    summary_table = Table(summary, colWidths=summary_widths, hAlign="LEFT")
    summary_table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.4, accent),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(summary_table)

    if template.get("show_grading_key"):
        story.append(Spacer(1, 3 * mm))
        key_text = " · ".join(
            f"{band.get('grade')}: {band.get('min_percent')}–{band.get('max_percent')}"
            f"{(' ' + band['descriptor']) if band.get('descriptor') else ''}"
            for band in card.get("bands") or []
        )
        story.append(_text("Grading key: " + key_text, note))

    story.append(Spacer(1, 4 * mm))
    story.append(_text("Class teacher's remark", label))
    story.append(_text(card.get("class_teacher_remark"), note))
    story.append(Spacer(1, 2 * mm))
    story.append(_text("Principal's remark", label))
    story.append(_text(card.get("principal_remark"), note))
    story.append(Spacer(1, 4 * mm))
    story.append(_text(settings.get("headteacher_name") or "Headteacher", accent_style))
    story.append(_text("Headteacher", label))
    if settings.get("next_term_begins"):
        story.append(_text(f"Next term begins: {settings['next_term_begins']}", note))
    return story


def render_report_pdf(
    cards: list[dict[str, Any]],
    settings: Optional[dict[str, Any]] = None,
    watermark: bool = False,
    watermark_text: str = WATERMARK_TEXT,
) -> bytes:
    """Render one card per page. Returns raw PDF bytes."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        leftMargin=16 * mm, rightMargin=16 * mm,
        topMargin=14 * mm, bottomMargin=14 * mm,
        title="SchoolPay Report Card", author="SchoolPay",
    )
    doc.pageCompression = 0  # keeps the watermark text layer inspectable

    def on_page(canvas, document):
        if watermark:
            draw_watermark(canvas, document, text=watermark_text)

    story: list[Any] = []
    for index, card in enumerate(cards):
        if index:
            story.append(PageBreak())
        story.extend(_card_story(card))
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buffer.getvalue()
