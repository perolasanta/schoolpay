// src/components/ReferralCard.jsx
//
// Shows the school's referral code with copy button, referral count,
// and progress toward next reward milestone.
//
// Two modes:
//   compact={false}  → full card for Settings page
//   compact={true}   → slim banner for Dashboard sidebar
//
// Backend required:
//   GET /api/v1/schools/referral  → { referral_code, total_referrals_made,
//                                     referral_credit_students,
//                                     referral_free_terms,
//                                     referral_credit_expires_at }

import { useState, useEffect } from 'react'
import { Copy, Check, Gift, Users, Info, MessageCircle } from 'lucide-react'
import api from '../lib/api'
import { useAuth } from '../lib/auth'
import { REFERRAL_ALLOWED_ROLES } from '../lib/permissions'

export default function ReferralCard({ compact = false }) {
  const { user } = useAuth()
  const [data,    setData]    = useState(null)
  const [loading, setLoading] = useState(true)
  const [copied,  setCopied]  = useState(false)

  useEffect(() => {
    if (!REFERRAL_ALLOWED_ROLES.includes(user?.role)) {
      setLoading(false)
      return
    }
    api.get('/schools/referral')
      .then(res => setData(res.data.data))
      .catch(() => setData(null))
      .finally(() => setLoading(false))
  }, [user?.role])

  if (!REFERRAL_ALLOWED_ROLES.includes(user?.role)) return null

  const copyCode = () => {
    if (!data?.referral_code) return
    navigator.clipboard.writeText(data.referral_code)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  // Progress to next milestone
  const getProgress = (total) => {
    if (!total) return { next: 1, label: '1st referral', reward: '₦15,000 off', pct: 0 }
    const nextThird = Math.ceil((total + 1) / 3) * 3
    const nextFifth = Math.ceil((total + 1) / 5) * 5
    const nextMilestone = Math.min(nextThird, nextFifth)
    const isFifth = nextMilestone % 5 === 0
    const reward  = isFifth ? '2 terms free' : '1 term free'
    const prev    = isFifth
      ? Math.floor(total / 5) * 5
      : Math.floor(total / 3) * 3
    const pct = Math.round(((total - prev) / (nextMilestone - prev)) * 100)
    return { next: nextMilestone, label: `${nextMilestone} referrals`, reward, pct }
  }

  if (loading) return null
  if (!data?.referral_code) return null

  const total    = data.total_referrals_made || 0
  const pending  = data.pending_referrals || 0
  const qualified = Math.max(total - pending, 0)
  const progress = getProgress(total)
  const hasCredit = (data.referral_credit_students > 0) || (data.referral_free_terms > 0)

  // ── Compact banner — Dashboard sidebar ───────────────────
  if (compact) {
    return (
      <div style={{
        background: 'var(--navy-800)',
        border: '1px solid var(--border)',
        borderRadius: 'var(--radius-lg)',
        padding: '14px 16px',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <Gift size={13} style={{ color: 'var(--gold-400)' }} />
            <span style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em' }}>
              Refer &amp; Earn
            </span>
          </div>
          {total > 0 && (
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
              {total} referral{total !== 1 ? 's' : ''}
            </span>
          )}
        </div>

        {/* Code + copy */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
          <div style={{
            flex: 1, background: 'var(--navy-700)',
            border: '1px solid var(--border)',
            borderRadius: 'var(--radius-sm)',
            padding: '7px 12px',
            fontFamily: 'monospace', fontSize: 15, fontWeight: 700,
            color: 'var(--gold-400)', letterSpacing: '0.08em',
          }}>
            {data.referral_code}
          </div>
          <button
            onClick={copyCode}
            style={{
              background: copied ? 'var(--success)' : 'var(--navy-700)',
              border: `1px solid ${copied ? 'var(--success)' : 'var(--border)'}`,
              borderRadius: 'var(--radius-sm)',
              padding: '7px 10px', cursor: 'pointer',
              color: copied ? '#fff' : 'var(--text-secondary)',
              display: 'flex', alignItems: 'center',
              transition: 'all 0.2s',
            }}
            title="Copy referral code"
          >
            {copied ? <Check size={14} /> : <Copy size={14} />}
          </button>
        </div>

        {/* Next reward hint */}
        <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
          {hasCredit
            ? <span style={{ color: 'var(--success)' }}>
                🎁 You have unused credits — applied on next invoice
              </span>
            : `${progress.next - total} more referral${(progress.next - total) !== 1 ? 's' : ''} → ${progress.reward}`
          }
        </div>
      </div>
    )
  }

  // ── Full card — Settings page ─────────────────────────────
  return (
    <div style={{
      background: 'var(--navy-800)',
      border: '1px solid var(--border)',
      borderRadius: 'var(--radius-lg)',
      padding: '24px',
    }}>
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', marginBottom: 20 }}>
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
            <Gift size={16} style={{ color: 'var(--gold-400)' }} />
            <h3 style={{ margin: 0, fontSize: 15, fontWeight: 600, color: 'var(--text-primary)' }}>
              Referral Programme
            </h3>
          </div>
          <p style={{ margin: 0, fontSize: 12, color: 'var(--text-muted)' }}>
            Refer a school and earn discounts on your subscription
          </p>
        </div>
        <div style={{
          display: 'flex', alignItems: 'center', gap: 5,
          background: 'var(--navy-700)',
          borderRadius: 'var(--radius-sm)',
          padding: '4px 10px',
        }}>
          <Users size={12} style={{ color: 'var(--text-muted)' }} />
          <span style={{ fontSize: 12, color: 'var(--text-secondary)', fontWeight: 600 }}>
            {total} referral{total !== 1 ? 's' : ''}
          </span>
        </div>
      </div>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 11, color: 'var(--text-muted)', marginBottom: 14 }}>
        <Info size={12} />
        Rewards apply after onboarding fee + first subscription are paid.
      </div>

      {/* Referral code */}
      <div style={{ marginBottom: 20 }}>
        <label style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', display: 'block', marginBottom: 8 }}>
          Your referral code
        </label>
        <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
          <div style={{
            flex: 1,
            background: 'var(--navy-700)',
            border: '1px solid var(--gold-500)33',
            borderRadius: 'var(--radius-md)',
            padding: '12px 16px',
            fontFamily: 'monospace', fontSize: 20, fontWeight: 700,
            color: 'var(--gold-400)', letterSpacing: '0.1em',
            textAlign: 'center',
          }}>
            {data.referral_code}
          </div>
          <button
            onClick={copyCode}
            style={{
              background: copied ? 'var(--success)' : 'var(--navy-700)',
              border: `1px solid ${copied ? 'var(--success)' : 'var(--border)'}`,
              borderRadius: 'var(--radius-md)',
              padding: '12px 18px', cursor: 'pointer',
              color: copied ? '#fff' : 'var(--text-secondary)',
              display: 'flex', alignItems: 'center', gap: 6,
              fontSize: 13, fontWeight: 500,
              transition: 'all 0.2s',
            }}
          >
            {copied ? <><Check size={14} /> Copied!</> : <><Copy size={14} /> Copy</>}
          </button>
          <a
            href={`https://wa.me/?text=${encodeURIComponent(`Use my SchoolPay referral code ${data.referral_code} during onboarding.`)}`}
            target="_blank"
            rel="noreferrer"
            style={{
              background: 'var(--navy-700)',
              border: '1px solid var(--border)',
              borderRadius: 'var(--radius-md)',
              padding: '12px 14px',
              color: 'var(--text-secondary)',
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              fontSize: 13,
              textDecoration: 'none',
            }}
            title="Share on WhatsApp"
          >
            <MessageCircle size={14} /> Share
          </a>
        </div>
        <p style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 8 }}>
          Share this code with other school proprietors. They give it to SchoolPay during onboarding.
        </p>
      </div>

      {/* Status timeline */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 10, marginBottom: 16 }}>
        {[
          { label: 'Pending', value: pending },
          { label: 'Qualified', value: qualified },
          { label: 'Rewarded', value: data.referral_free_terms > 0 || data.referral_credit_students > 0 ? 'Yes' : '—' },
        ].map(item => (
          <div key={item.label} style={{ background: 'var(--navy-700)', borderRadius: 'var(--radius-sm)', padding: '8px 10px' }}>
            <div style={{ fontSize: 10, color: 'var(--text-muted)', marginBottom: 4 }}>{item.label}</div>
            <div style={{ fontSize: 13, fontWeight: 600 }}>{item.value}</div>
          </div>
        ))}
      </div>

      {/* Reward tiers */}
      <div style={{ marginBottom: 20 }}>
        <label style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', display: 'block', marginBottom: 12 }}>
          Reward tiers
        </label>
        {[
          { referrals: 1,  reward: '₦15,000 off your next invoice',    every: false },
          { referrals: 3,  reward: '1 full term FREE (up to ₦200,000)', every: true  },
          { referrals: 5,  reward: '2 full terms FREE (up to ₦400,000)', every: true },
        ].map(tier => {
          const achieved = total >= tier.referrals
          return (
            <div key={tier.referrals} style={{
              display: 'flex', alignItems: 'center', gap: 12,
              padding: '10px 14px', marginBottom: 6,
              background: achieved ? 'rgba(16,185,129,0.06)' : 'var(--navy-700)',
              border: `1px solid ${achieved ? 'rgba(16,185,129,0.2)' : 'var(--border)'}`,
              borderRadius: 'var(--radius-sm)',
            }}>
              <div style={{
                width: 28, height: 28, borderRadius: '50%',
                background: achieved ? 'var(--success)' : 'var(--navy-600)',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                fontSize: 11, fontWeight: 700,
                color: achieved ? '#fff' : 'var(--text-muted)',
                flexShrink: 0,
              }}>
                {tier.referrals}
              </div>
              <div style={{ flex: 1 }}>
                <div style={{ fontSize: 12, fontWeight: 500, color: achieved ? 'var(--success)' : 'var(--text-primary)' }}>
                  {tier.reward}
                </div>
                {tier.every && (
                  <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                    Repeats every {tier.referrals} referrals
                  </div>
                )}
              </div>
              {achieved && (
                <Check size={14} style={{ color: 'var(--success)', flexShrink: 0 }} />
              )}
            </div>
          )
        })}
      </div>

      {/* Progress bar to next milestone */}
      {!hasCredit && (
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
              Progress to {progress.label}
            </span>
            <span style={{ fontSize: 11, color: 'var(--gold-400)', fontWeight: 600 }}>
              {progress.reward}
            </span>
          </div>
          <div style={{ height: 6, background: 'var(--navy-700)', borderRadius: 3, overflow: 'hidden' }}>
            <div style={{
              height: '100%',
              width: `${progress.pct}%`,
              background: 'var(--gold-400)',
              borderRadius: 3,
              transition: 'width 0.5s ease',
              minWidth: progress.pct > 0 ? 12 : 0,
            }} />
          </div>
          <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 6 }}>
            {progress.next - total} more referral{(progress.next - total) !== 1 ? 's' : ''} to go
          </div>
        </div>
      )}

      {/* Unused credits banner */}
      {hasCredit && (
        <div style={{
          background: 'rgba(16,185,129,0.08)',
          border: '1px solid rgba(16,185,129,0.25)',
          borderRadius: 'var(--radius-sm)',
          padding: '12px 14px',
          fontSize: 12,
          color: 'var(--success)',
        }}>
          🎁 You have unused credits —
          {data.referral_free_terms > 0 && ` ${data.referral_free_terms} free term${data.referral_free_terms > 1 ? 's' : ''}`}
          {data.referral_credit_students > 0 && ` + ${data.referral_credit_students} student credit`}
          {'. '}
          These will be applied automatically on your next invoice.
          {data.referral_credit_expires_at && (
            <span style={{ color: 'var(--text-muted)', marginLeft: 4 }}>
              Expires: {new Date(data.referral_credit_expires_at).toLocaleDateString('en-NG', { day: 'numeric', month: 'short', year: 'numeric' })}
            </span>
          )}
        </div>
      )}
    </div>
  )
}
