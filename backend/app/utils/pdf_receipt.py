from io import BytesIO
from datetime import datetime
from decimal import Decimal
import logging

import qrcode
from qrcode.image.pil import PilImage
from reportlab.lib.pagesizes import A5
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, Image,
)
from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT
import requests

logger = logging.getLogger(__name__)


def _fetch_logo_image(url: str, size_mm: float = 16):
    """Fetch a school logo and return a ReportLab platypus Image, or None on failure."""
    if not url:
        return None
    try:
        resp = requests.get(url, timeout=5)
        resp.raise_for_status()
        buf = BytesIO(resp.content)
        buf.seek(0)          # ← must seek to 0; ReportLab reads lazily during doc.build()
        size = size_mm * mm
        return Image(buf, width=size, height=size)
    except Exception as e:
        logger.warning(f"Logo fetch failed ({url}): {e}")
        return None

from app.utils.pdf_assets import get_school_logo_bytes

NAVY         = colors.HexColor("#0F2D4A")
GOLD         = colors.HexColor("#D4A843")
GOLD_LIGHT   = colors.HexColor("#FDF6E3")
NAVY_LIGHT   = colors.HexColor("#E8EEF4")
DARK_TEXT    = colors.HexColor("#1A1A1A")
MUTED_TEXT   = colors.HexColor("#6B7280")
BORDER_COLOR = colors.HexColor("#CBD5E1")
SUCCESS_BG   = colors.HexColor("#F0FDF4")
SUCCESS_TEXT = colors.HexColor("#166534")
DANGER_BG    = colors.HexColor("#FEF2F2")
DANGER_TEXT  = colors.HexColor("#DC2626")
WHITE        = colors.white

def _fmt(amount) -> str:
    n = Decimal(str(amount))
    return f"NGN {n:,.2f}"

def _fmt_date(dt) -> str:
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        except Exception:
            return str(dt)
    if isinstance(dt, datetime):
        return dt.strftime("%-d %B %Y, %I:%M %p")
    return str(dt)

def _make_qr(url: str, size_mm: float = 22) -> Image:
    qr = qrcode.QRCode(version=2, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=4, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    pil_img = qr.make_image(fill_color="#0F2D4A", back_color="white", image_factory=PilImage)
    buf = BytesIO()
    pil_img.save(buf, format="PNG")
    buf.seek(0)
    size = size_mm * mm
    return Image(buf, width=size, height=size)




def generate_receipt_pdf(
    *,
    receipt_number: str,
    school_name: str,
    student_name: str,
    student_admission: str,
    class_name: str,
    term_name: str,
    session_name: str,
    payment_method: str,
    payment_date,
    amount_paid: Decimal,
    total_amount: Decimal,
    amount_paid_before: Decimal,
    outstanding_after: Decimal,
    line_items: list[dict],
    recorded_by: str = "",
    reference: str = "",
    narration: str = "",
    school_address: str = "",
    school_phone: str = "",
    school_logo_url: str = "",
    verify_url: str = "",
    school_logo_url: str = "",   # <-- add this parameter
) -> BytesIO:
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A5,
        rightMargin=12*mm, leftMargin=12*mm, topMargin=10*mm, bottomMargin=10*mm,
        title=f"Receipt {receipt_number}", author="SchoolPay")

    def S(name, **kw):
        base = dict(fontName="Helvetica", fontSize=9, leading=12, textColor=DARK_TEXT)
        base.update(kw)
        return ParagraphStyle(name, **base)

    styles = {
        "school_name":   S("sn", fontName="Helvetica-Bold", fontSize=15, leading=19, textColor=WHITE, alignment=TA_CENTER),
        "school_sub":    S("ss", fontSize=8, textColor=GOLD, alignment=TA_CENTER, leading=11),
        "receipt_label": S("rl", fontName="Helvetica-Bold", fontSize=10, textColor=GOLD, alignment=TA_CENTER),
        "receipt_num":   S("rn", fontSize=9, textColor=WHITE, alignment=TA_CENTER),
        "section_head":  S("sh", fontName="Helvetica-Bold", fontSize=7, textColor=NAVY, spaceAfter=2),
        "field_label":   S("fl", fontSize=8, textColor=MUTED_TEXT),
        "field_value":   S("fv", fontName="Helvetica-Bold", fontSize=9),
        "table_head":    S("th", fontName="Helvetica-Bold", fontSize=8, textColor=WHITE),
        "table_cell":    S("tc", fontSize=8),
        "table_right":   S("tr", fontSize=8, alignment=TA_RIGHT),
        "total_label":   S("tl", fontName="Helvetica-Bold", fontSize=10),
        "total_value":   S("tv", fontName="Helvetica-Bold", fontSize=10, alignment=TA_RIGHT, textColor=NAVY),
        "footer":        S("ft", fontSize=7, textColor=MUTED_TEXT, alignment=TA_CENTER),
        "paid_stamp":    S("ps", fontName="Helvetica-Bold", fontSize=12, textColor=SUCCESS_TEXT, alignment=TA_CENTER),
        "balance_due":   S("bd", fontName="Helvetica-Bold", fontSize=9, textColor=DANGER_TEXT, alignment=TA_CENTER),
        "qr_label":      S("ql", fontSize=7, textColor=MUTED_TEXT, alignment=TA_CENTER),
    }

    story = []
    page_w = A5[0] - 24 * mm

    # HEADER
    logo_bytes = get_school_logo_bytes(school_logo_url)
    header_content = []
    if logo_bytes:
        # Keep the logo on a light tile so transparent/dark logos remain visible
        # against the navy receipt header.
        logo = Image(BytesIO(logo_bytes), width=16 * mm, height=16 * mm, kind="proportional")
        logo.hAlign = "CENTER"
        logo_tile = Table([[logo]], colWidths=[21 * mm], rowHeights=[21 * mm])
        logo_tile.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), WHITE),
            ("BOX", (0, 0), (-1, -1), 0.5, GOLD),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
        header_content.append([logo_tile, Paragraph(school_name.upper(), styles["school_name"])])
    else:
        header_content.append([Paragraph(school_name.upper(), styles["school_name"])])

    header_rows = header_content
    header_text_cell = (lambda paragraph: ["", paragraph]) if logo_bytes else (lambda paragraph: [paragraph])
    if school_address or school_phone:
        contact = "  |  ".join(filter(None, [school_address, school_phone]))
<<<<<<< Updated upstream
        header_rows.append([Paragraph(contact, styles["school_sub"])])
    header_rows.append([Paragraph("OFFICIAL PAYMENT RECEIPT", styles["receipt_label"])])
    header_rows.append([Paragraph(receipt_number, styles["receipt_num"])])

    logo_img = _fetch_logo_image(school_logo_url, size_mm=16)

    if logo_img:
        text_stack = Table(header_rows, colWidths=[page_w - 22*mm])
        text_stack.setStyle(TableStyle([
            ("LEFTPADDING", (0,0), (-1,-1), 0), ("RIGHTPADDING", (0,0), (-1,-1), 0),
            ("TOPPADDING", (0,0), (-1,-1), 0), ("BOTTOMPADDING", (0,0), (-1,-1), 1),
        ]))
        header_tbl = Table([[logo_img, text_stack]], colWidths=[18*mm, page_w - 18*mm])
        header_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,-1), NAVY),
            ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
            ("ALIGN", (0,0), (0,0), "CENTER"),
            ("TOPPADDING", (0,0), (-1,-1), 5),
            ("BOTTOMPADDING", (0,0), (-1,-1), 5),
            ("LEFTPADDING", (0,0), (0,0), 4),
            ("RIGHTPADDING", (1,0), (1,0), 8),
        ]))
    else:
        header_tbl = Table(header_rows, colWidths=[page_w])
        header_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,-1), NAVY),
            ("TOPPADDING", (0,0), (-1,-1), 5),
            ("BOTTOMPADDING", (0,0), (-1,-1), 5),
            ("LEFTPADDING", (0,0), (-1,-1), 8),
            ("RIGHTPADDING", (0,0), (-1,-1), 8),
        ]))

=======
        header_rows.append(header_text_cell(Paragraph(contact, styles["school_sub"])))
    header_rows.append(header_text_cell(Paragraph("OFFICIAL PAYMENT RECEIPT", styles["receipt_label"])))
    header_rows.append(header_text_cell(Paragraph(receipt_number, styles["receipt_num"])))
    header_tbl = Table(
        header_rows,
        colWidths=[21 * mm, page_w - 21 * mm] if logo_bytes else [page_w],
    )
    header_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,-1), NAVY),
        ("TOPPADDING", (0,0), (-1,-1), 5),
        ("BOTTOMPADDING", (0,0), (-1,-1), 5),
        ("LEFTPADDING", (0,0), (-1,-1), 8),
        ("RIGHTPADDING", (0,0), (-1,-1), 8),
    ]))
>>>>>>> Stashed changes
    story.append(header_tbl)

    story.append(Table([[""]], colWidths=[page_w], style=TableStyle([
        ("BACKGROUND", (0,0), (-1,-1), GOLD),
        ("TOPPADDING", (0,0), (-1,-1), 2),
        ("BOTTOMPADDING", (0,0), (-1,-1), 2),
    ])))
    story.append(Spacer(1, 4*mm))

    # DETAILS
    def field_row(label, value):
        return [Paragraph(label, styles["field_label"]), Paragraph(str(value) if value else "—", styles["field_value"])]

    col_w = page_w / 2 - 2*mm
    detail_data = [
        field_row("Student Name", student_name),
        field_row("Admission No.", student_admission or "—"),
        field_row("Class", class_name or "—"),
        field_row("Term / Session", f"{term_name}  |  {session_name}"),
        field_row("Payment Date", _fmt_date(payment_date)),
        field_row("Payment Method", payment_method.replace("_", " ").title()),
    ]
    if reference:
        detail_data.append(field_row("Bank Reference", reference))
    if recorded_by:
        detail_data.append(field_row("Received By", recorded_by))
    detail_tbl = Table(detail_data, colWidths=[col_w * 0.46, col_w * 1.54])
    detail_tbl.setStyle(TableStyle([
        ("TOPPADDING", (0,0), (-1,-1), 3), ("BOTTOMPADDING", (0,0), (-1,-1), 3),
        ("LEFTPADDING", (0,0), (-1,-1), 0), ("RIGHTPADDING", (0,0), (-1,-1), 0),
        ("LINEBELOW", (0,-1), (-1,-1), 0.5, BORDER_COLOR),
    ]))
    story.append(detail_tbl)
    story.append(Spacer(1, 4*mm))

    # FEE BREAKDOWN
    story.append(Paragraph("FEE BREAKDOWN", styles["section_head"]))
    fee_rows = [[Paragraph("Description", styles["table_head"]), Paragraph("Category", styles["table_head"]), Paragraph("Amount", styles["table_head"])]]
    for item in line_items:
        fee_rows.append([
            Paragraph(item.get("name", ""), styles["table_cell"]),
            Paragraph(item.get("category", "").replace("_", " ").title(), styles["table_cell"]),
            Paragraph(_fmt(item.get("amount", 0)), styles["table_right"]),
        ])
    fee_rows.append(["", "", ""])
    if total_amount != amount_paid:
        fee_rows.append([Paragraph("Total Invoice Amount", styles["field_label"]), "", Paragraph(_fmt(total_amount), styles["table_right"])])
        fee_rows.append([Paragraph("Previously Paid", styles["field_label"]), "", Paragraph(_fmt(amount_paid_before), styles["table_right"])])
    fee_rows.append([Paragraph("THIS PAYMENT", styles["total_label"]), "", Paragraph(_fmt(amount_paid), styles["total_value"])])
    n_items = len(line_items)
    n_rows = len(fee_rows)
    fee_tbl = Table(fee_rows, colWidths=[page_w*0.48, page_w*0.24, page_w*0.28])
    fee_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), NAVY), ("TEXTCOLOR", (0,0), (-1,0), WHITE),
        ("TOPPADDING", (0,0), (-1,-1), 3), ("BOTTOMPADDING", (0,0), (-1,-1), 3),
        ("LEFTPADDING", (0,0), (-1,-1), 4), ("RIGHTPADDING", (0,0), (-1,-1), 4),
        *[("BACKGROUND", (0,i+1), (-1,i+1), NAVY_LIGHT) for i in range(n_items) if i % 2 == 0],
        ("LINEBELOW", (0,0), (-1,n_items), 0.3, BORDER_COLOR),
        ("BACKGROUND", (0,n_rows-1), (-1,n_rows-1), GOLD_LIGHT),
        ("LINEABOVE", (0,n_rows-1), (-1,n_rows-1), 1.5, GOLD),
    ]))
    story.append(fee_tbl)
    story.append(Spacer(1, 4*mm))

    # BALANCE BADGE + QR
    is_paid = outstanding_after <= Decimal("0")
    if is_paid:
        badge_text, badge_style, badge_bg, badge_bdr = "ACCOUNT FULLY PAID - THANK YOU", styles["paid_stamp"], SUCCESS_BG, SUCCESS_TEXT
    else:
        badge_text, badge_style, badge_bg, badge_bdr = f"Outstanding Balance: {_fmt(outstanding_after)}", styles["balance_due"], DANGER_BG, DANGER_TEXT

    badge_inner = Table([[Paragraph(badge_text, badge_style)]], colWidths=[page_w * 0.65])
    badge_inner.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,-1), badge_bg), ("BOX", (0,0), (-1,-1), 1, badge_bdr),
        ("TOPPADDING", (0,0), (-1,-1), 8), ("BOTTOMPADDING", (0,0), (-1,-1), 8),
        ("LEFTPADDING", (0,0), (-1,-1), 6), ("RIGHTPADDING", (0,0), (-1,-1), 6),
    ]))

    if verify_url:
        qr_img = _make_qr(verify_url, size_mm=22)
        qr_label = Paragraph("Scan to verify", styles["qr_label"])
        qr_cell = Table([[qr_img], [qr_label]], colWidths=[page_w * 0.3])
        qr_cell.setStyle(TableStyle([("ALIGN", (0,0), (-1,-1), "CENTER"), ("TOPPADDING", (0,0), (-1,-1), 0), ("BOTTOMPADDING", (0,0), (-1,-1), 0)]))
        side_tbl = Table([[badge_inner, qr_cell]], colWidths=[page_w*0.67, page_w*0.33])
        side_tbl.setStyle(TableStyle([("VALIGN", (0,0), (-1,-1), "MIDDLE"), ("LEFTPADDING", (0,0), (-1,-1), 0), ("RIGHTPADDING", (0,0), (-1,-1), 0)]))
        story.append(side_tbl)
    else:
        story.append(badge_inner)

    story.append(Spacer(1, 3*mm))
    if narration:
        story.append(Paragraph(f"Note: {narration}", styles["footer"]))
        story.append(Spacer(1, 2*mm))

    # FOOTER
    story.append(HRFlowable(width=page_w, color=GOLD, thickness=1))
    story.append(Spacer(1, 2*mm))
    story.append(Paragraph(f"Generated by SchoolPay  •  {_fmt_date(datetime.now())}", styles["footer"]))
    story.append(Paragraph("This is a computer-generated receipt and does not require a signature.  Verify at schoolpay.com.ng", styles["footer"]))

    doc.build(story)
    buffer.seek(0)
    return buffer
