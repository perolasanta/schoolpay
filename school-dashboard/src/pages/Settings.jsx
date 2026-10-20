// src/pages/Settings.jsx
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { PageHeader, Button, Spinner, Skeleton } from '../components/ui'
import api from '../lib/api'
import ReferralCard from '../components/ReferralCard'
import { useAuth } from '../lib/auth'

export default function Settings() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const isAdmin = user?.role === 'school_admin'
  const [profile, setProfile] = useState(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [bankList, setBankList] = useState([])
  const [bankListLoading, setBankListLoading] = useState(false)
  const [schoolBank, setSchoolBank] = useState(null)
  const [schoolBankLoading, setSchoolBankLoading] = useState(false)
  const [bankForm, setBankForm] = useState({ bank_code: '', account_number: '' })
  const [bankSaving, setBankSaving] = useState(false)
  const [bankError, setBankError] = useState('')
  const [bankSuccess, setBankSuccess] = useState('')

  useEffect(() => {
    api.get('/schools/profile')
      .then(res => setProfile(res.data?.data || null))
      .catch(() => setProfile(null))
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    if (!isAdmin) return
    const load = async () => {
      setSchoolBankLoading(true)
      try {
        const res = await api.get('/schools/bank-account')
        setSchoolBank(res.data?.data || null)
      } catch {
        setSchoolBank(null)
      } finally {
        setSchoolBankLoading(false)
      }
    }
    load()
  }, [isAdmin])

  useEffect(() => {
    if (!isAdmin || bankList.length) return
    const loadBanks = async () => {
      setBankListLoading(true)
      try {
        const res = await api.get('/schools/bank-account/banks')
        setBankList(res.data?.data || [])
      } catch {
        setBankList([])
      } finally {
        setBankListLoading(false)
      }
    }
    loadBanks()
  }, [isAdmin, bankList.length])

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
        require_transfer_approval: Boolean(profile.require_transfer_approval),
      }
      const res = await api.patch('/schools/profile', payload)
      setProfile(res.data?.data || profile)
    } finally {
      setSaving(false)
    }
  }

  const saveSchoolBank = async () => {
    setBankError('')
    setBankSuccess('')
    const bank_code = bankForm.bank_code
    const account_number = (bankForm.account_number || '').replace(/\D/g, '')
    if (!bank_code || account_number.length !== 10) {
      setBankError('Select a bank and enter a valid 10-digit account number.')
      return
    }
    setBankSaving(true)
    try {
      let res
      if (schoolBank?.id) {
        res = await api.patch('/schools/bank-account', { bank_code, account_number })
      } else {
        res = await api.post('/schools/bank-account', { bank_code, account_number })
      }
      const data = res.data?.data || null
      setSchoolBank(data)
      setBankSuccess(data?.account_name ? `Verified: ${data.account_name}` : 'Bank account verified.')
      setBankForm(f => ({ ...f, account_number: '' }))
    } catch (err) {
      if (err.response?.status === 409) {
        try {
          const res = await api.patch('/schools/bank-account', { bank_code, account_number })
          const data = res.data?.data || null
          setSchoolBank(data)
          setBankSuccess(data?.account_name ? `Verified: ${data.account_name}` : 'Bank account verified.')
          setBankForm(f => ({ ...f, account_number: '' }))
        } catch (updateErr) {
          setBankError(updateErr.response?.data?.detail || 'Could not verify this account.')
        }
      } else {
        setBankError(err.response?.data?.detail || 'Could not verify this account.')
      }
    } finally {
      setBankSaving(false)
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
            <div className="responsive-form-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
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
            {isAdmin && (
              <label style={{ display: 'flex', alignItems: 'flex-start', gap: 10, marginTop: 16, padding: 14, border: '1px solid var(--border)', borderRadius: 'var(--radius-md)', cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={Boolean(profile.require_transfer_approval)}
                  onChange={e => update('require_transfer_approval', e.target.checked)}
                />
                <span>
                  <strong style={{ display: 'block', fontSize: 13, marginBottom: 4 }}>Require approval for transfers recorded by staff</strong>
                  <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>When on, every bank transfer waits in Pending Approvals, and the person who recorded it cannot approve it. Needs at least two staff accounts.</span>
                </span>
              </label>
            )}
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 14 }}>
              <Button variant="primary" loading={saving} onClick={save}>Save Profile</Button>
            </div>
          </>
        )}
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <h3 style={{ fontSize: 15, marginBottom: 10 }}>Account Security</h3>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
          <div style={{ color: 'var(--text-secondary)', fontSize: 13, maxWidth: 520 }}>
            Update your password regularly to keep the account secure.
          </div>
          <Button variant="secondary" onClick={() => navigate('/change-password', { state: { forced: false } })}>
            Change Password
          </Button>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <h3 style={{ fontSize: 15, marginBottom: 14 }}>Bank Account (Paystack Subaccount)</h3>
        {!isAdmin ? (
          <div style={{ color: 'var(--text-muted)' }}>
            Only school admins can update payout bank details.
          </div>
        ) : schoolBankLoading ? (
          <div style={{ color: 'var(--text-muted)' }}>Loading bank account…</div>
        ) : (
          <>
            {schoolBank ? (
              <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 10 }}>
                Current: <strong style={{ color: 'var(--text-primary)' }}>{schoolBank.bank_name}</strong> ·{' '}
                {schoolBank.account_name} · {schoolBank.account_number_masked}{' '}
                {schoolBank.is_verified ? (
                  <span style={{ marginLeft: 8, padding: '2px 8px', borderRadius: 999, background: 'rgba(34,197,94,0.15)', color: 'var(--success)', fontSize: 11, fontWeight: 600 }}>
                    Verified
                  </span>
                ) : (
                  <span style={{ marginLeft: 8, padding: '2px 8px', borderRadius: 999, background: 'rgba(245,158,11,0.15)', color: 'var(--warning)', fontSize: 11, fontWeight: 600 }}>
                    Pending
                  </span>
                )}
              </div>
            ) : (
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 10 }}>
                No payout account set up yet.
              </div>
            )}
            <div className="responsive-form-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, marginBottom: 10 }}>
              <label>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Bank</div>
                <select
                  value={bankForm.bank_code}
                  onChange={e => setBankForm(f => ({ ...f, bank_code: e.target.value }))}
                  style={{ ...iStyle, cursor: 'pointer' }}
                  disabled={bankListLoading}
                >
                  <option value="">{bankListLoading ? 'Loading banks…' : 'Select a bank'}</option>
                  {bankList.map(b => (
                    <option key={b.code} value={b.code}>{b.name}</option>
                  ))}
                </select>
              </label>
              <label>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Account Number</div>
                <input
                  style={iStyle}
                  value={bankForm.account_number}
                  onChange={e => setBankForm(f => ({ ...f, account_number: e.target.value }))}
                  placeholder="10-digit NUBAN"
                />
              </label>
            </div>
            {bankError && (
              <div style={{ fontSize: 11, color: 'var(--danger)', marginBottom: 8 }}>{bankError}</div>
            )}
            {bankSuccess && (
              <div style={{ fontSize: 11, color: 'var(--success)', marginBottom: 8 }}>{bankSuccess}</div>
            )}
            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <Button variant="primary" loading={bankSaving} onClick={saveSchoolBank}>
                Verify & Save Bank
              </Button>
            </div>
          </>
        )}
      </div>

      <ReferralCard />
    </div>
  )
}
