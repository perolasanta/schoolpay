// src/components/ClassBreakdown.jsx
//
// Drop this into your existing dashboard page.
// It reads from the upgraded /fees/invoices/summary response
// which now returns a `by_class` array.
//
// Usage in your Dashboard.jsx:
//   import ClassBreakdown from '../components/ClassBreakdown'
//   ...
//   <ClassBreakdown classes={summaryData.by_class} loading={loading} />

import { formatNaira } from '../lib/api'

function CollectionBar({ rate }) {
  const color = rate >= 80 ? 'var(--success)' : rate >= 50 ? '#F59E0B' : 'var(--danger)'
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <div style={{ flex: 1, height: 6, background: 'var(--border)', borderRadius: 3, overflow: 'hidden' }}>
        <div style={{ height: '100%', width: `${rate}%`, background: color, borderRadius: 3, transition: 'width 0.5s ease' }} />
      </div>
      <span style={{ fontSize: 12, fontWeight: 700, color, minWidth: 38, textAlign: 'right' }}>
        {rate}%
      </span>
    </div>
  )
}

export default function ClassBreakdown({ classes = [], loading = false }) {
  if (loading) return null
  if (!classes || classes.length === 0) return null

  return (
    <div className="card" style={{ padding: 0, overflow: 'hidden', marginTop: 24 }}>
      <div style={{ padding: '14px 20px', borderBottom: '1px solid var(--border)' }}>
        <span style={{ fontWeight: 600, fontSize: 14, color: 'var(--text-primary)' }}>
          Collection by Class
        </span>
        <span style={{ fontSize: 12, color: 'var(--text-muted)', marginLeft: 10 }}>
          {classes.length} classes
        </span>
      </div>

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Class</th>
              <th style={{ textAlign: 'center' }}>Students</th>
              <th style={{ textAlign: 'center' }}>Paid</th>
              <th style={{ textAlign: 'center' }}>Partial</th>
              <th style={{ textAlign: 'center' }}>Unpaid</th>
              <th style={{ textAlign: 'right' }}>Outstanding</th>
              <th style={{ minWidth: 160 }}>Collection Rate</th>
            </tr>
          </thead>
          <tbody>
            {classes.map((c) => (
              <tr key={c.class_id || c.class_name}>
                <td style={{ fontWeight: 600 }}>{c.class_name || '—'}</td>
                <td style={{ textAlign: 'center', color: 'var(--text-secondary)' }}>{c.total_students}</td>
                <td style={{ textAlign: 'center', color: 'var(--success)', fontWeight: 600 }}>{c.fully_paid}</td>
                <td style={{ textAlign: 'center', color: '#F59E0B' }}>{c.partial_paid}</td>
                <td style={{ textAlign: 'center', color: 'var(--danger)' }}>{c.not_paid}</td>
                <td style={{ textAlign: 'right', color: 'var(--danger)', fontWeight: 600 }}>
                  {formatNaira(c.total_outstanding)}
                </td>
                <td><CollectionBar rate={c.collection_rate} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
