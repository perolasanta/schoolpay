// src/pages/RefundPolicy.jsx
import LegalShell from '../components/LegalShell'

const LAST_UPDATED = 'November 30, 2026'

export default function RefundPolicy() {
  return (
    <LegalShell
      title="SchoolPay Refund and Dispute Policy"
      subtitle="This Policy explains how school fee refunds and payment disputes are handled."
      effectiveDate={LAST_UPDATED}
      dateLabel="Last updated"
    >
      <div className="card" style={{ marginBottom: 18 }}>
        <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 8, letterSpacing: '0.08em', textTransform: 'uppercase' }}>
          Table of Contents
        </div>
        <div style={{ display: 'grid', gap: 6, fontSize: 13 }}>
          <a href="#responsible">1. Who is responsible.</a>
          <a href="#refunds">2. Refunds of school fees.</a>
          <a href="#duplicate">3. Duplicate or failed payments.</a>
          <a href="#corrections">4. Corrections.</a>
          <a href="#disputes">5. Disputes.</a>
          <a href="#subscription">6. Subscription fees.</a>
          <a href="#contact">7. Contact.</a>
        </div>
      </div>

      <div className="card" id="responsible" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>1. Who is responsible.</h2>
        <p>
          SchoolPay provides software that helps schools issue invoices and record fee payments. Each school is the
          merchant for the fees it collects. SchoolPay does not hold school fees or parents' funds. Payments are
          settled directly to the school's bank account.
        </p>
      </div>

      <div className="card" id="refunds" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>2. Refunds of school fees.</h2>
        <p>
          Refund requests for school fees (including overpayments and duplicate payments) must be made to the
          school's bursar. Each school decides refunds according to its own fee policy and is responsible for
          processing them. Approved refunds are returned to the original payer.
        </p>
      </div>

      <div className="card" id="duplicate" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>3. Duplicate or failed payments.</h2>
        <p>
          Each payment is matched to a unique reference, and duplicate transactions are rejected. If a parent is
          charged but the invoice does not update, the parent should contact the school with the payment reference,
          and the school may report it to SchoolPay for investigation. SchoolPay will investigate within 3 business
          days and help the school correct the record.
        </p>
      </div>

      <div className="card" id="corrections" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>4. Corrections.</h2>
        <p>
          Payments are never deleted. If an error occurs, the school can void it, and the void is recorded in an
          audit trail with the date and the staff member responsible.
        </p>
      </div>

      <div className="card" id="disputes" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>5. Disputes.</h2>
        <p>
          Disputes about fees owed or refunds are between the parent and the school. For payment disputes or
          chargebacks raised through the payment processor, the school will provide the transaction details, and
          SchoolPay will supply payment records and logs on request.
        </p>
      </div>

      <div className="card" id="subscription" style={{ marginBottom: 14 }}>
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>6. Subscription fees.</h2>
        <p>
          SchoolPay's subscription charges to schools are governed by the school's agreement with SchoolPay and are
          billed separately from school fees.
        </p>
      </div>

      <div className="card" id="contact">
        <h2 style={{ fontSize: 20, marginBottom: 8 }}>7. Contact.</h2>
        <p>
          <a href="mailto:support@schoolpay.com.ng">support@schoolpay.com.ng</a>/<a href="tel:+2348066644210">+2348066644210</a>
        </p>
      </div>
    </LegalShell>
  )
}
