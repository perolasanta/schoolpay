// src/pages/Settings.jsx
import { useEffect, useState } from 'react'
import { PageHeader, Button, Spinner, Skeleton } from '../components/ui'
import api from '../lib/api'
import ReferralCard from '../components/ReferralCard'

export default function Settings() {
  const [profile, setProfile] = useState(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api.get('/schools/profile')
      .then(res => setProfile(res.data?.data || null))
      .catch(() => setProfile(null))
      .finally(() => setLoading(false))
  }, [])

  const update = (field, value) => {
    setProfile(p => ({ ...p, [field]: value }))
  }

  const save = async () => {
    if (!profile) return
    setSaving(true)
    try {
      const payload = {
        name: profile.name,
        email: profile.email,
        phone: profile.phone,
        address: profile.address,
        state: profile.state,
      }
      const res = await api.patch('/schools/profile', payload)
      setProfile(res.data?.data || profile)
    } finally {
      setSaving(false)
    }
  }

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

  if (loading) {
    return (
      <div className="animate-in">
        <PageHeader title="Settings" subtitle="School profile and referrals" />
        <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <Skeleton width={180} height={12} />
          <Skeleton height={36} />
          <Skeleton width={200} height={12} />
          <Skeleton height={36} />
          <Skeleton width={160} height={12} />
          <Skeleton height={36} />
        </div>
      </div>
    )
  }

  return (
    <div className="animate-in">
      <PageHeader title="Settings" subtitle="School profile and referrals" />

      <div className="card" style={{ marginBottom: 20 }}>
        <h3 style={{ fontSize: 15, marginBottom: 14 }}>School Profile</h3>
        {!profile ? (
          <div style={{ color: 'var(--text-muted)' }}>Profile not available.</div>
        ) : (
          <>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              <label>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>School Name</div>
                <input style={iStyle} value={profile.name || ''} onChange={e => update('name', e.target.value)} />
              </label>
              <label>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>School Email</div>
                <input style={iStyle} value={profile.email || ''} onChange={e => update('email', e.target.value)} />
              </label>
              <label>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Phone</div>
                <input style={iStyle} value={profile.phone || ''} onChange={e => update('phone', e.target.value)} />
              </label>
              <label>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>State</div>
                <input style={iStyle} value={profile.state || ''} onChange={e => update('state', e.target.value)} />
              </label>
            </div>
            <div style={{ marginTop: 12 }}>
              <label>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Address</div>
                <input style={iStyle} value={profile.address || ''} onChange={e => update('address', e.target.value)} />
              </label>
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 14 }}>
              <Button variant="primary" loading={saving} onClick={save}>Save Profile</Button>
            </div>
          </>
        )}
      </div>

      <ReferralCard />
    </div>
  )
}
