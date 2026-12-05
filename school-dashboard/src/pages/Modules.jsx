// src/pages/Modules.jsx
// School-facing module overview: state, trial start, and how to unlock.

import { useEffect, useState } from 'react'
import { Lock, CheckCircle2, Clock3, AlertCircle } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../lib/api'
import { useAuth } from '../lib/auth'
import { PageHeader, Button, Skeleton } from '../components/ui'

const MODULE_INFO = {
  report_cards: {
    title: 'Report Cards',
    description: 'Prepare and print terminal report cards for your students.',
  },
  lesson_notes: {
    title: 'Lesson Notes',
    description: 'Manage weekly lesson notes and schemes of work.',
  },
}

const BADGE_STYLE = {
  locked:     { background: 'rgba(148,163,184,0.12)', color: '#94a3b8', border: '1px solid rgba(148,163,184,0.25)' },
  trial:      { background: 'rgba(245,158,11,0.12)', color: '#fbbf24', border: '1px solid rgba(245,158,11,0.25)' },
  trial_expired: { background: 'rgba(239,68,68,0.12)', color: '#f87171', border: '1px solid rgba(239,68,68,0.25)' },
  active:     { background: 'rgba(34,197,94,0.12)', color: '#4ade80', border: '1px solid rgba(34,197,94,0.25)' },
  suspended:  { background: 'rgba(239,68,68,0.12)', color: '#f87171', border: '1px solid rgba(239,68,68,0.25)' },
}

const STATE_LABEL = {
  locked: 'Locked',
  trial: 'Free trial',
  trial_expired: 'Trial ended',
  active: 'Active',
  suspended: 'Suspended',
}

function StateBadge({ state }) {
  return (
    <span className="badge" style={{ ...(BADGE_STYLE[state] || BADGE_STYLE.locked), flexShrink: 0 }}>
      {state === 'locked' || state === 'suspended' ? <Lock size={11} /> : (
        state === 'active' ? <CheckCircle2 size={11} /> : <Clock3 size={11} />
      )}
      {STATE_LABEL[state] || state}
    </span>
  )
}

function trialNote(module) {
  if (!module.trial_ends_at) return null
  const days = Math.ceil((new Date(module.trial_ends_at).getTime() - Date.now()) / 86400000)
  if (Number.isNaN(days)) return null
  if (days <= 0) return 'Your free trial has ended. Output is read-only and marked TRIAL.'
  return `Free trial: ${days} day${days === 1 ? '' : 's'} left. Output is marked TRIAL until the module is unlocked.`
}

export default function Modules() {
  const { user } = useAuth()
  const [modules, setModules] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [starting, setStarting] = useState('')

  const load = () => {
    setLoading(true)
    api.get('/modules')
      .then(res => setModules(res.data?.data || []))
      .catch(() => setError('Could not load modules. Please try again.'))
      .finally(() => setLoading(false))
  }

  useEffect(load, [])

  const startTrial = async (key) => {
    setStarting(key)
    try {
      const res = await api.post(`/modules/${key}/start-trial`)
      setModules(prev => prev.map(m => m.module_key === key ? { ...m, ...res.data?.data } : m))
      // Re-fetch from the server so the trial state is confirmed and the page
      // truly refreshes after the call instead of relying only on the
      // optimistic update.
      await load()
      toast.success('Your 30-day free trial has started.')
    } catch (err) {
      toast.error(err.response?.data?.detail?.message || err.response?.data?.detail || 'Could not start the trial.')
    } finally {
      setStarting('')
    }
  }

  return (
    <div style={{ width: '100%', maxWidth: '100%', minWidth: 0, boxSizing: 'border-box' }}>
      <PageHeader
        title="Modules"
        subtitle="Optional SchoolPay tools for your school. Trials are watermarked until unlocked."
      />

      {error && (
        <div className="card" style={{ color: 'var(--danger)', maxWidth: '100%', overflowWrap: 'anywhere' }}>
          <AlertCircle size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />
          {error}
          <Button variant="ghost" onClick={load} style={{ marginLeft: 12 }}>Retry</Button>
        </div>
      )}

      {loading && !error && (
        <div style={{ display: 'grid', gap: 16, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 280px), 1fr))' }}>
          {[1, 2].map(n => <Skeleton key={n} height={160} />)}
        </div>
      )}

      {!loading && !error && (
        <div style={{
          display: 'grid', gap: 16,
          gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 320px), 1fr))',
          width: '100%', minWidth: 0,
        }}>
          {modules.map(module => {
            const info = MODULE_INFO[module.module_key] || {
              title: module.module_key, description: 'SchoolPay module.',
            }
            const canStart = module.state === 'locked' && user?.role === 'school_admin'
            const showUnlockNote = ['locked', 'trial', 'trial_expired', 'suspended'].includes(module.state)
            return (
              <section key={module.module_key} className="card" style={{ minWidth: 0, overflowWrap: 'anywhere' }}>
                <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 10, marginBottom: 10 }}>
                  <h2 style={{ margin: 0, fontSize: 18, fontFamily: 'var(--font-display)' }}>{info.title}</h2>
                  <StateBadge state={module.state} />
                </div>

                <p style={{ color: 'var(--text-secondary)', fontSize: 14, lineHeight: 1.5, margin: '0 0 12px' }}>
                  {info.description}
                </p>

                {module.state === 'trial' && (
                  <p style={{ color: '#fbbf24', fontSize: 13, margin: '0 0 12px' }}>{trialNote(module)}</p>
                )}
                {module.state === 'trial_expired' && (
                  <p style={{ color: '#f87171', fontSize: 13, margin: '0 0 12px' }}>
                    {trialNote(module) || 'Your free trial has ended. Output is read-only and marked TRIAL.'}
                  </p>
                )}

                {showUnlockNote && (
                  <p style={{ color: 'var(--text-muted)', fontSize: 12.5, lineHeight: 1.5, margin: '0 0 14px' }}>
                    To unlock permanently, make a bank transfer to SchoolPay and contact your
                    SchoolPay account manager with your school name and payment reference.
                  </p>
                )}

                {canStart && (
                  <Button
                    onClick={() => startTrial(module.module_key)}
                    loading={starting === module.module_key}
                    disabled={Boolean(starting)}
                  >
                    Start free trial
                  </Button>
                )}
                {module.state === 'locked' && user?.role !== 'school_admin' && (
                  <p style={{ color: 'var(--text-muted)', fontSize: 12.5, margin: 0 }}>
                    Ask your school administrator to start the free trial.
                  </p>
                )}
              </section>
            )
          })}
          {modules.length === 0 && (
            <div className="card" style={{ color: 'var(--text-muted)' }}>No modules are available yet.</div>
          )}
        </div>
      )}
    </div>
  )
}
