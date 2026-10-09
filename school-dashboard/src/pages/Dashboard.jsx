// src/pages/Dashboard.jsx
import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { DollarSign, Users, AlertCircle, Clock, TrendingUp, ArrowRight, CheckCircle, XCircle, Phone, Sparkles } from 'lucide-react'
import { StatCard, Button, PageHeader, Modal, Input } from '../components/ui'
import api, { formatNaira, formatDate, methodLabel } from '../lib/api'
import toast from 'react-hot-toast'
import ClassBreakdown from '../components/ClassBreakdown'
import SmsBalanceWidget from '../components/SmsBalanceWidget'
import ReferralCard from '../components/ReferralCard'


export default function Dashboard() {
  const navigate = useNavigate()
  const [stats, setStats]         = useState(null)
  const [recent, setRecent]       = useState([])
  const [loading, setLoading]     = useState(true)
  const [subscription, setSubscription] = useState(null)
  const [school, setSchool] = useState(null)
  const [accountBlocked, setAccountBlocked] = useState(false)
  const [accountBlockMessage, setAccountBlockMessage] = useState('')
  const [demoModalOpen, setDemoModalOpen] = useState(false)
  const [demoPhone, setDemoPhone] = useState('')
  const [demoError, setDemoError] = useState('')
  const [demoSaving, setDemoSaving] = useState(false)

  // Load dashboard data — uses the v_student_fee_status view via internal endpoint
  useEffect(() => {
    const load = async () => {
      let blocked = false
      let blockedMessage = ''
      try {
        // Get active term invoices summary
        const [invoicesRes, paymentsRes, subRes] = await Promise.allSettled([
          api.get('/fees/invoices/summary'),
          api.get('/payments/recent?limit=8'),
          api.get('/subscriptions/current'),
        ])

        if (invoicesRes.status === 'fulfilled') {
          setStats(invoicesRes.value.data.data)
        } else {
          if (invoicesRes.reason?.response?.status === 402) {
            blocked = true
            blockedMessage = invoicesRes.reason?.response?.data?.detail || 'Your school account needs attention before dashboard data can load.'
          }
          setStats({
            total_invoiced: 0, total_collected: 0, total_outstanding: 0,
            paid_count: 0, partial_count: 0, unpaid_count: 0,
            collection_rate: 0, term_name: 'Current Term',
          })
        }

        if (paymentsRes.status === 'fulfilled') {
          setRecent(paymentsRes.value.data.data || [])
        } else {
          if (paymentsRes.reason?.response?.status === 402) {
            blocked = true
            blockedMessage = blockedMessage || paymentsRes.reason?.response?.data?.detail || 'Your school account needs attention before dashboard data can load.'
          }
          setRecent([])
        }

        if (subRes.status === 'fulfilled') {
          setSubscription(subRes.value.data?.data || null)
        } else {
          setSubscription(null)
        }
      } catch (_err) {
        setStats({
          total_invoiced: 0, total_collected: 0, total_outstanding: 0,
          paid_count: 0, partial_count: 0, unpaid_count: 0,
          collection_rate: 0, term_name: 'Current Term',
        })
        setRecent([])
        setSubscription(null)
      } finally {
        setAccountBlocked(blocked)
        setAccountBlockMessage(blockedMessage)
        setLoading(false)
      }
    }
    load()
  }, [])

  useEffect(() => {
    let mounted = true
    const loadSchool = async () => {
      try {
        const res = await api.get('/schools/current')
        if (!mounted) return
        const data = res?.data?.data || null
        setSchool(data)
        setDemoPhone(data?.demo_notification_phone || '')
      } catch (err) {
        if (err?.response?.status === 402) {
          setAccountBlocked(true)
          setAccountBlockMessage(prev => prev || err?.response?.data?.detail || 'Your school account needs attention before dashboard data can load.')
        }
        if (mounted) setSchool(null)
      }
    }
    loadSchool()
    return () => { mounted = false }
  }, [])

  const collectionRate = stats ? Math.round(stats.collection_rate || 0) : 0

  const subStatus = subscription?.status || 'unpaid'
  const isOverdue = accountBlocked || subStatus === 'overdue'
  const demoCap = school?.demo_sms_cap ?? 0
  const demoCount = school?.demo_sms_count ?? 0
  const demoRemaining = Math.max(0, demoCap - demoCount)
  const demoPhoneLabel = school?.demo_notification_phone
    ? (school.demo_notification_phone.startsWith('234') ? `+${school.demo_notification_phone}` : school.demo_notification_phone)
    : 'Not set'

  const saveDemoPhone = async () => {
    setDemoError('')
    if (!demoPhone || demoPhone.replace(/\D/g, '').length < 10) {
      setDemoError('Enter a valid phone number')
      return
    }
    try {
      setDemoSaving(true)
      const res = await api.patch('/schools/demo/notification-phone', { phone: demoPhone })
      const updated = res?.data?.data?.demo_notification_phone || demoPhone
      setSchool(prev => prev ? { ...prev, demo_notification_phone: updated } : prev)
      setDemoPhone(updated)
      toast.success('Demo phone updated')
      setDemoModalOpen(false)
    } catch (err) {
      const msg = err?.response?.data?.detail || 'Could not update demo phone'
      setDemoError(msg)
      toast.error(msg)
    } finally {
      setDemoSaving(false)
    }
  }

  return (
    <div className="animate-in">
      {school?.mode === 'demo' && (
        <div
          className="card"
          style={{
            marginBottom: 20,
            border: '1px solid rgba(250,204,21,0.25)',
            background: 'linear-gradient(120deg, rgba(250,204,21,0.08), rgba(30,41,59,0.75))',
            display: 'flex',
            flexWrap: 'wrap',
            gap: 16,
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <div style={{ display: 'flex', gap: 14, alignItems: 'flex-start' }}>
            <div style={{
              width: 42, height: 42, borderRadius: 12,
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              background: 'rgba(250,204,21,0.18)',
              border: '1px solid rgba(250,204,21,0.3)',
              color: 'var(--gold-400)',
              flexShrink: 0,
            }}>
              <Sparkles size={18} />
            </div>
            <div>
              <div style={{ fontSize: 12, letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--gold-400)', fontWeight: 600 }}>
                Demo Mode
              </div>
              <div style={{ fontSize: 16, fontFamily: 'var(--font-display)', marginTop: 4 }}>
                Send demo SMS to your phone
              </div>
              <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginTop: 4 }}>
                Current demo phone: <span style={{ color: 'var(--text-primary)', fontWeight: 600 }}>{demoPhoneLabel}</span>
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
            <div style={{
              padding: '6px 10px',
              borderRadius: 10,
              background: 'rgba(15,23,42,0.6)',
              border: '1px solid rgba(255,255,255,0.08)',
              fontSize: 12,
              color: 'var(--text-secondary)',
            }}>
              SMS remaining: <strong style={{ color: 'var(--gold-400)' }}>{demoRemaining}</strong> / {demoCap || 0}
            </div>
            <Button variant="secondary" onClick={() => setDemoModalOpen(true)}>
              <Phone size={14} /> Set demo phone
            </Button>
          </div>
        </div>
      )}
      {accountBlocked && (
        <div
          className="card"
          style={{
            marginBottom: 20,
            border: '1px solid rgba(239,68,68,0.35)',
            background: 'linear-gradient(120deg, rgba(239,68,68,0.12), rgba(30,41,59,0.78))',
            display: 'flex',
            gap: 14,
            alignItems: 'flex-start',
          }}
        >
          <div style={{
            width: 42, height: 42, borderRadius: 12,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            background: 'rgba(239,68,68,0.16)',
            border: '1px solid rgba(239,68,68,0.3)',
            color: 'var(--danger)',
            flexShrink: 0,
          }}>
            <AlertCircle size={18} />
          </div>
          <div style={{ flex: 1 }}>
            <div style={{ fontSize: 12, letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--danger)', fontWeight: 700 }}>
              Account Suspended
            </div>
            <div style={{ fontSize: 16, fontFamily: 'var(--font-display)', marginTop: 4 }}>
              Dashboard data is locked until the subscription is resolved.
            </div>
            <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginTop: 4 }}>
              {accountBlockMessage || 'Please pay your SchoolPay subscription to continue.'}
            </div>
          </div>
          <Button variant="danger" onClick={() => navigate('/subscriptions')}>
            Pay Now
          </Button>
        </div>
      )}
      <PageHeader
        title="Dashboard"
        subtitle={stats?.term_name ? `${stats.term_name} overview` : 'Current term overview'}
        action={
  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
    <SmsBalanceWidget compact />
    <button
      onClick={() => navigate('/subscriptions')}
      style={{
        display: 'inline-flex', alignItems: 'center', gap: 6,
        padding: '8px 12px', borderRadius: 10,
        border: `1px solid ${isOverdue ? 'rgba(239,68,68,0.5)' : 'rgba(34,197,94,0.35)'}`,
        background: isOverdue ? 'rgba(239,68,68,0.08)' : 'rgba(34,197,94,0.08)',
        color: isOverdue ? 'var(--danger)' : 'var(--success)',
        fontSize: 12, fontWeight: 600, cursor: 'pointer',
      }}
      title="View subscription"
    >
      {isOverdue ? <XCircle size={14} /> : <CheckCircle size={14} />}
      {accountBlocked ? 'Account Suspended' : isOverdue ? 'Payment Overdue (Pay Now)' : 'Subscription: Active'}
    </button>
    <Button onClick={() => navigate('/payments')}>
      Record Payment
    </Button>
  </div>
}
      />

      {demoModalOpen && (
        <Modal title="Demo SMS Phone" onClose={() => setDemoModalOpen(false)} width={520}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
              This number will receive all demo SMS notifications instead of guardian phone numbers.
            </div>
            <Input
              label="Demo Phone Number"
              placeholder="e.g. 0803 123 4567"
              value={demoPhone}
              onChange={e => setDemoPhone(e.target.value)}
              error={demoError}
            />
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
              <Button variant="ghost" onClick={() => setDemoModalOpen(false)}>Cancel</Button>
              <Button onClick={saveDemoPhone} loading={demoSaving}>Save Phone</Button>
            </div>
          </div>
        </Modal>
      )}

      {/* ── Stat Cards ── */}
      <div className="dashboard-stat-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 16, marginBottom: 28 }}>
        <StatCard
          label="Total Collected"
          value={loading ? '—' : formatNaira(stats?.total_collected)}
          sub={`of ${formatNaira(stats?.total_invoiced)} invoiced`}
          icon={DollarSign}
          color="var(--gold-500)"
        />
        <StatCard
          label="Outstanding"
          value={loading ? '—' : formatNaira(stats?.total_outstanding)}
          sub={`${stats?.unpaid_count + stats?.partial_count || 0} students`}
          icon={AlertCircle}
          color="var(--danger)"
        />
        <StatCard
          label="Fully Paid"
          value={loading ? '—' : (stats?.paid_count || 0)}
          sub="students cleared"
          icon={Users}
          color="var(--success)"
        />
        <StatCard
          label="Collection Rate"
          value={loading ? '—' : `${collectionRate}%`}
          sub="this term"
          icon={TrendingUp}
          color={collectionRate >= 70 ? 'var(--success)' : 'var(--warning)'}
        />
        <SmsBalanceWidget />   {/* full card, no prop needed */}
        <ReferralCard compact />
      </div>

      {/* ── Collection Progress Bar ── */}
      {!loading && stats && (
        <div className="card" style={{ marginBottom: 28 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 12 }}>
            <span style={{ fontSize: 13, fontWeight: 500 }}>Fee Collection Progress</span>
            <span style={{ fontSize: 13, color: 'var(--gold-400)', fontWeight: 600 }}>{collectionRate}%</span>
          </div>
          <div style={{ background: 'var(--navy-800)', borderRadius: 4, height: 8, overflow: 'hidden' }}>
            <div style={{
              width: `${Math.min(collectionRate, 100)}%`,
              height: '100%',
              background: 'linear-gradient(90deg, var(--gold-600), var(--gold-400))',
              borderRadius: 4,
              transition: 'width 0.8s ease',
            }} />
          </div>
          <div style={{ display: 'flex', gap: 24, marginTop: 14 }}>
            {[
              { label: 'Paid', count: stats.paid_count, color: 'var(--success)' },
              { label: 'Partial', count: stats.partial_count, color: 'var(--warning)' },
              { label: 'Unpaid', count: stats.unpaid_count, color: 'var(--danger)' },
            ].map(({ label, count, color }) => (
              <div key={label} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <div style={{ width: 8, height: 8, borderRadius: '50%', background: color }} />
                <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>{label}: </span>
                <span style={{ fontSize: 12, fontWeight: 600, color }}>{count}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ── Quick Actions ── */}
      <div className="dashboard-stat-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 12, marginBottom: 28 }}>
        {[
          { label: 'View Debtors', sub: 'See who owes fees', to: '/debtors', color: 'var(--danger)' },
          { label: 'Pending Approvals', sub: 'Review bank transfers', to: '/approvals', color: 'var(--info)' },
          { label: 'Generate Invoices', sub: 'Bill students for term', to: '/invoices', color: 'var(--gold-500)' },
          { label: 'Student List', sub: 'View all students', to: '/students', color: 'var(--success)' },
        ].map(({ label, sub, to, color }) => (
          <button
            key={to}
            onClick={() => navigate(to)}
            style={{
              background: 'var(--navy-900)',
              border: '1px solid var(--border)',
              borderRadius: 'var(--radius-md)',
              padding: '16px',
              cursor: 'pointer',
              textAlign: 'left',
              transition: 'all 0.15s',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              color: 'inherit',
            }}
            onMouseEnter={e => { e.currentTarget.style.background = 'var(--navy-800)'; e.currentTarget.style.borderColor = color + '40' }}
            onMouseLeave={e => { e.currentTarget.style.background = 'var(--navy-900)'; e.currentTarget.style.borderColor = 'var(--border)' }}
          >
            <div>
              <div style={{ fontSize: 14, fontWeight: 500, color: 'var(--text-primary)', marginBottom: 3 }}>{label}</div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{sub}</div>
            </div>
            <ArrowRight size={16} style={{ color: 'var(--text-muted)' }} />
          </button>
        ))}
      </div>
      <ClassBreakdown classes={stats?.by_class} loading={loading} />

      {/* ── Recent Payments ── */}
      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 20 }}>
          <h3 style={{ fontSize: 16 }}>Recent Payments</h3>
          <button onClick={() => navigate('/payments')} style={{ background: 'none', border: 'none', color: 'var(--gold-400)', fontSize: 13, cursor: 'pointer' }}>
            View all →
          </button>
        </div>

        {loading ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {[...Array(4)].map((_, i) => (
              <div key={i} className="skeleton" style={{ height: 44, borderRadius: 8 }} />
            ))}
          </div>
        ) : recent.length === 0 ? (
          <p style={{ color: 'var(--text-muted)', fontSize: 14, textAlign: 'center', padding: '24px 0' }}>
            No payments recorded yet this term.
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Student</th>
                  <th>Amount</th>
                  <th>Method</th>
                  <th>Receipt</th>
                  <th>Date</th>
                </tr>
              </thead>
              <tbody>
                {recent.map(p => (
                  <tr key={p.id}>
                    <td style={{ fontWeight: 500 }}>{p.student_name || '—'}</td>
                    <td style={{ color: 'var(--gold-400)', fontWeight: 600 }}>{formatNaira(p.amount)}</td>
                    <td><span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{methodLabel(p.payment_method)}</span></td>
                    <td style={{ fontFamily: 'monospace', fontSize: 12, color: 'var(--text-muted)' }}>{p.receipt_number || '—'}</td>
                    <td style={{ fontSize: 12, color: 'var(--text-muted)' }}>{formatDate(p.payment_date)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
