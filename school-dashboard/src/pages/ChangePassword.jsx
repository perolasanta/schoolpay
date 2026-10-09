// src/pages/ChangePassword.jsx
import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import toast from 'react-hot-toast'
import api from '../lib/api'
import { Button, Input } from '../components/ui'
import { useAuth } from '../lib/auth'

export default function ChangePassword() {
  const navigate = useNavigate()
  const location = useLocation()
  const { mustChangePassword, refreshPasswordStatus } = useAuth()
  const isForced = location.state?.forced || mustChangePassword

  const [form, setForm] = useState({
    current_password: '',
    new_password: '',
    confirm_password: '',
  })
  const [loading, setLoading] = useState(false)
  const [showPasswords, setShowPasswords] = useState(false)

  const handleSubmit = async (e) => {
    e.preventDefault()

    if (form.new_password !== form.confirm_password) {
      toast.error('New passwords do not match')
      return
    }
    if (form.new_password.length < 8) {
      toast.error('Password must be at least 8 characters')
      return
    }
    if (form.new_password === form.current_password) {
      toast.error('New password must be different from current password')
      return
    }

    setLoading(true)
    try {
      await api.post('/auth/change-password', form)
      await refreshPasswordStatus()
      toast.success('Password updated successfully')
      navigate('/dashboard')
    } catch (err) {
      const msg = err.response?.data?.detail || 'Failed to change password'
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

      <div className="animate-in auth-card" style={{ width: '100%', maxWidth: 480, position: 'relative', zIndex: 1 }}>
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
            {isForced ? 'Set your password' : 'Change your password'}
          </h1>
          <p style={{ color: 'var(--text-secondary)', fontSize: 14 }}>
            {isForced
              ? 'Your account was created with a temporary password. Please set a new one to continue.'
              : 'Keep your account secure by updating your password.'}
          </p>
        </div>

        <div className="auth-card-panel" style={{
          background: 'var(--navy-900)',
          border: '1px solid var(--border)',
          borderRadius: 'var(--radius-xl)',
          padding: '28px',
          boxShadow: 'var(--shadow-lg)',
        }}>
          {isForced && (
            <div style={{
              background: 'rgba(212,168,67,0.08)',
              border: '1px solid rgba(212,168,67,0.25)',
              borderRadius: 12,
              padding: 12,
              marginBottom: 18,
              color: 'var(--gold-400)',
              fontSize: 13,
            }}>
              For your security, you must change your initial password before continuing.
            </div>
          )}

          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <Input
              label="Current Password"
              type={showPasswords ? 'text' : 'password'}
              placeholder={isForced ? 'Enter the password we sent you' : 'Current password'}
              value={form.current_password}
              onChange={e => setForm(f => ({ ...f, current_password: e.target.value }))}
              required
              autoComplete="current-password"
            />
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

            <Button type="submit" size="lg" loading={loading} style={{ width: '100%', marginTop: 6 }}>
              {loading ? 'Updating password...' : 'Update password'}
            </Button>

            {!isForced && (
              <Button
                type="button"
                variant="ghost"
                onClick={() => navigate(-1)}
                style={{ width: '100%' }}
              >
                Cancel
              </Button>
            )}
          </form>
        </div>

        <p style={{ textAlign: 'center', marginTop: 20, fontSize: 12, color: 'var(--text-muted)' }}>
          SchoolPay — Secure access for school finance teams
        </p>
      </div>
    </div>
  )
}
