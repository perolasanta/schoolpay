// src/pages/Privacy.jsx
import LegalShell from '../components/LegalShell'

const EFFECTIVE_DATE = 'March 24, 2026'

export default function Privacy() {
  return (
    <LegalShell
      title="Privacy Policy"
      subtitle="This Policy explains how SchoolPay collects, uses, and protects data."
      effectiveDate={EFFECTIVE_DATE}
    >
      <div className="card" style={{ marginBottom: 18 }}>
        <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 8, letterSpacing: '0.08em', textTransform: 'uppercase' }}>
          Table of Contents
        </div>
        <div style={{ display: 'grid', gap: 6, fontSize: 13 }}>
          <a href="#introduction">1. Introduction</a>
          <a href="#data">2. Data We Collect</a>
          <a href="#use">3. How We Use Data</a>
          <a href="#legal">4. Legal Basis</a>
          <a href="#sharing">5. Data Sharing</a>
          <a href="#retention">6. Data Retention</a>
          <a href="#security">7. Data Security</a>
          <a href="#rights">8. User Rights</a>
          <a href="#children">9. Children’s Data</a>
          <a href="#third">10. Third-Party Services</a>
          <a href="#changes">11. Changes to Policy</a>
          <a href="#contact">12. Contact</a>
        </div>
      </div>

      <div className="card" id="introduction" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>1. Introduction</h2>
        <p>
          This Privacy Policy explains how SchoolPay collects, uses, and protects user data when schools use the Platform.
        </p>
      </div>

      <div className="card" id="data" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>2. Data We Collect</h2>
        <p style={{ fontWeight: 600, marginBottom: 6 }}>Account Information</p>
        <ul style={{ paddingLeft: 18 }}>
          <li>Name</li>
          <li>Email address</li>
          <li>Phone number</li>
        </ul>
        <p style={{ fontWeight: 600, margin: '10px 0 6px' }}>School Data</p>
        <ul style={{ paddingLeft: 18 }}>
          <li>Student names</li>
          <li>Parent/guardian contact information</li>
          <li>Academic records</li>
          <li>Payment and fee records</li>
        </ul>
        <p style={{ fontWeight: 600, margin: '10px 0 6px' }}>Technical Data</p>
        <ul style={{ paddingLeft: 18 }}>
          <li>IP address</li>
          <li>Device and browser information</li>
          <li>Usage logs</li>
        </ul>
      </div>

      <div className="card" id="use" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>3. How We Use Data</h2>
        <p>We use collected data to:</p>
        <ul style={{ marginTop: 8, paddingLeft: 18 }}>
          <li>Operate and maintain the Platform</li>
          <li>Process school fee payments</li>
          <li>Send notifications (SMS, WhatsApp, email)</li>
          <li>Improve system performance and security</li>
          <li>Provide customer support</li>
        </ul>
      </div>

      <div className="card" id="legal" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>4. Legal Basis (Nigeria)</h2>
        <p>We process data in line with applicable Nigerian data protection laws, including:</p>
        <ul style={{ marginTop: 8, paddingLeft: 18 }}>
          <li>User consent</li>
          <li>Contractual necessity</li>
          <li>Legitimate business interests</li>
        </ul>
      </div>

      <div className="card" id="sharing" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>5. Data Sharing</h2>
        <p>We may share necessary data with trusted third-party service providers including:</p>
        <ul style={{ marginTop: 8, paddingLeft: 18 }}>
          <li>Payment processors (e.g., Paystack, Flutterwave)</li>
          <li>Messaging providers (SMS gateways, WhatsApp APIs)</li>
          <li>Cloud hosting providers</li>
        </ul>
        <p style={{ marginTop: 8 }}>We do not sell personal data to third parties.</p>
      </div>

      <div className="card" id="retention" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>6. Data Retention</h2>
        <p>We retain data as follows:</p>
        <ul style={{ marginTop: 8, paddingLeft: 18 }}>
          <li>Active accounts: data retained while the school remains active</li>
          <li>Suspended schools: data retained for 90 days</li>
          <li>Expired trial accounts: data retained for 14 days</li>
        </ul>
        <p style={{ marginTop: 8 }}>
          After these periods, data may be permanently deleted unless legal or compliance obligations require longer retention.
        </p>
      </div>

      <div className="card" id="security" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>7. Data Security</h2>
        <p>
          We implement appropriate safeguards including encryption where applicable, access control policies,
          and secure infrastructure practices. However, no system can guarantee absolute security.
        </p>
      </div>

      <div className="card" id="rights" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>8. User Rights</h2>
        <p>Users may request:</p>
        <ul style={{ marginTop: 8, paddingLeft: 18 }}>
          <li>Access to their data</li>
          <li>Correction of inaccurate data</li>
          <li>Deletion of data (subject to legal obligations)</li>
        </ul>
        <p style={{ marginTop: 8 }}>Requests may be submitted via email.</p>
      </div>

      <div className="card" id="children" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>9. Children’s Data</h2>
        <p>
          SchoolPay processes student data on behalf of schools. Schools are responsible for obtaining any required
          parental or guardian consent before uploading student data to the Platform.
        </p>
      </div>

      <div className="card" id="third" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>10. Third-Party Services</h2>
        <p>
          The Platform integrates with external services such as payment and messaging providers. SchoolPay is not
          responsible for the privacy practices of those services.
        </p>
      </div>

      <div className="card" id="changes" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>11. Changes to Policy</h2>
        <p>
          We may update this Privacy Policy periodically. Updated versions will be posted on this page with the
          revised effective date.
        </p>
      </div>

      <div className="card" id="contact">
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>12. Contact</h2>
        <p>
          For privacy questions or requests, contact us at{' '}
          <a href="mailto:support@schoolpay.com.ng">support@schoolpay.com.ng</a>.
        </p>
      </div>
    </LegalShell>
  )
}
