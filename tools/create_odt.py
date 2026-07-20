#!/usr/bin/env python3
"""
Create a minimal ODT file from plain text content.
Run: python3 tools/create_odt.py output.odt
"""
import sys
import zipfile
from xml.sax.saxutils import escape

CONTENT = '''SchoolPay Prospect Guide

Overview
SchoolPay is a subscription-based platform for managing school fees, payments, and reporting. This client-facing guide describes the user roles and what each role can do within a school.

School Roles and Access Levels

school_admin (Administrator): Full access to the school's SchoolPay instance.
- Manage staff: invite, update, deactivate
- Manage fee structures and academic setup
- Generate invoices and reports
- Record and void payments; approve transfers
- Access settings, users, fee setup, and reports

bursar (Bursar): Operational finance role focused on payments.
- View financial dashboards and student lists
- Record cash and bank transfer payments
- Approve transfers and confirm payments
- Send SMS notifications to parents
- Cannot manage staff or change fee structures

accountant (Accountant): Read-only financial reporting role.
- View invoices, debtors, daily collections, and reports
- Cannot record or approve payments

teacher (Teacher): View-only academic role.
- Access student lists and limited student details
- No access to financial data (invoices, payments, revenue)
- Teachers are routed to the student list rather than the full dashboard

demo_viewer (Demo Viewer): Demo/training role.
- Intended for demonstrations or training
- Mirrors bursar-like views but restricts destructive actions

Subscription and Access
- Financial features require an active school subscription.
- Schools with suspended or cancelled subscriptions will have financial actions blocked.

User Management Notes
- Only administrators (school_admin) may create, update, or delete staff accounts.
- Administrators cannot deactivate or delete their own account to prevent accidental lockout.

If you need further edits or a different layout, tell me and I will update the document.
'''

if len(sys.argv) < 2:
    print("Usage: create_odt.py output.odt")
    sys.exit(1)

outfile = sys.argv[1]

# Build minimal ODF files
content_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
    xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
    xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"
    xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"
    office:version="1.2">
  <office:body>
    <office:text>
'''

for line in CONTENT.splitlines():
    if line.strip() == "":
        content_xml += '      <text:p/>' + '\n'
    else:
        content_xml += f'      <text:p>{escape(line)}</text:p>\n'

content_xml += '''    </office:text>
  </office:body>
</office:document-content>
'''

styles_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<office:document-styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
    xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"
    xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
    office:version="1.2">
  <office:styles/>
  <office:automatic-styles/>
</office:document-styles>
'''

meta_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<office:document-meta xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
    xmlns:dc="http://purl.org/dc/elements/1.1/" office:version="1.2">
  <office:meta>
    <dc:title>SchoolPay Prospect Guide</dc:title>
  </office:meta>
</office:document-meta>
'''

manifest_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">
  <manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.text"/>
  <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>
  <manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>
  <manifest:file-entry manifest:full-path="meta.xml" manifest:media-type="text/xml"/>
</manifest:manifest>
'''

# Write ZIP with mimetype first and uncompressed
with zipfile.ZipFile(outfile, 'w') as z:
    # mimetype must be the first file and stored (no compression)
    z.writestr('mimetype', 'application/vnd.oasis.opendocument.text', compress_type=zipfile.ZIP_STORED)
    z.writestr('content.xml', content_xml)
    z.writestr('styles.xml', styles_xml)
    z.writestr('meta.xml', meta_xml)
    z.writestr('META-INF/manifest.xml', manifest_xml)

print(f'Created {outfile}')
