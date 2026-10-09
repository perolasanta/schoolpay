// src/pages/DailyCollection.jsx
//
// Bursar end-of-day report.
// Mirrors Debtors.jsx patterns exactly:
//   - api.get(...)
//   - formatNaira
//   - PageHeader, Spinner, EmptyState from ../components/ui
//   - var(--...) CSS variables for theming

import { useState, useEffect } from 'react'
import { Calendar, TrendingUp, RefreshCw } from 'lucide-react'
import { PageHeader, Spinner, EmptyState, CardGridSkeleton, TableSkeleton } from '../components/ui'
import api, { formatNaira } from '../lib/api'

// ── helpers ───────────────────────────────────────────────────
const METHOD_LABEL = {
  paystack:      'Paystack',
  cash:          'Cash',
  bank_transfer: 'Bank Transfer',
}
const METHOD_COLOR = {
  paystack:      'var(--success)',
  cash:          '#F59E0B',
  bank_transfer: '#6366F1',
}
const fmtDate = (iso) =>
  new Date(iso).toLocaleDateString('en-NG', { weekday: 'short', day: 'numeric', month: 'short' })

// ── Summary card ──────────────────────────────────────────────
function SummaryCard({ label, amount, color }) {
  return (
    <div style={{
      background: 'var(--navy-800)',
      border: `1px solid ${color}44`,
      borderRadius: 'var(--radius-lg)',
      padding: '18px 22px',
      flex: 1,
      minWidth: 160,
    }}>
      <div style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 8 }}>
        {label}
      </div>
      <div style={{ fontSize: 22, fontWeight: 700, color, fontFamily: 'var(--font-display)', letterSpacing: '-0.02em' }}>
        {formatNaira(amount)}
      </div>
    </div>
  )
}

// ── Main page ─────────────────────────────────────────────────
export default function DailyCollection() {
  const [data, setData]       = useState(null)
  const [loading, setLoading] = useState(true)
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo]     = useState('')

  const load = (from, to) => {
    setLoading(true)
    const params = new URLSearchParams()
    if (from) params.set('date_from', from)
    if (to)   params.set('date_to',   to)
    api.get(`/reports/daily?${params}`)
      .then(res => setData(res.data.data))
      .catch(() => setData(null))
      .finally(() => setLoading(false))
  }

  // Initial load — no params → backend defaults to current week
  useEffect(() => { load('', '') }, [])

  const handleFilter = () => load(dateFrom, dateTo)
  const handleReset  = () => { setDateFrom(''); setDateTo(''); load('', '') }

  // Group rows by date for the grouped display
  const byDate = (data?.rows || []).reduce((acc, r) => {
    const d = r.collection_date
    if (!acc[d]) acc[d] = { date: d, rows: [], total: 0 }
    acc[d].rows.push(r)
    acc[d].total += r.total_amount
    return acc
  }, {})
  const days = Object.values(byDate).sort((a, b) => b.date.localeCompare(a.date))
  const maxTotal = Math.max(...days.map(d => d.total), 1)

  return (
    <div className="animate-in">
      <PageHeader
        title="Daily Collection"
        subtitle="Cash, Paystack and bank transfer receipts by day"
        action={
          <button onClick={() => load('', '')}
            style={{ display: 'flex', alignItems: 'center', gap: 6, background: 'none', border: '1px solid var(--border)', borderRadius: 'var(--radius-sm)', padding: '7px 14px', color: 'var(--text-secondary)', cursor: 'pointer', fontSize: 13 }}>
            <RefreshCw size={13} /> Refresh
          </button>
        }
      />

      {/* Date range filter */}
      <div className="filter-toolbar" style={{ display: 'flex', gap: 10, marginBottom: 24, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          <label style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.06em' }}>From</label>
          <input type="date" value={dateFrom} onChange={e => setDateFrom(e.target.value)}
            style={{ background: 'var(--navy-800)', border: '1px solid var(--border)', borderRadius: 'var(--radius-sm)', padding: '8px 12px', color: 'var(--text-primary)', fontSize: 13, outline: 'none' }} />
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          <label style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.06em' }}>To</label>
          <input type="date" value={dateTo} onChange={e => setDateTo(e.target.value)}
            style={{ background: 'var(--navy-800)', border: '1px solid var(--border)', borderRadius: 'var(--radius-sm)', padding: '8px 12px', color: 'var(--text-primary)', fontSize: 13, outline: 'none' }} />
        </div>
        <button onClick={handleFilter}
          style={{ padding: '8px 18px', background: 'var(--gold-600)', border: 'none', borderRadius: 'var(--radius-sm)', color: '#fff', fontWeight: 600, cursor: 'pointer', fontSize: 13, alignSelf: 'flex-end' }}>
          Apply
        </button>
        {(dateFrom || dateTo) && (
          <button onClick={handleReset}
            style={{ padding: '8px 14px', background: 'none', border: '1px solid var(--border)', borderRadius: 'var(--radius-sm)', color: 'var(--text-muted)', cursor: 'pointer', fontSize: 13, alignSelf: 'flex-end' }}>
            Reset
          </button>
        )}
      </div>

      {loading ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <CardGridSkeleton cards={3} />
          <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
            <TableSkeleton columns={4} rows={6} />
          </div>
        </div>
      ) : !data ? (
        <EmptyState icon="📅" title="No data" description="Could not load collection data." />
      ) : (
        <>
          {/* Summary cards */}
          <div style={{ display: 'flex', gap: 14, marginBottom: 28, flexWrap: 'wrap' }}>
            <SummaryCard label="Today"      amount={data.today_total}     color="var(--success)" />
            <SummaryCard label="Yesterday"  amount={data.yesterday_total} color="#6366F1" />
            <SummaryCard label="This Week"  amount={data.this_week_total} color="#F59E0B" />
          </div>

          {/* Daily breakdown */}
          {days.length === 0 ? (
            <EmptyState icon="📭" title="No payments in range" description="No successful payments recorded for this date range." />
          ) : (
            <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
              <div style={{ padding: '14px 20px', borderBottom: '1px solid var(--border)', display: 'flex', alignItems: 'center', gap: 8 }}>
                <Calendar size={15} style={{ color: 'var(--text-muted)' }} />
                <span style={{ fontSize: 13, color: 'var(--text-secondary)', fontWeight: 500 }}>
                  {fmtDate(data.date_from)} — {fmtDate(data.date_to)}
                </span>
              </div>

              {days.map((day, idx) => (
                <div key={day.date} style={{
                  padding: '16px 20px',
                  borderBottom: idx < days.length - 1 ? '1px solid var(--border)' : 'none',
                }}>
                  {/* Date row */}
                  <div className="daily-collection-day-summary" style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 10 }}>
                    <span style={{ fontWeight: 600, color: 'var(--text-primary)', fontSize: 14, minWidth: 110 }}>
                      {fmtDate(day.date)}
                    </span>

                    {/* Progress bar */}
                    <div style={{ flex: 1, height: 7, background: 'var(--border)', borderRadius: 4, overflow: 'hidden' }}>
                      <div style={{
                        height: '100%',
                        width: `${(day.total / maxTotal) * 100}%`,
                        background: 'linear-gradient(90deg, var(--success), #6366F1)',
                        borderRadius: 4,
                        transition: 'width 0.5s ease',
                      }} />
                    </div>

                    <span style={{ fontWeight: 700, color: 'var(--text-primary)', minWidth: 120, textAlign: 'right', fontFamily: 'var(--font-display)' }}>
                      {formatNaira(day.total)}
                    </span>
                  </div>

                  {/* Method pills */}
                  <div style={{ display: 'flex', gap: 16, paddingLeft: 122, flexWrap: 'wrap' }}>
                    {day.rows.map(r => (
                      <div key={r.payment_method} style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12 }}>
                        <div style={{ width: 6, height: 6, borderRadius: '50%', background: METHOD_COLOR[r.payment_method] || 'var(--text-muted)', flexShrink: 0 }} />
                        <span style={{ color: 'var(--text-secondary)' }}>
                          {METHOD_LABEL[r.payment_method] || r.payment_method}
                        </span>
                        <span style={{ color: 'var(--text-muted)' }}>·</span>
                        <span style={{ color: 'var(--text-muted)' }}>{r.transaction_count} txn</span>
                        <span style={{ color: 'var(--text-muted)' }}>·</span>
                        <span style={{ color: METHOD_COLOR[r.payment_method] || 'var(--text-primary)', fontWeight: 600 }}>
                          {formatNaira(r.total_amount)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              ))}

              {/* Footer total */}
              <div style={{ padding: '14px 20px', background: 'rgba(255,255,255,0.02)', borderTop: '1px solid var(--border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>
                  {data.rows.reduce((s, r) => s + r.transaction_count, 0)} total transactions
                </span>
                <span style={{ fontWeight: 700, color: 'var(--text-primary)', fontFamily: 'var(--font-display)', fontSize: 16 }}>
                  {formatNaira(days.reduce((s, d) => s + d.total, 0))}
                </span>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
