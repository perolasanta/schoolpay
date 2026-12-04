// src/components/ModulesPanel.jsx
// Platform school-detail panel: per-module state and admin actions.

import { useEffect, useState } from 'react'
import toast from 'react-hot-toast'
import api from '../lib/api'
import { useAuth } from '../lib/auth'
import { Button, Input, Skeleton } from './ui'

const STATE_COLORS = {
  locked: '#94a3b8',
  trial: '#fbbf24',
  trial_expired: '#f87171',
  active: '#4ade80',
  suspended: '#f87171',
}

const STATE_LABELS = {
  locked: 'Locked',
  trial: 'Free trial',
  trial_expired: 'Trial ended',
  active: 'Active',
  suspended: 'Suspended',
}

const MODULE_LABELS = {
  report_cards: 'Report Cards',
  lesson_notes: 'Lesson Notes',
}

const errorText = (err, fallback) => {
  const detail = err?.response?.data?.detail
  if (typeof detail === 'string') return detail
  return detail?.message || fallback
}

function ModuleRow({ module, schoolId, canWrite, onChanged }) {
  const [showActivate, setShowActivate] = useState(false)
  const [reference, setReference] = useState('')
  const [amount, setAmount] = useState('')
  const [note, setNote] = useState('')
  const [days, setDays] = useState(30)
  const [busy, setBusy] = useState(false)

  const run = async (label, path, body) => {
    setBusy(true)
    try {
      await api.post(`/platform/schools/${schoolId}/modules/${module.module_key}/${path}`, body)
      toast.success(label)
      await onChanged()
    } catch (err) {
      toast.error(errorText(err, `Failed to ${path}`))
    } finally {
      setBusy(false)
    }
  }

  const handleActivate = () => {
    if (!reference.trim()) {
      toast.error('Enter the bank transfer payment reference.')
      return
    }
    run('Module activated', 'activate', {
      payment_reference: reference.trim(),
      amount: amount === '' ? undefined : Number(amount),
      note: note.trim() || undefined,
    })
  }

  const handleSuspend = () => {
    if (!window.confirm(`Suspend ${MODULE_LABELS[module.module_key] || module.module_key} for this school?`)) return
    run('Module suspended', 'suspend', { note: 'Suspended by platform admin' })
  }

  const handleExtend = () => {
    const value = Number(days)
    if (!Number.isInteger(value) || value < 1) {
      toast.error('Enter a whole number of days (at least 1).')
      return
    }
    run(`Trial extended by ${value} days`, 'extend-trial', { days: value })
  }

  return (
    <div style={{ background: 'var(--navy-800)', border: '1px solid var(--border)', borderRadius: 'var(--radius-sm)', padding: 12, minWidth: 0 }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
        <strong style={{ fontSize: 13, marginRight: 'auto' }}>
          {MODULE_LABELS[module.module_key] || module.module_key}
        </strong>
        <span style={{
          display: 'inline-flex', alignItems: 'center', padding: '2px 8px', borderRadius: 999,
          background: `${STATE_COLORS[module.state] || '#94a3b8'}22`,
          color: STATE_COLORS[module.state] || '#94a3b8',
          fontSize: 11, fontWeight: 600,
        }}>
          {STATE_LABELS[module.state] || module.state}
        </span>
      </div>

      <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 6, overflowWrap: 'anywhere' }}>
        {module.trial_ends_at ? `Trial ends ${String(module.trial_ends_at).slice(0, 10)}` : 'No active trial'}
        {module.payment_reference ? ` · Ref: ${module.payment_reference}` : ''}
        {module.watermark ? ' · Output watermarked' : ''}
      </div>

      {canWrite && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 10, alignItems: 'flex-end' }}>
          <Button size="sm" variant="success" loading={busy} onClick={() => setShowActivate(v => !v)}>
            {showActivate ? 'Cancel' : 'Activate'}
          </Button>
          <Button size="sm" variant="danger" loading={busy} onClick={handleSuspend}>
            Suspend
          </Button>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <input
              type="number"
              min="1"
              max="365"
              value={days}
              onChange={e => setDays(e.target.value)}
              aria-label="Days to extend trial"
              style={{
                width: 72, background: 'var(--navy-900)', border: '1px solid var(--border)',
                borderRadius: 'var(--radius-sm)', color: 'var(--text-primary)',
                padding: '6px 8px', fontSize: 12,
              }}
            />
            <Button size="sm" variant="secondary" loading={busy} onClick={handleExtend}>
              Extend trial
            </Button>
          </div>
        </div>
      )}

      {canWrite && showActivate && (
        <div style={{ display: 'grid', gap: 8, marginTop: 10, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 140px), 1fr))' }}>
          <Input
            label="Payment reference"
            value={reference}
            onChange={e => setReference(e.target.value)}
            placeholder="Bank transfer ref"
          />
          <Input
            label="Amount (₦)"
            type="number"
            min="0"
            step="0.01"
            value={amount}
            onChange={e => setAmount(e.target.value)}
            placeholder="0.00"
          />
          <div style={{ gridColumn: '1 / -1' }}>
            <Input
              label="Note"
              value={note}
              onChange={e => setNote(e.target.value)}
              placeholder="Optional note"
            />
          </div>
          <div style={{ gridColumn: '1 / -1' }}>
            <Button size="sm" loading={busy} onClick={handleActivate}>Confirm activation</Button>
          </div>
        </div>
      )}
    </div>
  )
}

export default function ModulesPanel({ schoolId }) {
  const { admin } = useAuth()
  const canWrite = admin?.role === 'platform_admin'
  const [modules, setModules] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = async () => {
    setLoading(true)
    setError('')
    try {
      const res = await api.get(`/platform/schools/${schoolId}/modules`)
      setModules(res.data?.data || [])
    } catch {
      setError('Could not load module states.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [schoolId])

  return (
    <div style={{ minWidth: 0 }}>
      <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: 10 }}>
        Modules
      </div>
      {loading ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <Skeleton height={64} /><Skeleton height={64} />
        </div>
      ) : error ? (
        <div style={{ color: 'var(--danger)', fontSize: 13 }}>{error}</div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {modules.map(module => (
            <ModuleRow
              key={module.module_key}
              module={module}
              schoolId={schoolId}
              canWrite={canWrite}
              onChanged={load}
            />
          ))}
          {modules.length === 0 && (
            <div style={{ color: 'var(--text-muted)', fontSize: 13 }}>No modules available for this school.</div>
          )}
          {!canWrite && (
            <div style={{ color: 'var(--text-muted)', fontSize: 11.5 }}>
              Only a platform admin can activate, suspend, or extend modules.
            </div>
          )}
        </div>
      )}
    </div>
  )
}
