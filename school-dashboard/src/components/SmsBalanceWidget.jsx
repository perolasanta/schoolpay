// src/components/SmsBalanceWidget.jsx
//
// Displays the school's Termii SMS wallet balance.
// Two modes:
//   compact={false}  → full card for Dashboard sidebar
//   compact={true}   → inline pill for Debtors page toolbar
//
// Backend: GET /api/v1/sms/balance
// See sms_balance_endpoint.py for the FastAPI route.

import { useState, useEffect } from 'react'
import { Wifi, WifiOff, ExternalLink, RefreshCw } from 'lucide-react'
import api from '../lib/api'

export default function SmsBalanceWidget({ compact = false }) {
  const [balance,    setBalance]    = useState(null)
  const [source,     setSource]     = useState(null)
  const [loading,    setLoading]    = useState(true)
  const [error,      setError]      = useState(false)
  const [refreshing, setRefreshing] = useState(false)

  const fetchBalance = async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true)
    else setLoading(true)
    setError(false)
    try {
      const res = await api.get('/sms/balance')
      setBalance(res.data.data?.balance ?? null)
      setSource(res.data.data?.source ?? null)
    } catch {
      setError(true)
      setSource(null)
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }

  useEffect(() => { fetchBalance() }, [])

  const isCritical  = balance !== null && balance < 300
  const isLow       = balance !== null && balance < 1000
  const statusColor = error || isCritical ? 'var(--danger)'
                    : isLow               ? 'var(--warning)'
                    :                       'var(--success)'
  const usingPlatform = source === 'platform'

  // ── Compact pill — Debtors page toolbar ───────────────────
  if (compact) {
    return (
      <div style={{
        display: 'flex', alignItems: 'center', gap: 8,
        background: 'var(--navy-800)',
        border: `1px solid ${statusColor}33`,
        borderRadius: 'var(--radius-sm)',
        padding: '7px 12px', fontSize: 12,
      }}>
        {loading ? (
          <span style={{ color: 'var(--text-muted)' }}>Checking SMS…</span>
        ) : error ? (
          <>
            <WifiOff size={13} style={{ color: 'var(--danger)' }} />
            <span style={{ color: 'var(--danger)' }}>SMS not configured</span>
          </>
        ) : (
          <>
            <Wifi size={13} style={{ color: statusColor }} />
            <span style={{ color: 'var(--text-secondary)' }}>SMS:</span>
            <span style={{ fontWeight: 700, color: statusColor }}>
              ₦{Number(balance).toLocaleString('en-NG', { minimumFractionDigits: 0 })}
            </span>
            {isLow && <span style={{ color: 'var(--warning)', fontSize: 11 }}>· Low</span>}
            {usingPlatform && <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>· Platform wallet</span>}
            <a
              href="https://app.termii.com" target="_blank" rel="noopener noreferrer"
              style={{ color: 'var(--gold-400)', display: 'flex', alignItems: 'center', gap: 3, marginLeft: 4, textDecoration: 'none', fontSize: 11 }}
            >
              Fund <ExternalLink size={10} />
            </a>
          </>
        )}
      </div>
    )
  }

  // ── Full card — Dashboard ─────────────────────────────────
  return (
    <div style={{
      background: 'var(--navy-800)',
      border: `1px solid ${isCritical || error ? 'rgba(239,68,68,0.25)' : isLow ? 'rgba(245,158,11,0.25)' : 'var(--border)'}`,
      borderRadius: 'var(--radius-lg)',
      padding: '16px 20px',
    }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
          {error
            ? <WifiOff size={14} style={{ color: 'var(--danger)' }} />
            : <Wifi    size={14} style={{ color: statusColor }} />
          }
          <span style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em' }}>
            SMS Wallet
          </span>
        </div>
        <button
          onClick={() => fetchBalance(true)} disabled={refreshing}
          title="Refresh balance"
          style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-muted)', padding: 2, display: 'flex' }}
          onMouseEnter={e => e.currentTarget.style.color = 'var(--text-primary)'}
          onMouseLeave={e => e.currentTarget.style.color = 'var(--text-muted)'}
        >
          <RefreshCw size={12} style={{ animation: refreshing ? 'spin 1s linear infinite' : 'none' }} />
        </button>
      </div>

      {loading ? (
        <div style={{ height: 28, background: 'var(--navy-700)', borderRadius: 4, animation: 'pulse 1.5s infinite' }} />
      ) : error ? (
        <div>
          <div style={{ fontSize: 13, color: 'var(--danger)', fontWeight: 500, marginBottom: 4 }}>Not configured</div>
          <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>Add Termii API key in Settings to enable SMS</div>
        </div>
      ) : (
        <div>
          <div style={{ fontSize: 22, fontWeight: 700, color: statusColor, fontFamily: 'var(--font-display)', marginBottom: 4 }}>
            ₦{Number(balance).toLocaleString('en-NG', { minimumFractionDigits: 0 })}
          </div>
          <div style={{ fontSize: 11, marginBottom: 10,
            color: isCritical ? 'var(--danger)' : isLow ? 'var(--warning)' : 'var(--success)' }}>
            {isCritical ? '⚠ Critical — top up now or SMS will fail'
             : isLow    ? 'Balance low — consider topping up'
             :            'Balance OK'}
            {usingPlatform && <span style={{ color: 'var(--text-muted)' }}> · Platform wallet</span>}
          </div>
          <a
            href="https://app.termii.com" target="_blank" rel="noopener noreferrer"
            style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 12, color: 'var(--gold-400)', textDecoration: 'none', fontWeight: 500 }}
            onMouseEnter={e => e.currentTarget.style.textDecoration = 'underline'}
            onMouseLeave={e => e.currentTarget.style.textDecoration = 'none'}
          >
            Fund Wallet on Termii <ExternalLink size={11} />
          </a>
        </div>
      )}
    </div>
  )
}
