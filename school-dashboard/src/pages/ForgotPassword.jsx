// src/pages/ForgotPassword.jsx
import { useState } from 'react'
import { Link } from 'react-router-dom'
import toast from 'react-hot-toast'
import api from '../lib/api'
import { Button, Input } from '../components/ui'

export default function ForgotPassword() {
  const [email, setEmail] = useState('')
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!email) return
    setLoading(true)
    try {
      await api.post('/auth/forgot-password', { email })
      toast.success('If the email exists, reset instructions were sent.')
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Unable to send reset email')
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
            Reset your password
          </h1>
          <p style={{ color: 'var(--text-secondary)', fontSize: 14 }}>
            We’ll email you a secure link to reset your password.
          </p>
        </div>

        <div className="auth-card-panel" style={{
          background: 'var(--navy-900)',
          border: '1px solid var(--border)',
          borderRadius: 'var(--radius-xl)',
          padding: '28px',
          boxShadow: 'var(--shadow-lg)',
        }}>
          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <Input
              label="Email Address"
              type="email"
              placeholder="admin@school.edu.ng"
              value={email}
              onChange={e => setEmail(e.target.value)}
              required
              autoComplete="email"
            />
            <Button type="submit" size="lg" loading={loading} style={{ width: '100%', marginTop: 4 }}>
              {loading ? 'Sending...' : 'Send reset link'}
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
