// src/pages/Terms.jsx
import LegalShell from '../components/LegalShell'

const EFFECTIVE_DATE = 'March 24, 2026'

export default function Terms() {
  return (
    <LegalShell
      title="Terms of Service"
      subtitle="These Terms govern access to and use of the SchoolPay platform."
      effectiveDate={EFFECTIVE_DATE}
    >
      <div className="card" style={{ marginBottom: 18 }}>
        <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 8, letterSpacing: '0.08em', textTransform: 'uppercase' }}>
          Table of Contents
        </div>
        <div style={{ display: 'grid', gap: 6, fontSize: 13 }}>
          <a href="#introduction">1. Introduction</a>
          <a href="#service">2. Description of Service</a>
          <a href="#responsibilities">3. User Responsibilities</a>
          <a href="#data">4. Student & Parent Data</a>
          <a href="#payments">5. Payments</a>
          <a href="#messaging">6. Messaging Usage</a>
          <a href="#availability">7. Service Availability</a>
          <a href="#suspension">8. Account Suspension & Termination</a>
          <a href="#ip">9. Intellectual Property</a>
          <a href="#liability">10. Limitation of Liability</a>
          <a href="#indemnity">11. Indemnification</a>
          <a href="#changes">12. Modifications</a>
          <a href="#law">13. Governing Law</a>
          <a href="#contact">14. Contact</a>
        </div>
      </div>

      <div className="card" id="introduction" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>1. Introduction</h2>
        <p>
          Welcome to SchoolPay (“Platform”, “Service”, “we”, “us”, “our”). By accessing or using the
          Platform, you (“User”, “School”, “Administrator”) agree to be bound by these Terms of Service.
          If you do not agree, you may not use the Platform.
        </p>
      </div>

      <div className="card" id="service" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>2. Description of Service</h2>
        <p>SchoolPay provides a cloud-based platform that may include:</p>
        <ul style={{ marginTop: 8, paddingLeft: 18 }}>
          <li>School management tools</li>
          <li>Fee payment and invoicing systems</li>
          <li>Payment integrations with third-party providers</li>
          <li>Messaging services (SMS, WhatsApp, notifications)</li>
          <li>Reporting and financial records</li>
        </ul>
        <p style={{ marginTop: 8 }}>We may add, remove, or modify features at any time.</p>
      </div>

      <div className="card" id="responsibilities" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>3. User Responsibilities</h2>
        <p>You agree to:</p>
        <ul style={{ marginTop: 8, paddingLeft: 18 }}>
          <li>Provide accurate and truthful information</li>
          <li>Use the Platform in compliance with applicable laws</li>
          <li>Not misuse messaging features (spam, fraud, harassment)</li>
          <li>Protect login credentials and restrict unauthorized access</li>
        </ul>
        <p style={{ marginTop: 8 }}>
          You are responsible for all activities that occur under your account.
        </p>
      </div>

      <div className="card" id="data" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>4. Student & Parent Data</h2>
        <p>Schools using SchoolPay are responsible for ensuring that:</p>
        <ul style={{ marginTop: 8, paddingLeft: 18 }}>
          <li>Student and parent data are collected lawfully</li>
          <li>Proper consent is obtained from parents or guardians where required</li>
        </ul>
        <p style={{ marginTop: 8 }}>
          In data protection terms, the School acts as the Data Controller and SchoolPay acts as the Data Processor.
        </p>
      </div>

      <div className="card" id="payments" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>5. Payments</h2>
        <p>
          Payments processed through the Platform are handled by third-party providers such as Paystack or Flutterwave.
          SchoolPay does not store full card details and is not responsible for payment provider outages or failures.
        </p>
        <p style={{ marginTop: 8 }}>
          <strong>Refunds:</strong> Platform subscription fees are calculated after invoice generation, which means the
          Platform has already been used to create fee records. All subscription payments are therefore non-refundable.
          In the event of a verified billing error (for example, duplicate charges or an incorrect student count), a
          credit note will be applied to the next term’s invoice. No cash refunds are issued under any circumstance.
        </p>
      </div>

      <div className="card" id="messaging" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>6. Messaging Usage (SMS / WhatsApp)</h2>
        <p>Schools using messaging features agree:</p>
        <ul style={{ marginTop: 8, paddingLeft: 18 }}>
          <li>Not to send unsolicited messages</li>
          <li>Not to send abusive, fraudulent, or misleading content</li>
          <li>To obtain necessary consent before messaging parents or guardians</li>
        </ul>
        <p style={{ marginTop: 8 }}>
          We reserve the right to suspend messaging capabilities or restrict accounts that abuse messaging services.
        </p>
      </div>

      <div className="card" id="availability" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>7. Service Availability</h2>
        <p>
          We aim to maintain high system uptime. However, we do not guarantee uninterrupted service or error-free operation.
          SchoolPay is not liable for service interruptions caused by hosting outages, internet failures,
          third-party service disruptions, or force majeure events.
        </p>
      </div>

      <div className="card" id="suspension" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>8. Account Suspension & Termination</h2>
        <p>We may suspend or terminate accounts if:</p>
        <ul style={{ marginTop: 8, paddingLeft: 18 }}>
          <li>These Terms are violated</li>
          <li>Fraud or illegal activities are detected</li>
          <li>Required by law or regulatory authorities</li>
        </ul>
      </div>

      <div className="card" id="ip" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>9. Intellectual Property</h2>
        <p>
          All platform components including software code, interface design, branding, and documentation are the
          intellectual property of SchoolPay. Users may not copy, reverse engineer, redistribute, or resell any part
          of the Platform without permission.
        </p>
      </div>

      <div className="card" id="liability" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>10. Limitation of Liability</h2>
        <p>
          To the maximum extent permitted by Nigerian law, SchoolPay shall not be liable for financial loss,
          data loss, business interruption, or any indirect or consequential damages resulting from the use or
          inability to use the Platform.
        </p>
      </div>

      <div className="card" id="indemnity" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>11. Indemnification</h2>
        <p>
          You agree to indemnify and hold SchoolPay harmless from any claims, damages, or liabilities arising from
          your use of the Platform, violation of applicable laws, or violation of third-party rights.
        </p>
      </div>

      <div className="card" id="changes" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>12. Modifications</h2>
        <p>
          We may update these Terms periodically. Continued use of the Platform after updates constitutes acceptance
          of the new Terms.
        </p>
      </div>

      <div className="card" id="law" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>13. Governing Law</h2>
        <p>These Terms are governed by the laws of the Federal Republic of Nigeria.</p>
      </div>

      <div className="card" id="contact">
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>14. Contact</h2>
        <p>
          For questions regarding these Terms, contact us at{' '}
          <a href="mailto:support@schoolpay.com.ng">support@schoolpay.com.ng</a>.
        </p>
      </div>
    </LegalShell>
  )
}
