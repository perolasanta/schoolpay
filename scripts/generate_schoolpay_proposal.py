#!/usr/bin/env python3
"""Generate a client-ready SchoolPay SaaS proposal as a .docx file.

This script intentionally uses only the Python standard library so the proposal
can be regenerated without installing office/document packages.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile


OUT = Path("SchoolPay_SaaS_Proposal.docx")

NS = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
)


def x(text: object) -> str:
    return escape(str(text), {'"': "&quot;"})


def text_run(text: str, bold: bool = False, color: str | None = None, size: int | None = None) -> str:
    props = []
    if bold:
        props.append("<w:b/>")
    if color:
        props.append(f'<w:color w:val="{color}"/>')
    if size:
        props.append(f'<w:sz w:val="{size}"/>')
        props.append(f'<w:szCs w:val="{size}"/>')
    rpr = f"<w:rPr>{''.join(props)}</w:rPr>" if props else ""
    return f'<w:r>{rpr}<w:t xml:space="preserve">{x(text)}</w:t></w:r>'


def paragraph(
    text: str = "",
    *,
    style: str | None = None,
    align: str | None = None,
    bold: bool = False,
    color: str | None = None,
    size: int | None = None,
    before: int | None = None,
    after: int | None = None,
    page_break_before: bool = False,
    keep_next: bool = False,
) -> str:
    ppr = []
    if style:
        ppr.append(f'<w:pStyle w:val="{style}"/>')
    if align:
        ppr.append(f'<w:jc w:val="{align}"/>')
    if before is not None or after is not None:
        spacing = []
        if before is not None:
            spacing.append(f'w:before="{before}"')
        if after is not None:
            spacing.append(f'w:after="{after}"')
        ppr.append(f"<w:spacing {' '.join(spacing)}/>")
    if page_break_before:
        ppr.append("<w:pageBreakBefore/>")
    if keep_next:
        ppr.append("<w:keepNext/>")
    props = f"<w:pPr>{''.join(ppr)}</w:pPr>" if ppr else ""
    return f"<w:p>{props}{text_run(text, bold=bold, color=color, size=size)}</w:p>"


def mixed_paragraph(parts: Iterable[tuple[str, bool]], *, style: str | None = None, after: int = 120) -> str:
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/><w:spacing w:after="{after}"/></w:pPr>' if style else f'<w:pPr><w:spacing w:after="{after}"/></w:pPr>'
    runs = "".join(text_run(text, bold=bold) for text, bold in parts)
    return f"<w:p>{ppr}{runs}</w:p>"


def bullet(text: str) -> str:
    return (
        '<w:p><w:pPr><w:pStyle w:val="ListBullet"/>'
        '<w:spacing w:after="80"/></w:pPr>'
        f'{text_run("- " + text)}</w:p>'
    )


def numbered(text: str) -> str:
    return (
        '<w:p><w:pPr><w:pStyle w:val="ListNumber"/>'
        '<w:spacing w:after="80"/></w:pPr>'
        f'{text_run("- " + text)}</w:p>'
    )


def shaded_box(text: str, fill: str = "EAF4F1", border: str = "0F766E") -> str:
    return (
        '<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/>'
        '<w:tblBorders>'
        f'<w:top w:val="single" w:sz="10" w:space="0" w:color="{border}"/>'
        f'<w:left w:val="single" w:sz="10" w:space="0" w:color="{border}"/>'
        f'<w:bottom w:val="single" w:sz="10" w:space="0" w:color="{border}"/>'
        f'<w:right w:val="single" w:sz="10" w:space="0" w:color="{border}"/>'
        '</w:tblBorders></w:tblPr><w:tr><w:tc>'
        f'<w:tcPr><w:tcW w:w="9000" w:type="dxa"/><w:shd w:fill="{fill}"/>'
        '<w:tcMar><w:top w:w="180" w:type="dxa"/><w:left w:w="220" w:type="dxa"/>'
        '<w:bottom w:w="180" w:type="dxa"/><w:right w:w="220" w:type="dxa"/></w:tcMar></w:tcPr>'
        f'{paragraph(text, bold=True, color="134E4A", after=0)}'
        '</w:tc></w:tr></w:tbl>'
    )


def table(headers: list[str], rows: list[list[str]], widths: list[int] | None = None) -> str:
    widths = widths or [int(9000 / len(headers))] * len(headers)

    def cell(text: str, width: int, header: bool = False) -> str:
        shade = '<w:shd w:fill="0F172A"/>' if header else ""
        color = "FFFFFF" if header else None
        return (
            f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>{shade}'
            '<w:tcMar><w:top w:w="100" w:type="dxa"/><w:left w:w="120" w:type="dxa"/>'
            '<w:bottom w:w="100" w:type="dxa"/><w:right w:w="120" w:type="dxa"/></w:tcMar></w:tcPr>'
            f'{paragraph(text, bold=header, color=color, after=0)}'
            '</w:tc>'
        )

    header_row = "<w:tr>" + "".join(cell(h, widths[i], True) for i, h in enumerate(headers)) + "</w:tr>"
    body_rows = []
    for row in rows:
        body_rows.append("<w:tr>" + "".join(cell(row[i], widths[i]) for i in range(len(headers))) + "</w:tr>")
    return (
        '<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="0" w:type="auto"/>'
        '<w:tblBorders><w:top w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:left w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/></w:tblBorders>'
        '</w:tblPr>'
        + header_row
        + "".join(body_rows)
        + "</w:tbl>"
    )


@dataclass(frozen=True)
class Section:
    title: str
    body: list[str]


def document_xml() -> str:
    body: list[str] = []

    body.extend(
        [
            paragraph("SCHOOLPAY", style="Title", align="center", bold=True, color="0F766E", size=52, after=120),
            paragraph("[Insert SchoolPay Logo Here]", align="center", bold=True, color="64748B", size=20, after=160),
            paragraph("Proposal for Digital School Fees & Payment Management System", style="Subtitle", align="center", color="334155", size=26, after=260),
            shaded_box("Prepared for: [School Name] | Address: [School Address] | Date: [Proposal Date]"),
            paragraph("", after=180),
            table(
                ["Prepared By", "Client Details"],
                [
                    ["[Company / Representative Name]", "[School Name]"],
                    ["Website: [Website URL]", "Contact Person: [School Contact Person]"],
                    ["Email: [Email Address]", "Phone: [School Phone Number]"],
                    ["Phone / WhatsApp: [Phone Number]", "Address: [School Address]"],
                ],
                [4500, 4500],
            ),
            paragraph("Proposal Validity: [Validity Period]", align="center", color="64748B", after=260),
            paragraph("Confidential Business Proposal", align="center", bold=True, color="0F766E", after=0),
            paragraph("This document is prepared for internal review by the school proprietor, management team, bursar, accountant, ICT lead, and board representatives.", align="center", color="64748B", size=20, after=0),
        ]
    )

    body.append(paragraph("Table of Contents", style="Heading1", page_break_before=True))
    toc = [
        "1. Executive Summary",
        "2. Problems Schools Currently Face",
        "3. Proposed Solution",
        "4. How SchoolPay Works",
        "5. Benefits to the School",
        "6. Key Features",
        "7. SMS Notification Infrastructure",
        "8. Why SchoolPay Is Better Than Manual Processes",
        "9. Implementation Plan",
        "10. School Responsibilities During Onboarding",
        "11. Pricing Proposal",
        "12. Security, Privacy & Compliance",
        "13. Support & Contact",
        "14. Approval & Next Steps",
    ]
    body.extend(bullet(item) for item in toc)

    body.append(paragraph("1. Executive Summary", style="Heading1", page_break_before=True))
    body.append(paragraph("SchoolPay is a modern fee management and payment automation platform built for Nigerian nursery, primary, and secondary schools. SchoolPay is offered as a subscription-based Software-as-a-Service (SaaS) platform, helping schools manage the full fee cycle from student records and fee setup to invoice generation, parent payments, digital receipts, debtor follow-up, reporting, and staff access control."))
    body.append(paragraph("The goal is simple: help [School Name] collect school fees faster, reduce manual reconciliation, improve financial visibility, and give parents a convenient, professional payment experience."))
    body.append(shaded_box("Expected outcome: cleaner records, faster payment confirmation, fewer receipt disputes, better debtor tracking, and real-time visibility for school management."))

    body.append(paragraph("2. Problems Schools Currently Face", style="Heading1"))
    for item in [
        "Manual fee reconciliation consumes bursar and accountant time.",
        "Bank transfers are difficult to confirm when parents use unclear narration.",
        "Paper receipts can be misplaced, duplicated, or difficult to audit.",
        "Management often waits for manual spreadsheets before knowing collection status.",
        "Debtor lists become outdated quickly, especially across classes and terms.",
        "Parents experience long queues, repeated calls, and delayed confirmation.",
        "Staff access to sensitive financial records is often hard to control.",
    ]:
        body.append(bullet(item))

    body.append(paragraph("3. Proposed Solution", style="Heading1"))
    body.append(paragraph("SchoolPay provides [School Name] with a secure cloud-based system for managing school fees, invoices, payments, receipts, reports, and reminders. Each school receives its own protected dashboard, while parents can use secure payment links without needing to log in."))
    body.append(table(
        ["Area", "SchoolPay Capability", "Value to the School"],
        [
            ["Billing", "Termly fee structures and automatic invoices", "Reduces repetitive calculations and billing errors"],
            ["Payments", "Paystack online payments, cash records, and bank transfer tracking", "Keeps all payment channels in one organized record"],
            ["Receipts", "Digital receipt numbers and downloadable PDF receipts", "Improves proof of payment and audit readiness"],
            ["Debtors", "Unpaid and partial payment tracking with SMS reminders", "Improves fee recovery and parent follow-up"],
            ["Reporting", "Daily collections, term summaries, class revenue, and CSV/PDF exports", "Gives management reliable financial visibility"],
            ["Access Control", "Administrator, bursar, accountant, teacher, and viewer roles", "Limits sensitive actions to authorized staff"],
        ],
        [1800, 3600, 3600],
    ))

    body.append(paragraph("4. How SchoolPay Works", style="Heading1"))
    flow = [
        "School sets up sessions, terms, classes, arms, fee items, and due dates.",
        "SchoolPay generates invoices for students based on the approved fee structure.",
        "Parents receive or open a secure payment link for the student invoice.",
        "Parents pay online through Paystack or submit bank transfer proof.",
        "The system confirms online payments automatically or routes transfer claims for approval.",
        "Receipts are generated and the school dashboard updates in real time.",
        "Management reviews collections, outstanding balances, and debtor reports.",
    ]
    body.extend(numbered(item) for item in flow)
    body.append(shaded_box("Parent -> Payment -> Confirmation -> Receipt -> School Dashboard Update", fill="EFF6FF", border="2563EB"))

    body.append(paragraph("5. Benefits to the School", style="Heading1"))
    benefits = [
        ("Faster revenue collection", "Parents can pay from anywhere, and staff can confirm payments faster."),
        ("Reduced errors and disputes", "Invoices, balances, receipts, and transaction logs remain linked to each student."),
        ("Better accountability", "Role-based access and approval workflows help management trace staff actions."),
        ("Improved parent experience", "Parents get clear fee details, convenient payment options, and receipt access."),
        ("Real-time financial visibility", "Owners and administrators can see collected, outstanding, paid, partial, and unpaid figures."),
        ("Professional school image", "Digital payment links, receipts, and reports present the school as organized and modern."),
    ]
    body.append(table(["Benefit", "Practical Impact"], [[a, b] for a, b in benefits], [3000, 6000]))

    body.append(paragraph("6. Key Features", style="Heading1"))
    features = [
        "Secure school dashboard for administrators, bursars, accountants, and approved staff.",
        "Student management with class, arm, session, guardian details, and bulk import support.",
        "Academic setup for sessions, terms, classes, arms, and active term selection.",
        "Fee structure management by class and term, including line items and due dates.",
        "Automatic invoice generation with paid, partial, and unpaid statuses.",
        "Public parent payment page with secure tokenized invoice access.",
        "Online card, bank, and USSD payments through Paystack.",
        "Cash and bank transfer recording for offline school payments.",
        "Bank transfer proof upload and approval workflow.",
        "Digital receipts and PDF receipt downloads.",
        "Debtors report and SMS reminders with payment links.",
        "Dedicated Termii SMS account integration, school-owned SMS wallet, custom sender ID setup, and dashboard SMS balance visibility.",
        "Daily collection reports by date range and payment method.",
        "Financial reports including class revenue, term summaries, defaulters, CSV exports, and PDFs.",
        "Dashboard analytics for total invoiced, collected, outstanding, collection rate, and recent payments.",
        "Staff and role management with restricted permissions.",
        "School profile and bank account setup with validation support.",
        "Class promotion for new sessions, repeat students, and withdrawn students.",
        "Subscription visibility, invoices, and platform terms acceptance.",
    ]
    body.extend(bullet(item) for item in features)

    body.append(paragraph("7. SMS Notification Infrastructure", style="Heading1"))
    body.append(paragraph("SchoolPay integrates with Termii to provide SMS notifications for payment reminders, debtor follow-up, payment confirmations, and operational alerts. This SMS setup is designed so each school controls its own communication infrastructure and messaging costs."))
    body.append(table(
        ["SMS Area", "How It Works"],
        [
            ["Dedicated Termii Account", "Each school operates its own dedicated Termii SMS account."],
            ["Custom Sender ID", "Each school may use a custom approved sender ID, subject to regulatory and provider approval."],
            ["School-Owned Wallet", "SMS credits are funded directly by the school and remain under the school's ownership and control."],
            ["Transparent Usage", "SMS balance visibility is available from the school dashboard."],
            ["Provider Pricing", "Current SMS delivery pricing is determined by Termii and is approximately NGN 5 per SMS message, subject to change by the provider."],
        ],
        [2800, 6200],
    ))
    body.append(shaded_box("SchoolPay provides the integration layer; the school owns and funds its SMS wallet. This keeps communication costs transparent, controlled, and scalable."))

    body.append(paragraph("8. Why SchoolPay Is Better Than Manual Processes", style="Heading1"))
    body.append(table(
        ["Manual Process", "SchoolPay Process"],
        [
            ["Handwritten or spreadsheet invoices", "System-generated invoices based on approved fee structures"],
            ["Manual bank alert checks", "Paystack webhook confirmation and transfer approval records"],
            ["Paper receipts", "Digital receipt numbers and downloadable PDFs"],
            ["Outdated debtor lists", "Live unpaid and partial payment reports"],
            ["Verbal staff updates", "Dashboard analytics and exportable reports"],
            ["Open access to financial records", "Role-based staff permissions"],
            ["Repeated parent calls", "SMS reminders and secure payment links"],
        ],
        [4500, 4500],
    ))

    body.append(paragraph("9. Implementation Plan", style="Heading1"))
    body.append(table(
        ["Phase", "Timeline", "Activities", "Deliverables"],
        [
            ["Phase 1: Setup", "Week 1", "Create school account, configure school profile, academic structure, bank/payment settings, Termii SMS integration, sender ID setup, and dashboard access configuration.", "Configured SchoolPay dashboard"],
            ["Phase 2: Data & Fees", "Week 1-2", "Import students, add guardian contacts, configure fee structures, and generate invoices.", "Ready student records and invoices"],
            ["Phase 3: Training", "Week 2", "Train administrator, bursar, accountant, and relevant staff on daily workflows.", "Trained staff and usage guide"],
            ["Phase 4: Go Live", "Week 3", "Send payment links, begin collections, monitor payment approvals, receipts, and reports.", "Live fee collection system"],
            ["Phase 5: Support", "Ongoing", "Provide support, issue resolution, updates, and termly readiness assistance.", "Stable operational support"],
        ],
        [1500, 1400, 3700, 2400],
    ))

    body.append(paragraph("10. School Responsibilities During Onboarding", style="Heading1"))
    body.append(paragraph("To ensure a smooth and timely deployment, [School Name] will provide the operational information and approvals needed to configure the system correctly."))
    for item in [
        "Completed student data template.",
        "Parent and guardian phone numbers for payment communication and reminders.",
        "School logo and branding assets.",
        "Official school bank account details.",
        "Designated implementation contact person.",
        "Termii account access for SMS setup, wallet management, and sender ID approval.",
        "Approved fee structure by class, term, session, and fee item.",
    ]:
        body.append(bullet(item))

    body.append(paragraph("11. Pricing Proposal", style="Heading1"))
    body.append(paragraph("SchoolPay pricing is structured around a one-time onboarding and implementation fee plus recurring per-student subscription pricing per term. This keeps setup effort clear while aligning ongoing subscription cost with school size."))
    body.append(table(
        ["Plan", "Student Limit", "Subscription Price", "Included"],
        [
            ["Starter", "Up to 200 students", "NGN 1,000 / student / term", "Dashboard, student records, invoices, payments, receipts, basic reports"],
            ["Professional", "Up to 500 students", "NGN 900 / student / term", "Everything in Starter plus debtor workflows, SMS reminders, exports, staff roles, advanced reports"],
            ["Enterprise", "Up to 1,000 students", "NGN 800 / student / term", "Everything in Professional plus priority onboarding, larger-school support, and expanded reporting needs"],
        ],
        [1900, 2700, 2100, 2300],
    ))
    body.append(paragraph("One-Time Onboarding & Implementation", style="Heading2"))
    body.append(table(
        ["Plan", "One-Time Fee", "Covers"],
        [
            ["Starter", "NGN 75,000", "School setup, configuration, data import assistance, and staff onboarding"],
            ["Professional", "NGN 100,000", "Expanded setup, data review, workflow configuration, and staff training"],
            ["Enterprise", "NGN 150,000", "Large-school onboarding, advanced configuration, reporting setup, and priority implementation support"],
        ],
        [2600, 2200, 4200],
    ))
    body.append(paragraph("Additional Charges", style="Heading2"))
    for item in [
        "Online transaction charges are paid directly by parents during online payments.",
        "SMS notifications are billed separately based on actual usage.",
        "Current SMS cost via Termii is approximately NGN 5 per SMS message, subject to provider changes.",
        "Schools maintain and fund their own SMS wallet balance.",
        "Custom work, unusual data cleanup, or additional onsite training may be quoted separately where required.",
    ]:
        body.append(bullet(item))
    body.append(paragraph("Payment Terms: [Termly / Annual Billing]. Renewal Date: [Renewal Date]. Cancellation / Notice Period: [Notice Period]."))

    body.append(paragraph("12. Security, Privacy & Compliance", style="Heading1"))
    security_items = [
        "Secure login with token-based authentication.",
        "Role-based access control for administrators, bursars, accountants, teachers, and viewers.",
        "School-scoped data separation so each school accesses only its own records.",
        "Paystack payment verification and webhook validation for online payments.",
        "Transaction logs and approval trails for accountability.",
        "Idempotency controls to reduce duplicate payment processing.",
        "Password reset and login rate limiting protections.",
        "Secure upload handling for bank transfer proof.",
        "Regular backup and recovery processes to be defined in the service agreement.",
        "Data protection practices aligned with responsible handling of school, parent, student, and payment information.",
    ]
    body.extend(bullet(item) for item in security_items)

    body.append(paragraph("13. Support & Contact", style="Heading1"))
    body.append(table(
        ["Support Channel", "Details"],
        [
            ["Primary Phone", "[Phone Number]"],
            ["WhatsApp", "[WhatsApp Number]"],
            ["Email", "[Email Address]"],
            ["Website", "[Website URL]"],
            ["Office Address", "[Company Address]"],
            ["Support Hours", "[Support Days and Hours]"],
            ["Escalation Contact", "[Escalation Name / Phone / Email]"],
        ],
        [3000, 6000],
    ))
    body.append(paragraph("Support includes onboarding assistance, staff guidance, payment issue investigation, platform usage support, and periodic system updates."))

    body.append(paragraph("14. Approval & Next Steps", style="Heading1"))
    for item in [
        "Review this proposal with school management, bursary, accounts, and ICT stakeholders.",
        "Confirm preferred pricing plan, billing cycle, and implementation timeline.",
        "Provide required school details, logo, bank account information, academic structure, and student data template.",
        "Schedule a product demonstration and onboarding session.",
        "Approve the proposal and begin setup.",
    ]:
        body.append(numbered(item))

    body.append(paragraph("Acceptance", style="Heading2"))
    body.append(table(
        ["For [School Name]", "For [Company / SchoolPay Representative]"],
        [
            ["Name: ______________________________", "Name: ______________________________"],
            ["Title: ______________________________", "Title: ______________________________"],
            ["Signature: __________________________", "Signature: __________________________"],
            ["Date: _______________________________", "Date: _______________________________"],
        ],
        [4500, 4500],
    ))

    sect = (
        '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
        '<w:pgMar w:top="900" w:right="900" w:bottom="900" w:left="900" w:header="720" w:footer="720" w:gutter="0"/>'
        '</w:sectPr>'
    )
    return f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {NS}><w:body>{"".join(body)}{sect}</w:body></w:document>'


def styles_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/><w:qFormat/>
    <w:pPr><w:spacing w:after="160" w:line="276" w:lineRule="auto"/></w:pPr>
    <w:rPr><w:rFonts w:ascii="Aptos" w:hAnsi="Aptos"/><w:sz w:val="22"/><w:color w:val="1E293B"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Title">
    <w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:qFormat/>
    <w:rPr><w:rFonts w:ascii="Aptos Display" w:hAnsi="Aptos Display"/><w:b/><w:sz w:val="52"/><w:color w:val="0F766E"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Subtitle">
    <w:name w:val="Subtitle"/><w:basedOn w:val="Normal"/><w:qFormat/>
    <w:rPr><w:rFonts w:ascii="Aptos" w:hAnsi="Aptos"/><w:sz w:val="26"/><w:color w:val="475569"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
    <w:pPr><w:spacing w:before="360" w:after="160"/><w:keepNext/></w:pPr>
    <w:rPr><w:rFonts w:ascii="Aptos Display" w:hAnsi="Aptos Display"/><w:b/><w:sz w:val="32"/><w:color w:val="0F172A"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading2">
    <w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
    <w:pPr><w:spacing w:before="240" w:after="120"/><w:keepNext/></w:pPr>
    <w:rPr><w:rFonts w:ascii="Aptos Display" w:hAnsi="Aptos Display"/><w:b/><w:sz w:val="26"/><w:color w:val="0F766E"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="ListBullet">
    <w:name w:val="List Bullet"/><w:basedOn w:val="Normal"/><w:qFormat/>
    <w:pPr><w:ind w:left="420" w:hanging="220"/></w:pPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="ListNumber">
    <w:name w:val="List Number"/><w:basedOn w:val="Normal"/><w:qFormat/>
    <w:pPr><w:ind w:left="420" w:hanging="220"/></w:pPr>
  </w:style>
  <w:style w:type="table" w:styleId="TableGrid">
    <w:name w:val="Table Grid"/><w:basedOn w:val="TableNormal"/><w:qFormat/>
    <w:tblPr><w:tblCellMar><w:top w:w="80" w:type="dxa"/><w:left w:w="80" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/><w:right w:w="80" w:type="dxa"/></w:tblCellMar></w:tblPr>
  </w:style>
</w:styles>"""


def content_types_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
  <Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>
</Types>"""


def rels_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""


def document_rels_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""


def core_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <dc:title>SchoolPay SaaS Proposal</dc:title>
  <dc:subject>Digital School Fees and Payment Management System</dc:subject>
  <dc:creator>SchoolPay</dc:creator>
  <cp:keywords>SchoolPay, school fees, payment management, SaaS, Nigerian schools</cp:keywords>
</cp:coreProperties>"""


def app_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">
  <Application>SchoolPay Proposal Generator</Application>
  <DocSecurity>0</DocSecurity>
  <ScaleCrop>false</ScaleCrop>
</Properties>"""


def main() -> None:
    with ZipFile(OUT, "w", ZIP_DEFLATED) as docx:
        docx.writestr("[Content_Types].xml", content_types_xml())
        docx.writestr("_rels/.rels", rels_xml())
        docx.writestr("word/_rels/document.xml.rels", document_rels_xml())
        docx.writestr("word/document.xml", document_xml())
        docx.writestr("word/styles.xml", styles_xml())
        docx.writestr("docProps/core.xml", core_xml())
        docx.writestr("docProps/app.xml", app_xml())
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
