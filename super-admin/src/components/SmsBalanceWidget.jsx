// src/components/SmsBalanceWidget.jsx
// Displays the platform Termii SMS wallet balance.

import { useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import api from '../lib/api'

export default function SmsBalanceWidget({ compact = false }) {
  const [balance, setBalance] = useState(null)
  const [loading, setLoading] = useState(true)

  const fetchBalance = async () => {
    setLoading(true)
    try {
      const res = await api.get('/platform/sms/balance')
      const bal = res.data?.data?.balance
      setBalance(typeof bal === 'number' ? bal : null)
    } catch {
      setBalance(null)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { fetchBalance() }, [])

  const isCritical = balance !== null && balance < 300
  const isLow = balance !== null && balance < 1000

  const valueColor = isCritical ? 'var(--danger)' : isLow ? 'var(--warning)' : 'var(--success)'

  if (compact) {
    return (
      <div className="card" style={{ padding: '12px 14px', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div>
          <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 4 }}>SMS Wallet</div>
          {loading ? (
            <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>Checking SMS…</div>
          ) : balance === null ? (
            <div style={{ fontSize: 13, color: 'var(--danger)' }}>SMS not configured</div>
          ) : (
            <div style={{ fontSize: 16, fontWeight: 700, color: valueColor }}>
              ₦{Number(balance).toLocaleString('en-NG', { minimumFractionDigits: 0 })}
            </div>
          )}
        </div>
        <button
          onClick={fetchBalance}
          title="Refresh balance"
          style={{
            background: 'transparent', border: '1px solid var(--border)',
            color: 'var(--text-secondary)', borderRadius: 8, padding: 6, cursor: 'pointer',
          }}
        >
          <RefreshCw size={14} />
        </button>
      </div>
    )
  }

  return (
    <div className="card">
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div>
          <div style={{ fontSize: 12, color: 'var(--text-muted)', letterSpacing: '0.08em', textTransform: 'uppercase' }}>
            SMS Wallet
          </div>
          <div style={{ fontSize: 22, fontWeight: 700, color: valueColor, marginTop: 8 }}>
            {loading ? 'Checking…' : balance === null ? 'Not configured' : `₦${Number(balance).toLocaleString('en-NG', { minimumFractionDigits: 0 })}`}
          </div>
          <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 6 }}>
            {balance === null
              ? 'Add Termii API key in .env to enable SMS'
              : isCritical
                ? 'Critical — top up now or SMS will fail'
                : isLow
                  ? 'Low balance — consider topping up'
                  : 'Healthy balance'}
          </div>
        </div>
        <button
          onClick={fetchBalance}
          title="Refresh balance"
          style={{
            background: 'var(--navy-800)', border: '1px solid var(--border)',
            color: 'var(--text-secondary)', borderRadius: 10, padding: '8px 10px', cursor: 'pointer',
          }}
        >
          <RefreshCw size={16} />
        </button>
      </div>
    </div>
  )
}
