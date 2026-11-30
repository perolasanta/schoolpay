// src/components/LegalShell.jsx
import { Link } from 'react-router-dom'

export default function LegalShell({ title, subtitle, effectiveDate, dateLabel = 'Effective Date', children }) {
  return (
    <div className="legal-page" style={{ minHeight: '100vh', background: 'var(--bg-base)' }}>
      <header style={{
        borderBottom: '1px solid var(--border)',
        background: 'var(--navy-900)',
      }}>
        <div style={{
          maxWidth: 980,
          margin: '0 auto',
          padding: '18px 24px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 16,
        }}>
          <Link to="/" style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <div style={{
              width: 34,
              height: 34,
              background: 'linear-gradient(135deg, var(--gold-500), var(--gold-400))',
              borderRadius: 8,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontFamily: 'var(--font-display)',
              fontWeight: 700,
              fontSize: 16,
              color: 'var(--navy-950)',
            }}>
              S
            </div>
            <div>
              <div style={{ fontFamily: 'var(--font-display)', fontSize: 16, fontWeight: 600 }}>SchoolPay</div>
              <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: -2 }}>Legal</div>
            </div>
          </Link>
          <nav style={{ display: 'flex', gap: 14, fontSize: 12 }}>
            <Link to="/terms">Terms</Link>
            <Link to="/privacy">Privacy</Link>
            <Link to="/refund-policy">Refund Policy</Link>
            <Link to="/login" style={{ color: 'var(--text-secondary)' }}>Back to Login</Link>
          </nav>
        </div>
      </header>

      <main style={{ maxWidth: 980, margin: '0 auto', padding: '28px 24px 60px' }}>
        <div className="card" style={{ marginBottom: 18 }}>
          <div style={{ fontSize: 11, color: 'var(--text-muted)', letterSpacing: '0.12em', textTransform: 'uppercase' }}>
            SchoolPay Legal
          </div>
          <h1 style={{ fontSize: 28, marginTop: 6 }}>{title}</h1>
          <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginTop: 6 }}>{subtitle}</div>
          <div style={{ marginTop: 12, display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <span className="badge badge-pending">{dateLabel}: {effectiveDate}</span>
            <span className="badge" style={{
              background: 'rgba(212,168,67,0.12)',
              color: 'var(--gold-400)',
              border: '1px solid rgba(212,168,67,0.2)',
            }}>
              Nigeria
            </span>
          </div>
        </div>

        {children}
      </main>
    </div>
  )
}
