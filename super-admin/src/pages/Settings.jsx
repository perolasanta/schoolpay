// src/pages/Settings.jsx
import { useEffect, useState } from 'react'
import { PageHeader, Button, Spinner, Skeleton } from '../components/ui'
import api, { fmt, fmtDate } from '../lib/api'

export default function Settings() {
  const [settings, setSettings] = useState(null)
  const [saving, setSaving] = useState(false)
  const [loading, setLoading] = useState(true)
  const [overdue, setOverdue] = useState([])

  useEffect(() => {
    const load = async () => {
      setLoading(true)
      try {
        const res = await api.get('/platform/settings')
        setSettings(res.data?.data || null)
      } catch {
        setSettings(null)
      }
      try {
        const subs = await api.get('/platform/subscriptions?status_filter=overdue')
        setOverdue(subs.data?.data || [])
      } catch {
        setOverdue([])
      } finally {
        setLoading(false)
      }
    }
    load()
  }, [])

  const iStyle = {
    width: '100%',
    background: 'var(--navy-800)',
    border: '1px solid var(--border)',
    borderRadius: 'var(--radius-sm)',
    padding: '9px 12px',
    color: 'var(--text-primary)',
    outline: 'none',
    fontSize: 14,
    boxSizing: 'border-box',
  }

  const update = (field, value) => {
    setSettings(s => ({ ...s, [field]: value }))
  }

  const save = async () => {
    if (!settings) return
    setSaving(true)
    try {
      const payload = {
        onboarding_fee_small: Number(settings.onboarding_fee_small || 0),
        onboarding_fee_medium: Number(settings.onboarding_fee_medium || 0),
        onboarding_fee_large: Number(settings.onboarding_fee_large || 0),
        sms_unit_price: Number(settings.sms_unit_price || 0),
        bank_name: settings.bank_name || null,
        bank_account_name: settings.bank_account_name || null,
        bank_account_number: settings.bank_account_number || null,
        paystack_payment_link: settings.paystack_payment_link || null,
      }
      const res = await api.patch('/platform/settings', payload)
      setSettings(res.data?.data || settings)
    } finally {
      setSaving(false)
    }
  }

  if (loading) {
    return (
      <div className="animate-in">
        <PageHeader title="Settings" subtitle="Pricing and platform controls" />
        <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <Skeleton width={200} height={12} />
          <Skeleton height={36} />
          <Skeleton width={180} height={12} />
          <Skeleton height={36} />
          <Skeleton width={160} height={12} />
          <Skeleton height={36} />
        </div>
      </div>
    )
  }

  return (
    <div className="animate-in">
      <PageHeader title="Settings" subtitle="Pricing and platform controls" />

      <div className="card" style={{ marginBottom: 20 }}>
        <h3 style={{ fontSize: 15, marginBottom: 10 }}>Current Settings</h3>
        <div className="platform-settings-grid" style={{ fontSize: 12, color: 'var(--text-muted)', display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
          <div>Onboarding (Small): {fmt(settings?.onboarding_fee_small || 0)}</div>
          <div>Onboarding (Medium): {fmt(settings?.onboarding_fee_medium || 0)}</div>
          <div>Onboarding (Large): {fmt(settings?.onboarding_fee_large || 0)}</div>
          <div>SMS Unit Price: {fmt(settings?.sms_unit_price || 0)}</div>
          <div>Bank: {settings?.bank_name || '—'}</div>
          <div>Acct: {settings?.bank_account_number || '—'}</div>
          <div>Paystack: {settings?.paystack_payment_link || '—'}</div>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <h3 style={{ fontSize: 15, marginBottom: 14 }}>Onboarding Fees</h3>
        <div className="platform-settings-triple" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 12 }}>
          <label>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Small (1–200)</div>
            <input
              type="number"
              value={settings?.onboarding_fee_small || 0}
              onChange={e => update('onboarding_fee_small', e.target.value)}
              style={iStyle}
            />
          </label>
          <label>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Medium (201–500)</div>
            <input
              type="number"
              value={settings?.onboarding_fee_medium || 0}
              onChange={e => update('onboarding_fee_medium', e.target.value)}
              style={iStyle}
            />
          </label>
          <label>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Large (501+)</div>
            <input
              type="number"
              value={settings?.onboarding_fee_large || 0}
              onChange={e => update('onboarding_fee_large', e.target.value)}
              style={iStyle}
            />
          </label>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <h3 style={{ fontSize: 15, marginBottom: 14 }}>SMS Unit Price</h3>
        <label>
          <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Price per 1,000 SMS</div>
          <input
            type="number"
            value={settings?.sms_unit_price || 0}
            onChange={e => update('sms_unit_price', e.target.value)}
            style={iStyle}
          />
        </label>
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <h3 style={{ fontSize: 15, marginBottom: 14 }}>Bank Details (Subscription Payments)</h3>
        <div className="platform-settings-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
          <label>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Bank Name</div>
            <input
              type="text"
              value={settings?.bank_name || ''}
              onChange={e => update('bank_name', e.target.value)}
              style={iStyle}
            />
          </label>
          <label>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Account Name</div>
            <input
              type="text"
              value={settings?.bank_account_name || ''}
              onChange={e => update('bank_account_name', e.target.value)}
              style={iStyle}
            />
          </label>
          <label>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Account Number</div>
            <input
              type="text"
              value={settings?.bank_account_number || ''}
              onChange={e => update('bank_account_number', e.target.value)}
              style={iStyle}
            />
          </label>
          <label>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Paystack Payment Link</div>
            <input
              type="text"
              value={settings?.paystack_payment_link || ''}
              onChange={e => update('paystack_payment_link', e.target.value)}
              style={iStyle}
            />
          </label>
        </div>
      </div>

      <div className="platform-action-row" style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 24 }}>
        <Button variant="primary" loading={saving} onClick={save}>Save Settings</Button>
      </div>

      <div className="card">
        <h3 style={{ fontSize: 15, marginBottom: 14 }}>Overdue Schools (Debtors)</h3>
        {overdue.length === 0 ? (
          <div style={{ color: 'var(--text-muted)' }}>No overdue subscriptions.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>School</th>
                  <th>Amount Due</th>
                  <th>Due Date</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {overdue.map(s => (
                  <tr key={s.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{s.schools?.name || '—'}</div>
                      <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{s.schools?.subdomain || ''}</div>
                    </td>
                    <td style={{ fontWeight: 600 }}>{fmt(s.amount || s.amount_due || s.total_amount)}</td>
                    <td style={{ fontSize: 12, color: 'var(--text-muted)' }}>{fmtDate(s.due_date)}</td>
                    <td><span className="badge badge-overdue">{s.status}</span></td>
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
