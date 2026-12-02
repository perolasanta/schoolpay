// src/pages/PayPage.jsx
// PUBLIC PAGE — No login required.
// Parent opens: schoolpay.com.ng/pay/{token}

import { useState, useEffect, useRef } from 'react'
import { useParams } from 'react-router-dom'
import {
  CheckCircle, XCircle, Upload, CreditCard,
  Building2, Download, Loader, Clock,
} from 'lucide-react'
import { Button, Input, Spinner, Skeleton } from '../components/ui'
import axios from 'axios'
import toast from 'react-hot-toast'

const configuredApiUrl = import.meta.env.VITE_API_URL?.replace(/\/+$/, '')
const apiBaseUrl = configuredApiUrl
  ? configuredApiUrl.endsWith('/api/v1')
    ? configuredApiUrl
    : `${configuredApiUrl}/api/v1`
  : '/api/v1'

const pubApi = axios.create({ baseURL: apiBaseUrl })
const formatNaira = (n) => '₦' + Number(n || 0).toLocaleString('en-NG', { minimumFractionDigits: 2 })

const PAYSTACK_PERCENTAGE = 0.015
const PAYSTACK_FLAT_FEE = 100
const PAYSTACK_FEE_CAP = 2000
const calcPaystackCharge = (amount) => {
  const amt = Number(amount) || 0
  if (amt <= 0) return { convenienceFee: 0, totalCharged: 0 }
  const grossedUp = (amt + PAYSTACK_FLAT_FEE) / (1 - PAYSTACK_PERCENTAGE)
  const rawFee = grossedUp - amt
  const convenienceFee = Math.round(Math.min(rawFee, PAYSTACK_FEE_CAP))
  return { convenienceFee, totalCharged: amt + convenienceFee }
}

// ─────────────────────────────────────────────────────────────
// MAIN COMPONENT
// ─────────────────────────────────────────────────────────────
export default function PayPage() {
  const { token } = useParams()
  const [invoice, setInvoice]   = useState(null)
  const [loading, setLoading]   = useState(true)
  const [error, setError]       = useState('')
  const [mode, setMode]         = useState(null)   // 'paystack' | 'transfer'
  const [screen, setScreen]     = useState('main') // 'main' | 'processing' | 'success' | 'failed'
  const [receipt, setReceipt]   = useState(null)
  const pollRef = useRef(null)
  const [lastRef, setLastRef] = useState(null)   // to detect if we just returned from Paystack redirect

  // Load invoice on mount
  useEffect(() => {
    pubApi.get(`/pay/${token}`)
      .then(res => {
        setInvoice(res.data)
        const onlineAvailable = Boolean(
          res.data?.online_payments_available ?? res.data?.can_pay_online
        )
        // If online checkout is off, open the transfer proof form straight
        // away so parents only see the available option.
        if (
          !onlineAvailable &&
          Number(res.data?.balance || 0) > 0 &&
          res.data?.status !== 'paid'
        ) {
          setMode('transfer')
        }
      })
      .catch(() => setError('This payment link is invalid or has expired.'))
      .finally(() => setLoading(false))
  }, [token])

  // On mount — detect if Paystack just redirected back (has ?reference= or ?trxref=)
 useEffect(() => {
  const params = new URLSearchParams(window.location.search)
  const ref    = params.get('reference') || params.get('trxref') || params.get('ref')
  if (!ref) return
  setLastRef(ref)   // save before wiping
  window.history.replaceState({}, '', window.location.pathname)
  setScreen('processing')
  startPolling(ref)
}, [token])

  // Cleanup on unmount
  useEffect(() => () => clearPolling(), [])

  const clearPolling = () => {
    if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null }
  }

  const startPolling = (ref) => {
  clearPolling()
  let attempts = 0
  const maxAttempts = 40  // 2 minutes total

  const check = async () => {
    attempts++
    try {
      const res = await pubApi.get(`/pay/${token}/status?reference=${ref}`)
      const { payment, invoice_status } = res.data

      if (payment?.status === 'success' || invoice_status === 'paid') {
        clearPolling()
        setReceipt(payment)
        setScreen('success')
        pubApi.get(`/pay/${token}`).then(r => setInvoice(r.data)).catch(() => {})
        return
      }
      // Only give up after max attempts — never give up on network errors
      if (attempts >= maxAttempts) {
        clearPolling()
        setScreen('failed')
      }
    } catch {
      // Network error — keep trying, don't increment failure count
      // Only stop if we've hit the absolute maximum
      if (attempts >= maxAttempts) {
        clearPolling()
        setScreen('failed')
      }
    }
  }

  check()
  pollRef.current = setInterval(check, 3000)
}

  // ── Render states ──
  if (loading) return (
    <Shell>
      <div style={{ width: '100%', maxWidth: 520, display: 'flex', flexDirection: 'column', gap: 12, padding: 24 }}>
        <div className="card" style={{ padding: 20 }}>
          <Skeleton width={140} height={14} style={{ marginBottom: 10 }} />
          <Skeleton width={220} height={20} style={{ marginBottom: 12 }} />
          <Skeleton width="100%" height={12} style={{ marginBottom: 8 }} />
          <Skeleton width="85%" height={12} style={{ marginBottom: 18 }} />
          <Skeleton width={160} height={32} />
        </div>
      </div>
    </Shell>
  )

  if (error) return (
    <Shell>
      <div style={{ padding: 40, textAlign: 'center' }}>
        <XCircle size={52} style={{ color: 'var(--danger)', margin: '0 auto 16px', display: 'block' }} />
        <h2 style={{ fontFamily: 'var(--font-display)', fontSize: 22, marginBottom: 10 }}>Invalid Link</h2>
        <p style={{ color: 'var(--text-secondary)', fontSize: 14, lineHeight: 1.7 }}>{error}</p>
        <p style={{ color: 'var(--text-muted)', fontSize: 13, marginTop: 12 }}>
          Contact the school to get a new payment link.
        </p>
      </div>
    </Shell>
  )

  if (screen === 'processing') return (
    <Shell invoice={invoice}>
      <ProcessingScreen />
    </Shell>
  )

  if (screen === 'success') return (
    <Shell invoice={invoice}>
      <SuccessScreen invoice={invoice} receipt={receipt} token={token} />
    </Shell>
  )

  if (screen === 'failed') return (
    <Shell invoice={invoice}>
      <FailedScreen
  token={token}
  lastRef={lastRef}
  onRetry={() => { setScreen('main'); setMode(null) }}
  onSuccess={(pay) => { setReceipt(pay); setScreen('success') }}
/>
    </Shell>
  )

  if (invoice?.status === 'paid') return (
    <Shell invoice={invoice}>
      <AlreadyPaidScreen invoice={invoice} token={token} />
    </Shell>
  )

  const onlineAvailable = Boolean(
    invoice?.online_payments_available ?? invoice?.can_pay_online
  )
  const hasBalance = Number(invoice?.balance || 0) > 0

  return (
    <Shell invoice={invoice}>
      <InvoiceCard invoice={invoice} />

      {!mode && hasBalance && invoice?.status !== 'paid' && (
        <div
          className="payment-method-grid"
          style={{ padding: '0 24px 24px', display: 'grid', gridTemplateColumns: onlineAvailable ? '1fr 1fr' : '1fr', gap: 12 }}
        >
          {onlineAvailable && (
            <MethodCard
              icon={<CreditCard size={26} style={{ color: '#22c55e' }} />}
              title="Pay Online"
              sub="Card, USSD, bank via Paystack"
              color="#22c55e"
              onClick={() => setMode('paystack')}
            />
          )}
          <MethodCard
            icon={<Building2 size={26} style={{ color: '#60a5fa' }} />}
            title="Bank Transfer"
            sub="Transfer to the school and submit proof"
            color="#60a5fa"
            onClick={() => setMode('transfer')}
          />
        </div>
      )}

      {!mode && !onlineAvailable && hasBalance && invoice?.status !== 'paid' && (
        <div style={{ padding: '0 24px 24px' }}>
          <div style={{ background: 'rgba(96,165,250,0.08)', border: '1px solid rgba(96,165,250,0.2)', borderRadius: 10, padding: 16, fontSize: 14, color: '#93c5fd', textAlign: 'center' }}>
            Online card payment is not available for this school.<br />
            <span style={{ fontSize: 13, opacity: 0.8 }}>Use the bank transfer option below to submit your payment proof.</span>
          </div>
        </div>
      )}

      {mode === 'paystack' && (
        <PaystackForm invoice={invoice} token={token} onBack={() => setMode(null)} />
      )}
      {mode === 'transfer' && (
        <TransferForm invoice={invoice} token={token} onBack={() => setMode(null)} />
      )}
    </Shell>
  )
}

// ─────────────────────────────────────────────────────────────
// PAGE SHELL
// ─────────────────────────────────────────────────────────────
function Shell({ children, invoice }) {
  return (
    <div className="payment-page-shell" style={{
      minHeight: '100vh',
      background: 'linear-gradient(160deg, #080e1a 0%, #0d1b2e 60%, #0a1520 100%)',
      display: 'flex', flexDirection: 'column', alignItems: 'center',
      padding: '32px 16px 80px',
    }}>
      {/* Logo + school name */}
      <div className="payment-page-brand" style={{ textAlign: 'center', marginBottom: 28 }}>
        <div style={{
          width: 48, height: 48,
          background: 'linear-gradient(135deg, #d4a843, #f0c060)',
          borderRadius: 12,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          fontFamily: 'Georgia, serif', fontWeight: 700, fontSize: 22,
          color: '#0d1526', margin: '0 auto 12px',
          boxShadow: '0 0 24px rgba(212,168,67,0.35)',
        }}>S</div>
        {invoice?.school_name && (
          <div style={{ fontSize: 18, fontWeight: 600, color: '#f0f4f8', letterSpacing: '-0.02em' }}>
            {invoice.school_name}
          </div>
        )}
        <div style={{ fontSize: 11, color: 'rgba(255,255,255,0.3)', marginTop: 3, letterSpacing: '0.05em' }}>
          POWERED BY SCHOOLPAY
        </div>
      </div>

      {/* Card */}
      <div className="payment-page-card" style={{
        width: '100%', maxWidth: 480,
        background: 'rgba(15,25,45,0.95)',
        border: '1px solid rgba(255,255,255,0.08)',
        borderRadius: 20,
        boxShadow: '0 24px 64px rgba(0,0,0,0.5)',
        overflow: 'hidden',
      }}>
        {children}
      </div>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────
// INVOICE SUMMARY CARD
// ─────────────────────────────────────────────────────────────
function InvoiceCard({ invoice }) {
  if (!invoice) return null
  const balance = Number(invoice.balance || 0)
  return (
    <div style={{ padding: 24 }}>
      <div style={{ marginBottom: 20 }}>
        <div style={{ fontSize: 11, color: 'rgba(255,255,255,0.35)', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 6 }}>
          Fee Payment for
        </div>
        <div style={{ fontSize: 22, fontWeight: 700, color: '#f0f4f8', marginBottom: 4 }}>
          {invoice.student_name}
        </div>
        <div style={{ fontSize: 13, color: 'rgba(255,255,255,0.5)' }}>
          {invoice.term_name} · {invoice.session_name}
        </div>
      </div>

      {invoice.line_items?.length > 0 && (
        <div style={{ marginBottom: 16, borderTop: '1px solid rgba(255,255,255,0.06)', paddingTop: 16 }}>
          <div style={{ fontSize: 11, color: 'rgba(255,255,255,0.35)', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 10 }}>
            Fee Breakdown
          </div>
          {invoice.line_items.map(item => (
            <div key={item.id} className="payment-line-item" style={{ display: 'flex', justifyContent: 'space-between', padding: '7px 0', borderBottom: '1px solid rgba(255,255,255,0.04)', fontSize: 13 }}>
              <span style={{ color: 'rgba(255,255,255,0.55)' }}>{item.name}</span>
              <span style={{ color: 'rgba(255,255,255,0.8)' }}>{formatNaira(item.amount)}</span>
            </div>
          ))}
        </div>
      )}

      <div style={{ background: 'rgba(255,255,255,0.04)', borderRadius: 12, padding: 16, marginTop: 8 }}>
        {Number(invoice.amount_paid) > 0 && (
          <div className="payment-summary-row" style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginBottom: 10, paddingBottom: 10, borderBottom: '1px solid rgba(255,255,255,0.06)' }}>
            <span style={{ color: 'rgba(255,255,255,0.4)' }}>Previously paid</span>
            <span style={{ color: '#22c55e' }}>{formatNaira(invoice.amount_paid)}</span>
          </div>
        )}
        <div className="payment-summary-row" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span style={{ fontWeight: 600, color: 'rgba(255,255,255,0.7)', fontSize: 14 }}>Balance Due</span>
          <span className="payment-balance-amount" style={{ fontSize: 28, fontWeight: 700, color: '#d4a843', letterSpacing: '-0.02em' }}>
            {formatNaira(balance)}
          </span>
        </div>
      </div>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────
// METHOD CARD
// ─────────────────────────────────────────────────────────────
function MethodCard({ icon, title, sub, color, onClick }) {
  return (
    <button onClick={onClick}
      style={{
        background: 'rgba(255,255,255,0.03)', border: `1px solid rgba(255,255,255,0.08)`,
        borderRadius: 12, padding: '18px 14px', cursor: 'pointer',
        textAlign: 'center', transition: 'all 0.15s', color: 'inherit',
        display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8,
      }}
      onMouseEnter={e => { e.currentTarget.style.borderColor = color + '50'; e.currentTarget.style.background = color + '10' }}
      onMouseLeave={e => { e.currentTarget.style.borderColor = 'rgba(255,255,255,0.08)'; e.currentTarget.style.background = 'rgba(255,255,255,0.03)' }}
    >
      {icon}
      <div style={{ fontWeight: 600, fontSize: 14, color: '#f0f4f8' }}>{title}</div>
      <div style={{ fontSize: 11, color: 'rgba(255,255,255,0.4)', lineHeight: 1.4 }}>{sub}</div>
    </button>
  )
}

// ─────────────────────────────────────────────────────────────
// PAYSTACK FORM
// ─────────────────────────────────────────────────────────────
function PaystackForm({ invoice, token, onBack }) {
  const balance = Number(invoice?.balance || 0)
  const [email, setEmail]   = useState('')
  const [amount, setAmount] = useState(balance.toFixed(2))
  const [loading, setLoading] = useState(false)
  const iStyle = { width: '100%', background: 'rgba(255,255,255,0.05)', border: '1px solid rgba(255,255,255,0.1)', borderRadius: 8, padding: '12px 14px', color: '#f0f4f8', fontSize: 14, outline: 'none', boxSizing: 'border-box' }
  const lStyle = { fontSize: 12, color: 'rgba(255,255,255,0.45)', textTransform: 'uppercase', letterSpacing: '0.06em', display: 'block', marginBottom: 6 }

  const handle = async (e) => {
    e.preventDefault()
    const amt = Math.min(Number(amount), balance)
    if (amt <= 0 || isNaN(amt)) return toast.error('Enter a valid amount')
    if (!email.trim()) return toast.error('Email address is required')
    setLoading(true)
    try {
      const res = await pubApi.post(`/pay/${token}/paystack`, { email, amount: amt })
      window.location.href = res.data.authorization_url
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Could not initiate payment. Please try again.')
      setLoading(false)
    }
  }

  const amt = Math.min(Number(amount), balance)
  const { convenienceFee, totalCharged } = calcPaystackCharge(amt)

  return (
    <div className="payment-form-section" style={{ padding: '20px 24px 28px', borderTop: '1px solid rgba(255,255,255,0.06)' }}>
      <h3 style={{ fontSize: 18, fontWeight: 700, marginBottom: 6, color: '#f0f4f8' }}>Online Payment</h3>
      <p style={{ fontSize: 13, color: 'rgba(255,255,255,0.45)', marginBottom: 20, lineHeight: 1.6 }}>
        You will be redirected to Paystack to complete payment securely.
      </p>
      <form onSubmit={handle} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
        <div>
          <label style={lStyle}>Amount to Pay (₦)</label>
          <input type="number" step="0.01" min="1" max={balance}
            value={amount} onChange={e => setAmount(e.target.value)}
            style={{ ...iStyle, fontSize: 22, fontWeight: 700 }} />
          <div style={{ fontSize: 11, color: 'rgba(255,255,255,0.3)', marginTop: 5 }}>
            Full balance: {formatNaira(balance)} · You can pay less for a part payment
          </div>
        </div>
        <div style={{
          background: 'rgba(212,168,67,0.10)',
          border: '1px solid rgba(212,168,67,0.35)',
          borderRadius: 10,
          padding: '12px 14px',
        }}>
          <div style={{ fontSize: 11, color: 'rgba(255,255,255,0.55)', letterSpacing: '0.04em', marginBottom: 8 }}>
            PAYSTACK CONVENIENCE FEE
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, color: '#f0f4f8' }}>
            <span>Fee (1.5% + ₦100, capped at ₦2,000)</span>
            <strong>{formatNaira(convenienceFee)}</strong>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 14, marginTop: 6, color: '#f0f4f8' }}>
            <span>Total charged</span>
            <strong>{formatNaira(totalCharged)}</strong>
          </div>
          <div style={{ fontSize: 11, color: 'rgba(255,255,255,0.45)', marginTop: 6 }}>
            This fee is added by Paystack for online payments.
          </div>
        </div>
        <div>
          <label style={lStyle}>Your Email Address</label>
          <input type="email" placeholder="parent@email.com" value={email}
            onChange={e => setEmail(e.target.value)} required style={iStyle} />
          <div style={{ fontSize: 11, color: 'rgba(255,255,255,0.3)', marginTop: 5 }}>
            🔒 Paystack will send your transaction receipt here
          </div>
        </div>
        <button type="submit" disabled={loading}
          style={{
            background: loading ? 'rgba(212,168,67,0.5)' : 'linear-gradient(135deg, #d4a843, #f0c060)',
            color: '#0d1526', border: 'none', borderRadius: 10,
            padding: '14px 20px', fontSize: 15, fontWeight: 700,
            cursor: loading ? 'default' : 'pointer', width: '100%',
            display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8,
            transition: 'all 0.15s',
          }}>
          {loading ? <><Loader size={16} className="spin" /> Redirecting…</> : `Pay ${formatNaira(totalCharged)} Securely`}
        </button>
        <button type="button" onClick={onBack}
          style={{ background: 'none', border: 'none', color: 'rgba(255,255,255,0.4)', cursor: 'pointer', fontSize: 13, padding: 4 }}>
          ← Back to payment options
        </button>
      </form>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────
// TRANSFER FORM 
// ─────────────────────────────────────────────────────────────

function TransferForm({ invoice, token, onBack }) {
  const [submitted, setSubmitted] = useState(false)
  const [form, setForm] = useState({ amount: Number(invoice?.balance || 0).toFixed(2), reference: '', narration: '' })
  const [file, setFile]   = useState(null)
  const [loading, setLoading] = useState(false)
  const iStyle = { width: '100%', background: 'rgba(255,255,255,0.05)', border: '1px solid rgba(255,255,255,0.1)', borderRadius: 8, padding: '11px 14px', color: '#f0f4f8', fontSize: 14, outline: 'none', boxSizing: 'border-box' }
  const lStyle = { fontSize: 12, color: 'rgba(255,255,255,0.45)', textTransform: 'uppercase', letterSpacing: '0.06em', display: 'block', marginBottom: 6 }
  const f = field => ({ value: form[field], onChange: e => setForm(p => ({ ...p, [field]: e.target.value })) })

  const submit = async (e) => {
    e.preventDefault()
    if (!form.reference.trim()) return toast.error('Bank reference is required')
    setLoading(true)
    try {
      const res = await pubApi.post(`/pay/${token}/transfer`, {
        amount:    Number(form.amount),
        reference: form.reference,
        narration: form.narration,
      })
      const pid = res.data.payment_id
      let proofUploadFailed = false
      if (pid && file) {
        const fd = new FormData()
        fd.append('file', file)
        try {
          await pubApi.post(`/uploads/payment-proof/${pid}?payment_token=${token}`, fd, {
            headers: { 'Content-Type': 'multipart/form-data' },
          })
        } catch {
          // The transfer is already recorded; an optional proof upload must not
          // make the parent think the transfer itself failed.
          proofUploadFailed = true
        }
      }
      if (proofUploadFailed) {
        toast('Transfer submitted. The optional proof could not be attached; the school can review your reference.')
      }
      setSubmitted(true)
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Submission failed. Please try again.')
    } finally { setLoading(false) }
  }

  if (submitted) return (
    <div style={{ padding: '32px 24px', textAlign: 'center', borderTop: '1px solid rgba(255,255,255,0.06)' }}>
      <div style={{ width: 72, height: 72, background: 'rgba(96,165,250,0.12)', border: '2px solid rgba(96,165,250,0.3)', borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', margin: '0 auto 20px' }}>
        <Clock size={32} style={{ color: '#60a5fa' }} />
      </div>
      <h3 style={{ fontSize: 20, fontWeight: 700, marginBottom: 10, color: '#f0f4f8' }}>Transfer Submitted</h3>
      <p style={{ fontSize: 14, color: 'rgba(255,255,255,0.5)', lineHeight: 1.7 }}>
        Your payment details have been submitted.<br />
        The school bursar will review and confirm shortly.<br />
        <strong style={{ color: '#60a5fa' }}>You will receive an SMS when approved.</strong>
      </p>
    </div>
  )

  const bank = invoice?.bank_account

  return (
    <div className="payment-form-section" style={{ padding: '20px 24px 28px', borderTop: '1px solid rgba(255,255,255,0.06)' }}>
      <h3 style={{ fontSize: 18, fontWeight: 700, marginBottom: 6, color: '#f0f4f8' }}>Bank Transfer</h3>
      <p style={{ fontSize: 13, color: 'rgba(255,255,255,0.45)', marginBottom: 16, lineHeight: 1.6 }}>
        Transfer to the school's account below, then submit your reference.
      </p>

      {/* ── Bank details box ── */}
      {bank ? (
        <div className="payment-bank-details" style={{
          background: 'rgba(96,165,250,0.07)',
          border: '1px solid rgba(96,165,250,0.25)',
          borderRadius: 12,
          padding: '16px 18px',
          marginBottom: 20,
        }}>
          <div style={{ fontSize: 11, color: 'rgba(96,165,250,0.7)', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 12 }}>
            Transfer To
          </div>
          <BankRow label="Bank" value={bank.bank_name} />
          <BankRow label="Account Number" value={bank.account_number} copyable />
          <BankRow label="Account Name" value={bank.account_name} last />
        </div>
      ) : (
        <div style={{
          background: 'rgba(255,255,255,0.03)',
          border: '1px solid rgba(255,255,255,0.08)',
          borderRadius: 12,
          padding: '14px 18px',
          marginBottom: 20,
          fontSize: 13,
          color: 'rgba(255,255,255,0.35)',
          textAlign: 'center',
        }}>
          Contact the school for bank account details.
        </div>
      )}

      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div>
          <label style={lStyle}>Amount Transferred (₦)</label>
          <input type="number" step="0.01" {...f('amount')} required style={{ ...iStyle, fontSize: 20, fontWeight: 700 }} />
        </div>
        <div>
          <label style={lStyle}>Bank Transaction Reference *</label>
          <input placeholder="From your bank app or teller receipt" {...f('reference')} required style={iStyle} />
        </div>
        <div>
          <label style={lStyle}>Narration (optional)</label>
          <input placeholder="e.g. First term fees" {...f('narration')} style={iStyle} />
        </div>
        <div>
          <label style={lStyle}>Upload Proof (optional)</label>
          <p style={{ fontSize: 12, color: 'rgba(255,255,255,0.45)', marginBottom: 8, lineHeight: 1.5 }}>
            You can submit the transfer without a file. The school will review your bank reference.
          </p>
          <label style={{ display: 'flex', alignItems: 'center', gap: 10, background: 'rgba(255,255,255,0.03)', border: `2px dashed ${file ? 'rgba(34,197,94,0.5)' : 'rgba(255,255,255,0.1)'}`, borderRadius: 8, padding: '14px', cursor: 'pointer', transition: 'border-color 0.15s' }}>
            <Upload size={18} style={{ color: file ? '#22c55e' : 'rgba(255,255,255,0.3)', flexShrink: 0 }} />
            <span style={{ fontSize: 13, color: file ? '#22c55e' : 'rgba(255,255,255,0.4)' }}>
              {file ? `✓ ${file.name}` : 'Tap to upload screenshot or PDF'}
            </span>
            <input type="file" accept="image/jpeg,image/png,image/webp,application/pdf" onChange={e => setFile(e.target.files[0])} style={{ display: 'none' }} />
          </label>
        </div>
        <button type="submit" disabled={loading}
          style={{ background: loading ? 'rgba(96,165,250,0.4)' : 'linear-gradient(135deg, #3b82f6, #60a5fa)', color: '#fff', border: 'none', borderRadius: 10, padding: '14px 20px', fontSize: 15, fontWeight: 700, cursor: loading ? 'default' : 'pointer', width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}>
          {loading ? <><Loader size={16} /> Submitting…</> : 'Submit Transfer Details'}
        </button>
        <button type="button" onClick={onBack} style={{ background: 'none', border: 'none', color: 'rgba(255,255,255,0.4)', cursor: 'pointer', fontSize: 13, padding: 4 }}>
          ← Back to payment options
        </button>
      </form>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────
// BANK ROW — single line inside the bank details box
// Add this as a new helper function near TransferForm
// ─────────────────────────────────────────────────────────────
function BankRow({ label, value, copyable, last }) {
  const [copied, setCopied] = useState(false)

  const copy = () => {
    navigator.clipboard.writeText(value).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    })
  }

  return (
    <div className="payment-bank-row" style={{
      display: 'flex', justifyContent: 'space-between', alignItems: 'center',
      paddingBottom: last ? 0 : 10,
      marginBottom: last ? 0 : 10,
      borderBottom: last ? 'none' : '1px solid rgba(255,255,255,0.06)',
    }}>
      <span style={{ fontSize: 12, color: 'rgba(255,255,255,0.35)' }}>{label}</span>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <span style={{ fontSize: 14, fontWeight: 600, color: '#f0f4f8', fontFamily: copyable ? 'monospace' : 'inherit', letterSpacing: copyable ? '0.05em' : 'normal' }}>
          {value}
        </span>
        {copyable && (
          <button onClick={copy} style={{
            background: copied ? 'rgba(34,197,94,0.15)' : 'rgba(255,255,255,0.08)',
            border: `1px solid ${copied ? 'rgba(34,197,94,0.3)' : 'rgba(255,255,255,0.12)'}`,
            borderRadius: 6, padding: '3px 8px', cursor: 'pointer',
            fontSize: 11, color: copied ? '#22c55e' : 'rgba(255,255,255,0.5)',
            transition: 'all 0.15s',
          }}>
            {copied ? '✓ Copied' : 'Copy'}
          </button>
        )}
      </div>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────
// PROCESSING SCREEN (shown immediately after Paystack redirect)
// ─────────────────────────────────────────────────────────────
function ProcessingScreen() {
  const [dots, setDots] = useState('.')

  useEffect(() => {
    const dotInterval = setInterval(() => setDots(d => d.length >= 3 ? '.' : d + '.'), 600)

    return () => clearInterval(dotInterval)
  }, [])

  return (
    <div style={{ padding: '48px 32px', textAlign: 'center' }}>
      <div style={{ position: 'relative', width: 80, height: 80, margin: '0 auto 24px' }}>
        <div style={{ position: 'absolute', inset: 0, border: '3px solid rgba(212,168,67,0.15)', borderRadius: '50%' }} />
        <div style={{ position: 'absolute', inset: 0, border: '3px solid transparent', borderTopColor: '#d4a843', borderRadius: '50%', animation: 'spin 1s linear infinite' }} />
        <div style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <CreditCard size={28} style={{ color: '#d4a843' }} />
        </div>
      </div>
      <h3 style={{ fontSize: 20, fontWeight: 700, color: '#f0f4f8', marginBottom: 10 }}>
        Confirming Payment{dots}
      </h3>
      <p style={{ fontSize: 14, color: 'rgba(255,255,255,0.45)', lineHeight: 1.7 }}>
        Please wait while we confirm your payment.<br />
        <strong style={{ color: 'rgba(255,255,255,0.6)' }}>Do not close this page.</strong>
      </p>
      <div style={{ marginTop: 24, fontSize: 12, color: 'rgba(255,255,255,0.25)' }}>
        This usually takes less than 10 seconds
      </div>
      <style>{`@keyframes spin { to { transform: rotate(360deg) } }`}</style>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────
// SUCCESS SCREEN
// ─────────────────────────────────────────────────────────────
function SuccessScreen({ invoice, receipt, token }) {
  return (
    <div style={{ padding: '40px 28px 36px', textAlign: 'center' }}>
      {/* Animated checkmark */}
      <div style={{ position: 'relative', width: 88, height: 88, margin: '0 auto 24px' }}>
        <div style={{ position: 'absolute', inset: 0, background: 'rgba(34,197,94,0.1)', border: '2px solid rgba(34,197,94,0.3)', borderRadius: '50%' }} />
        <div style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <CheckCircle size={44} style={{ color: '#22c55e' }} />
        </div>
      </div>

      <h2 style={{ fontSize: 26, fontWeight: 700, color: '#f0f4f8', marginBottom: 8 }}>
        Payment Confirmed!
      </h2>
      <p style={{ fontSize: 14, color: 'rgba(255,255,255,0.5)', marginBottom: 24, lineHeight: 1.7 }}>
        {receipt?.amount
          ? `${formatNaira(receipt.amount)} received for ${invoice?.student_name}.`
          : `Fees for ${invoice?.student_name} have been received.`
        }<br />
        An SMS receipt has been sent to the registered phone number.
      </p>

      {/* Receipt details card */}
      {(receipt?.receipt_number || invoice?.student_name) && (
        <div style={{ background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.08)', borderRadius: 12, padding: '16px 20px', marginBottom: 24, textAlign: 'left' }}>
          {receipt?.receipt_number && (
            <div className="payment-receipt-row" style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 10, fontSize: 14 }}>
              <span style={{ color: 'rgba(255,255,255,0.4)' }}>Receipt No.</span>
              <strong style={{ color: '#d4a843', fontFamily: 'monospace' }}>{receipt.receipt_number}</strong>
            </div>
          )}
          {invoice?.student_name && (
            <div className="payment-receipt-row" style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 10, fontSize: 14 }}>
              <span style={{ color: 'rgba(255,255,255,0.4)' }}>Student</span>
              <span style={{ color: '#f0f4f8' }}>{invoice.student_name}</span>
            </div>
          )}
          {invoice?.term_name && (
            <div className="payment-receipt-row" style={{ display: 'flex', justifyContent: 'space-between', fontSize: 14 }}>
              <span style={{ color: 'rgba(255,255,255,0.4)' }}>Term</span>
              <span style={{ color: '#f0f4f8' }}>{invoice.term_name} · {invoice.session_name}</span>
            </div>
          )}
        </div>
      )}

      <a href={`/api/v1/pay/${token}/receipt`} target="_blank" rel="noreferrer" style={{ display: 'block', textDecoration: 'none', marginBottom: 12 }}>
        <button style={{ width: '100%', background: 'linear-gradient(135deg, #d4a843, #f0c060)', color: '#0d1526', border: 'none', borderRadius: 10, padding: '13px 20px', fontSize: 15, fontWeight: 700, cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}>
          <Download size={16} /> Download PDF Receipt
        </button>
      </a>
      <p style={{ fontSize: 12, color: 'rgba(255,255,255,0.25)' }}>
        You can bookmark this page to download your receipt later
      </p>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────
// ALREADY PAID SCREEN
// ─────────────────────────────────────────────────────────────
function AlreadyPaidScreen({ invoice, token }) {
  return (
    <div style={{ padding: '40px 28px', textAlign: 'center' }}>
      <div style={{ width: 80, height: 80, background: 'rgba(34,197,94,0.08)', border: '2px solid rgba(34,197,94,0.2)', borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', margin: '0 auto 20px' }}>
        <CheckCircle size={40} style={{ color: '#22c55e' }} />
      </div>
      <h2 style={{ fontSize: 24, fontWeight: 700, color: '#f0f4f8', marginBottom: 8 }}>Already Paid</h2>
      <p style={{ fontSize: 14, color: 'rgba(255,255,255,0.5)', marginBottom: 24, lineHeight: 1.7 }}>
        Fees for <strong style={{ color: '#f0f4f8' }}>{invoice?.student_name}</strong> have been fully paid for {invoice?.term_name}.
      </p>
      <a href={`/api/v1/pay/${token}/receipt`} target="_blank" rel="noreferrer" style={{ display: 'block', textDecoration: 'none' }}>
        <button style={{ width: '100%', background: 'rgba(255,255,255,0.06)', color: '#f0f4f8', border: '1px solid rgba(255,255,255,0.1)', borderRadius: 10, padding: '12px 20px', fontSize: 14, fontWeight: 600, cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}>
          <Download size={15} /> Download Receipt
        </button>
      </a>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────
// FAILED SCREEN
// ─────────────────────────────────────────────────────────────
function FailedScreen({ token, onRetry, lastRef, onSuccess }) {
  const [checking, setChecking] = useState(false)

  const checkAgain = async () => {
    if (!lastRef) return
    setChecking(true)
    try {
      const res = await pubApi.get(`/pay/${token}/status?reference=${lastRef}`)
      const { payment, invoice_status } = res.data
      if (payment?.status === 'success' || invoice_status === 'paid') {
        onSuccess(payment)
        return
      }
      toast.error('Payment not yet confirmed. Please wait a few minutes and try again.')
    } catch {
      toast.error('Could not check status. Please try again.')
    } finally {
      setChecking(false)
    }
  }

  return (
    <div style={{ padding: '40px 28px', textAlign: 'center' }}>
      <div style={{ width: 80, height: 80, background: 'rgba(239,68,68,0.08)', border: '2px solid rgba(239,68,68,0.2)', borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', margin: '0 auto 20px' }}>
        <XCircle size={40} style={{ color: '#ef4444' }} />
      </div>
      <h2 style={{ fontSize: 24, fontWeight: 700, color: '#f0f4f8', marginBottom: 8 }}>Payment Not Confirmed</h2>
      <p style={{ fontSize: 14, color: 'rgba(255,255,255,0.5)', marginBottom: 24, lineHeight: 1.7 }}>
        We could not confirm your payment automatically.<br />
        If money was deducted from your account, tap "Check Again" — your payment may still be processing.
      </p>
      {lastRef && (
        <button
          onClick={checkAgain}
          disabled={checking}
          style={{ background: 'linear-gradient(135deg, #d4a843, #f0c060)', color: '#0d1526', border: 'none', borderRadius: 10, padding: '13px 20px', fontSize: 15, fontWeight: 700, cursor: 'pointer', width: '100%', marginBottom: 12, opacity: checking ? 0.7 : 1 }}
        >
          {checking ? 'Checking...' : '🔄 Check Again'}
        </button>
      )}
      <button
        onClick={onRetry}
        style={{ background: 'rgba(255,255,255,0.06)', color: '#f0f4f8', border: '1px solid rgba(255,255,255,0.1)', borderRadius: 10, padding: '12px 20px', fontSize: 14, fontWeight: 600, cursor: 'pointer', width: '100%', marginBottom: 12 }}
      >
        Try Again
      </button>
      <p style={{ fontSize: 12, color: 'rgba(255,255,255,0.25)' }}>
        Or use the Bank Transfer option to submit your proof manually
      </p>
    </div>
  )
}
