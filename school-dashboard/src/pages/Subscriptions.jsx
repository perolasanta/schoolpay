// src/pages/Subscriptions.jsx
import { useEffect, useState } from 'react'
import { Download, CreditCard } from 'lucide-react'
import api from '../lib/api'
import SmsBalanceWidget from '../components/SmsBalanceWidget'
import { PageHeader, Spinner, Button, Modal, CardGridSkeleton } from '../components/ui'

const fmt = (n) => '₦' + Number(n || 0).toLocaleString('en-NG', { minimumFractionDigits: 2 })

const planLabel = (tier) => {
  if (!tier) return 'Plan'
  const t = tier.toLowerCase()
  if (t.includes('starter')) return 'Starter (1–200 Students)'
  if (t.includes('growth')) return 'Growth (201–500 Students)'
  if (t.includes('scale') || t.includes('enterprise')) return 'Platinum (500+ Students)'
  return tier
}

export default function Subscriptions() {
  const [sub, setSub] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [bank, setBank] = useState(null)
  const [showPay, setShowPay] = useState(false)
  const [copied, setCopied] = useState(false)
  const [bankLoading, setBankLoading] = useState(false)
  const [tosAccepted, setTosAccepted] = useState(false)
  const [tosSaving, setTosSaving] = useState(false)
  const [tosError, setTosError] = useState('')

  const TOS_VERSION = '2026-03-24'

  useEffect(() => {
    api.get('/subscriptions/current')
      .then(res => setSub(res.data?.data || null))
      .catch(() => setError('Could not load subscription.'))
      .finally(() => setLoading(false))
  }, [])

  const fetchBankDetails = async () => {
    setBankLoading(true)
    try {
      const res = await api.get('/subscriptions/bank-details')
      setBank(res.data?.data || {})
    } catch {
      setBank({})
    } finally {
      setBankLoading(false)
    }
  }

  useEffect(() => {
    fetchBankDetails()
  }, [])


  const downloadInvoice = async () => {
    if (!sub?.id) return
    const res = await api.get(`/subscriptions/${sub.id}/invoice`, { responseType: 'blob' })
    const blob = new Blob([res.data], { type: 'application/pdf' })
    const url = window.URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `schoolpay-subscription-${sub.id}.pdf`
    document.body.appendChild(a)
    a.click()
    a.remove()
    window.URL.revokeObjectURL(url)
  }

  const copyText = (text) => {
    if (!text) return
    navigator.clipboard.writeText(text)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }

  const handleTermsToggle = async (nextChecked) => {
    if (!nextChecked) {
      setTosAccepted(false)
      setTosError('')
      return
    }
    setTosSaving(true)
    setTosError('')
    try {
      await api.post('/schools/accept-terms', { tos_version: TOS_VERSION })
      setTosAccepted(true)
    } catch {
      setTosAccepted(false)
      setTosError('Could not record acceptance. Please try again.')
    } finally {
      setTosSaving(false)
    }
  }


  return (
    <div className="animate-in">
      <PageHeader title="Subscription" subtitle="Your SchoolPay platform subscription" />

      {loading ? (
        <CardGridSkeleton cards={2} />
      ) : error ? (
        <div className="card" style={{ color: 'var(--danger)' }}>{error}</div>
      ) : !sub ? (
        <div className="card">No subscription found.</div>
      ) : (
        <div className="subscription-layout" style={{ display: 'grid', gridTemplateColumns: '1fr 320px', gap: 16 }}>
          <div className="card">
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 18 }}>
              <div style={{
                width: 36, height: 36, borderRadius: 8,
                background: 'rgba(212,168,67,0.15)', display: 'flex',
                alignItems: 'center', justifyContent: 'center',
              }}>
                <CreditCard size={18} style={{ color: 'var(--gold-400)' }} />
              </div>
              <div>
                <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>Plan</div>
                <div style={{ fontSize: 16, fontWeight: 700 }}>{planLabel(sub.tier_label)}</div>
              </div>
            </div>

            <div className="responsive-form-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14, marginBottom: 16 }}>
              <div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 4 }}>Status</div>
                <div style={{ fontWeight: 700, color: sub.status === 'paid' ? 'var(--success)' : 'var(--warning)' }}>
                  {sub.status || 'unpaid'}
                </div>
              </div>
              <div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 4 }}>Amount Due</div>
                <div style={{ fontWeight: 700 }}>{fmt(sub.amount_due || sub.total_amount)}</div>
              </div>
              <div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 4 }}>Due Date</div>
                <div style={{ fontWeight: 600 }}>{sub.due_date ? new Date(sub.due_date).toLocaleDateString('en-NG') : '—'}</div>
              </div>
              <div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 4 }}>Students</div>
                <div style={{ fontWeight: 600 }}>{sub.student_count || '—'}</div>
              </div>
            </div>

            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
              <Button variant="primary" onClick={downloadInvoice} style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                <Download size={14} /> Download Invoice
              </Button>
              {sub.status === 'overdue' && (
                <Button variant="danger" onClick={() => { setShowPay(true); if (!bank) fetchBankDetails() }} style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                  Pay Now
                </Button>
              )}
            </div>
            {sub.status === 'overdue' && (
              <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 8 }}>
                Use the bank details on the invoice to complete payment.
              </div>
            )}
          </div>

          <div>
            <SmsBalanceWidget />
          </div>
        </div>
      )}

      {showPay && (
        <Modal title="Pay Subscription" onClose={() => setShowPay(false)} width={520}>
          <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 12 }}>
            Use the bank details below to pay your SchoolPay subscription. You can also download the invoice.
          </div>
          <div style={{
            background: 'var(--navy-800)',
            border: '1px solid var(--border)',
            borderRadius: 'var(--radius-md)',
            padding: '12px 14px',
            marginBottom: 16,
          }}>
            {bankLoading ? (
              <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Loading bank details…</div>
            ) : (
              <>
                <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 6 }}>Bank</div>
                <div style={{ fontWeight: 600 }}>{bank?.bank_name || 'Not configured'}</div>
                <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 10 }}>Account Name</div>
                <div style={{ fontWeight: 600 }}>{bank?.bank_account_name || 'Not configured'}</div>
                <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 10 }}>Account Number</div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <div style={{ fontWeight: 700, fontFamily: 'monospace' }}>{bank?.bank_account_number || 'Not configured'}</div>
                  <Button variant="ghost" onClick={() => copyText(bank?.bank_account_number)} disabled={!tosAccepted || tosSaving}>
                    {copied ? 'Copied' : 'Copy'}
                  </Button>
                </div>
              </>
            )}
          </div>
          {bank?.paystack_payment_link && (
            <div style={{ marginBottom: 16 }}>
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 6 }}>Paystack</div>
              <a
                href={bank.paystack_payment_link}
                target="_blank"
                rel="noreferrer"
                style={{
                  color: 'var(--gold-400)',
                  fontSize: 13,
                  opacity: tosAccepted ? 1 : 0.5,
                  pointerEvents: tosAccepted ? 'auto' : 'none',
                }}
              >
                Pay via Paystack
              </a>
            </div>
          )}
          <div style={{
            border: '1px dashed rgba(212,168,67,0.35)',
            borderRadius: 'var(--radius-md)',
            padding: '10px 12px',
            marginBottom: 12,
            background: 'rgba(212,168,67,0.06)',
          }}>
            <label style={{ display: 'flex', gap: 10, alignItems: 'flex-start', fontSize: 12, color: 'var(--text-secondary)' }}>
              <input
                type="checkbox"
                checked={tosAccepted}
                onChange={(e) => handleTermsToggle(e.target.checked)}
                disabled={tosSaving}
                style={{ marginTop: 3 }}
              />
              <span>
                I agree to SchoolPay’s <a href="/terms" target="_blank" rel="noreferrer">Terms of Service</a>,{' '}
                <a href="/privacy" target="_blank" rel="noreferrer">Privacy Policy</a> and{' '}
                <a href="/refund-policy" target="_blank" rel="noreferrer">Refund Policy</a>.
                {tosSaving && <span style={{ marginLeft: 6, color: 'var(--text-muted)' }}>Saving…</span>}
              </span>
            </label>
            {tosError && (
              <div style={{ marginTop: 6, fontSize: 11, color: 'var(--danger)' }}>{tosError}</div>
            )}
            {!tosAccepted && !tosSaving && (
              <div style={{ marginTop: 6, fontSize: 11, color: 'var(--text-muted)' }}>
                Please accept to enable payment actions.
              </div>
            )}
          </div>
          <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
            <Button variant="ghost" onClick={() => setShowPay(false)}>Close</Button>
            <Button variant="primary" onClick={downloadInvoice}>
              <Download size={14} /> Download Invoice
            </Button>
          </div>
        </Modal>
      )}
    </div>
  )
}
