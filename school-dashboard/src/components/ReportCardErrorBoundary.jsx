// src/components/ReportCardErrorBoundary.jsx
// Friendly fallback for report-card pages. The real error is logged to the
// console only; users never see a stack trace or a raw error code.

import { Component } from 'react'
import { AlertCircle, RefreshCw } from 'lucide-react'

export default class ReportCardErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { failed: false }
  }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error, info) {
    console.error('Report card page error:', error, info)
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div className="card" style={{ maxWidth: 560, margin: '48px auto', padding: 28, textAlign: 'center' }}>
        <AlertCircle size={28} style={{ color: '#f87171', marginBottom: 12 }} />
        <h2 style={{ fontFamily: 'var(--font-display)', fontSize: 20, margin: '0 0 8px' }}>
          This page could not be opened
        </h2>
        <p style={{ color: 'var(--text-secondary)', fontSize: 14, margin: '0 0 18px', overflowWrap: 'anywhere' }}>
          Something went wrong while loading this page. Your saved work is safe.
          Reload the page and try again; if it keeps happening, contact your school administrator.
        </p>
        <button
          type="button"
          onClick={() => window.location.reload()}
          style={{
            display: 'inline-flex', alignItems: 'center', gap: 8,
            padding: '10px 16px', fontSize: 14, fontWeight: 600, borderRadius: 'var(--radius-sm)',
            border: 'none', cursor: 'pointer',
            background: 'var(--gold-500)', color: 'var(--navy-950)',
          }}
        >
          <RefreshCw size={15} /> Reload page
        </button>
      </div>
    )
  }
}
