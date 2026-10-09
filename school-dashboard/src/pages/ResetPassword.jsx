// src/pages/ResetPassword.jsx
import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import api from '../lib/api'
import { Button, Input } from '../components/ui'

function parseAccessToken() {
  const hash = window.location.hash || ''
  const query = window.location.search || ''
  const hashParams = new URLSearchParams(hash.replace('#', ''))
  const queryParams = new URLSearchParams(query.replace('?', ''))
  return hashParams.get('access_token') || queryParams.get('access_token') || ''
}

export default function ResetPassword() {
  const navigate = useNavigate()
  const accessToken = useMemo(() => parseAccessToken(), [])
  const [form, setForm] = useState({ new_password: '', confirm_password: '' })
  const [loading, setLoading] = useState(false)
  const [showPasswords, setShowPasswords] = useState(false)

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!accessToken) {
      toast.error('Reset link is invalid or expired')
      return
    }
    if (form.new_password !== form.confirm_password) {
      toast.error('New passwords do not match')
      return
    }
    if (form.new_password.length < 8) {
      toast.error('Password must be at least 8 characters')
      return
    }

    setLoading(true)
    try {
      await api.post('/auth/reset-password', {
        access_token: accessToken,
        new_password: form.new_password,
        confirm_password: form.confirm_password,
      })
      toast.success('Password reset successfully. Please sign in.')
      navigate('/login')
    } catch (err) {
      const msg = err.response?.data?.detail || 'Failed to reset password'
      toast.error(msg)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="auth-page" style={{
      minHeight: '100vh',
      background: 'var(--navy-950)',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      padding: 16,
      position: 'relative',
      overflow: 'hidden',
    }}>
      {/* Background decoration */}
      <div style={{
        position: 'absolute', top: -200, right: -200,
        width: 600, height: 600,
        background: 'radial-gradient(circle, rgba(212,168,67,0.06) 0%, transparent 60%)',
        borderRadius: '50%',
        pointerEvents: 'none',
      }} />
      <div style={{
        position: 'absolute', bottom: -200, left: -200,
        width: 500, height: 500,
        background: 'radial-gradient(circle, rgba(26,42,74,0.8) 0%, transparent 60%)',
        borderRadius: '50%',
        pointerEvents: 'none',
      }} />

      <div className="animate-in auth-card" style={{ width: '100%', maxWidth: 420, position: 'relative', zIndex: 1 }}>
        <div style={{ textAlign: 'center', marginBottom: 28 }}>
          <div style={{
            width: 56, height: 56,
            background: 'linear-gradient(135deg, var(--gold-500), var(--gold-400))',
            borderRadius: 14,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            fontFamily: 'var(--font-display)', fontWeight: 700, fontSize: 24,
            color: 'var(--navy-950)',
            margin: '0 auto 16px',
            boxShadow: 'var(--glow-gold)',
          }}>S</div>
          <h1 style={{ fontFamily: 'var(--font-display)', fontSize: 28, marginBottom: 6, letterSpacing: '-0.02em' }}>
            Set a new password
          </h1>
          <p style={{ color: 'var(--text-secondary)', fontSize: 14 }}>
            Choose a strong password you don’t use elsewhere.
          </p>
        </div>

        <div className="auth-card-panel" style={{
          background: 'var(--navy-900)',
          border: '1px solid var(--border)',
          borderRadius: 'var(--radius-xl)',
          padding: '28px',
          boxShadow: 'var(--shadow-lg)',
        }}>
          {!accessToken && (
            <div style={{
              background: 'rgba(239,68,68,0.12)',
              border: '1px solid rgba(239,68,68,0.2)',
              borderRadius: 12,
              padding: 12,
              marginBottom: 16,
              color: 'var(--danger)',
              fontSize: 13,
            }}>
              The reset link is invalid or expired. Please request a new one.
            </div>
          )}

          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <Input
              label="New Password"
              type={showPasswords ? 'text' : 'password'}
              placeholder="Minimum 8 characters"
              value={form.new_password}
              onChange={e => setForm(f => ({ ...f, new_password: e.target.value }))}
              required
              autoComplete="new-password"
            />
            <Input
              label="Confirm New Password"
              type={showPasswords ? 'text' : 'password'}
              placeholder="Repeat new password"
              value={form.confirm_password}
              onChange={e => setForm(f => ({ ...f, confirm_password: e.target.value }))}
              required
              autoComplete="new-password"
            />

            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--text-secondary)' }}>
              <input
                type="checkbox"
                checked={showPasswords}
                onChange={e => setShowPasswords(e.target.checked)}
                style={{ accentColor: 'var(--gold-500)' }}
              />
              Show passwords
            </label>

            <Button type="submit" size="lg" loading={loading} style={{ width: '100%', marginTop: 4 }}>
              {loading ? 'Updating...' : 'Update password'}
            </Button>
            <Link to="/login" style={{ textAlign: 'center', fontSize: 12, color: 'var(--text-muted)' }}>
              Back to login
            </Link>
          </form>
        </div>
      </div>
    </div>
  )
}
