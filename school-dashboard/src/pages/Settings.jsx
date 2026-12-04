// src/pages/Settings.jsx
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { PageHeader, Button, Spinner, Skeleton } from '../components/ui'
import api from '../lib/api'
import ReferralCard from '../components/ReferralCard'
import { useAuth } from '../lib/auth'

const verificationSourceLabel = (source) => {
  if (source === 'paystack_resolve') return 'Paystack account resolve'
  if (source === 'manual') return 'Manual (platform admin)'
  return '—'
}

const verificationKeyModeLabel = (mode) => {
  if (mode === 'test') return 'Test'
  if (mode === 'live') return 'Live'
  return '—'
}

const resolveFailureMessage = (reason) => ({
  no_key: 'Bank verification is unavailable right now. You can still save the account for review.',
  invalid_key: 'Bank verification is unavailable with the configured key. You can still save the account.',
  invalid_account: 'Check the bank and 10-digit account number, then try again.',
  lookup_limit_reached: 'The daily bank-lookup limit has been reached. You can still save the account.',
  rate_limit_exceeded: 'Too many lookups were made. Wait a minute before trying again; you can still save.',
  rate_limited: 'The bank verification service is rate limited. You can still save the account.',
  timeout: 'Bank verification timed out. You can still save the account for review.',
  provider_unavailable: 'Bank verification is temporarily unavailable. You can still save the account for review.',
})[reason] || 'Could not verify the account right now. You can still save it for review.'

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
  const [bankForm, setBankForm] = useState({ bank_code: '', account_number: '', bank_name: '', account_name: '' })
  const [bankSaving, setBankSaving] = useState(false)
  const [bankError, setBankError] = useState('')
  const [bankSuccess, setBankSuccess] = useState('')
  const [bankKeyMode, setBankKeyMode] = useState(null)
  const [lookupLimitReached, setLookupLimitReached] = useState(false)
  const [resolvingAccount, setResolvingAccount] = useState(false)
  const [resolvedAccountName, setResolvedAccountName] = useState('')
  const [resolveAccountError, setResolveAccountError] = useState('')
  const resolveRequestRef = useRef(0)
  const resolveAbortRef = useRef(null)

  const cancelPendingResolve = () => {
    resolveRequestRef.current += 1
    resolveAbortRef.current?.abort()
    resolveAbortRef.current = null
    setResolvingAccount(false)
  }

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
    if (!isAdmin) return
    api.get('/schools/bank-account/key-mode')
      .then(res => setBankKeyMode(res.data?.data?.key_mode || null))
      .catch(() => setBankKeyMode(null))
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

  useEffect(() => {
    const requestId = ++resolveRequestRef.current
    const accountNumber = (bankForm.account_number || '').replace(/\D/g, '')
    const shouldResolve = isAdmin && bankKeyMode === 'live' && !lookupLimitReached &&
      Boolean(bankForm.bank_code) && accountNumber.length === 10

    if (!shouldResolve) {
      setResolvingAccount(false)
      return undefined
    }

    const controller = new AbortController()
    resolveAbortRef.current = controller
    const timer = setTimeout(async () => {
      if (requestId !== resolveRequestRef.current) return
      setResolvingAccount(true)
      try {
        const res = await api.post('/bank-account/resolve', {
          bank_code: bankForm.bank_code,
          account_number: accountNumber,
        }, { signal: controller.signal })
        if (requestId !== resolveRequestRef.current) return
        const result = res.data?.data
        if (result?.resolved && result.account_name) {
          setResolvedAccountName(result.account_name)
          setResolveAccountError('')
        } else {
          if (result?.reason === 'lookup_limit_reached') setLookupLimitReached(true)
          setResolvedAccountName('')
          setResolveAccountError(resolveFailureMessage(result?.reason))
        }
      } catch (err) {
        if (controller.signal.aborted || err.code === 'ERR_CANCELED') return
        if (requestId === resolveRequestRef.current) {
          setResolvedAccountName('')
          setResolveAccountError('Could not verify the account right now. You can still save it for review.')
        }
      } finally {
        if (requestId === resolveRequestRef.current) setResolvingAccount(false)
      }
    }, 400)

    return () => {
      clearTimeout(timer)
      controller.abort()
      if (resolveAbortRef.current === controller) resolveAbortRef.current = null
    }
  }, [isAdmin, bankKeyMode, bankForm.bank_code, bankForm.account_number, lookupLimitReached])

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
    const payload = {
      bank_code,
      account_number,
      bank_name: bankForm.bank_name || undefined,
      account_name: bankForm.account_name || undefined,
    }
    const successMessage = (data) => (
      data?.is_verified || data?.verification_status === 'verified'
        ? (data?.account_name ? `Verified: ${data.account_name}` : 'Bank account verified.')
        : data?.verification_reason
          ? `Bank details saved. ${data.verification_reason}`
          : 'Bank details saved. Verification is pending review by SchoolPay support.'
    )
    setBankSaving(true)
    try {
      let res
      if (schoolBank?.id) {
        res = await api.patch('/schools/bank-account', payload)
      } else {
        res = await api.post('/schools/bank-account', payload)
      }
      const data = res.data?.data || null
      setSchoolBank(data)
      setBankSuccess(successMessage(data))
      setBankForm(f => ({ ...f, account_number: '' }))
    } catch (err) {
      if (err.response?.status === 409) {
        try {
          const res = await api.patch('/schools/bank-account', payload)
          const data = res.data?.data || null
          setSchoolBank(data)
          setBankSuccess(successMessage(data))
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

  const bankVerified = Boolean(
    schoolBank?.is_verified || schoolBank?.verification_status === 'verified'
  )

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
        <h3 style={{ fontSize: 15, marginBottom: 10 }}>Online Payments</h3>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
          <div style={{ fontSize: 13, color: 'var(--text-secondary)', maxWidth: 560 }}>
            Card and USSD payments through Paystack. Only SchoolPay can change this setting;
            checkout also requires the platform payment switch to be on and a verified bank account.
            Cash and bank transfers continue to work when online payments are unavailable.
          </div>
          <span style={{
            padding: '4px 10px', borderRadius: 999, fontSize: 11, fontWeight: 600,
            background: profile?.online_payments_enabled ? 'rgba(34,197,94,0.15)' : 'rgba(148,163,184,0.12)',
            color: profile?.online_payments_enabled ? 'var(--success)' : 'var(--text-muted)',
          }}>
            {profile?.online_payments_enabled ? 'Enabled' : 'Disabled'}
          </span>
        </div>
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
        <h3 style={{ fontSize: 15, marginBottom: 14 }}>Bank Account & Verification</h3>
        {!isAdmin ? (
          <div style={{ color: 'var(--text-muted)' }}>
            Only school admins can update payout bank details.
          </div>
        ) : schoolBankLoading ? (
          <div style={{ color: 'var(--text-muted)' }}>Loading bank account…</div>
        ) : (
          <>
            {schoolBank ? (
              <div style={{ marginBottom: 10 }}>
                <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                  Current: <strong style={{ color: 'var(--text-primary)' }}>{schoolBank.bank_name}</strong> ·{' '}
                  {schoolBank.account_name} · {schoolBank.account_number_masked}{' '}
                  {bankVerified ? (
                    <span style={{ marginLeft: 8, padding: '2px 8px', borderRadius: 999, background: 'rgba(34,197,94,0.15)', color: 'var(--success)', fontSize: 11, fontWeight: 600 }}>
                      Verified
                    </span>
                  ) : (
                    <span style={{ marginLeft: 8, padding: '2px 8px', borderRadius: 999, background: 'rgba(245,158,11,0.15)', color: 'var(--warning)', fontSize: 11, fontWeight: 600 }}>
                      Unverified, pending review
                    </span>
                  )}
                </div>
                <div className="responsive-form-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, marginTop: 10, fontSize: 12 }}>
                  <div style={{ color: 'var(--text-muted)' }}>
                    Status: <strong style={{ color: 'var(--text-primary)' }}>{bankVerified ? 'Verified' : 'Unverified'}</strong>
                  </div>
                  <div style={{ color: 'var(--text-muted)' }}>
                    Source: <strong style={{ color: 'var(--text-primary)' }}>{verificationSourceLabel(schoolBank.verification_source)}</strong>
                  </div>
                  <div style={{ color: 'var(--text-muted)' }}>
                    Resolved account name: <strong style={{ color: 'var(--text-primary)' }}>{schoolBank.account_name || '—'}</strong>
                  </div>
                  <div style={{ color: 'var(--text-muted)' }}>
                    Key mode: <strong style={{ color: 'var(--text-primary)' }}>{verificationKeyModeLabel(schoolBank.verification_key_mode)}</strong>
                  </div>
                </div>
                {schoolBank.verification_key_mode === 'test' && bankVerified && (
                  <div role="alert" style={{
                    marginTop: 10,
                    padding: '12px 14px',
                    borderRadius: 'var(--radius-sm)',
                    border: '2px solid var(--warning)',
                    background: 'rgba(245,158,11,0.20)',
                    color: 'var(--warning)',
                    fontSize: 13,
                    fontWeight: 700,
                    lineHeight: 1.5,
                  }}>
                    ⚠ VERIFIED WITH TEST KEY — this is not a live verification.
                    Re-verify this account when a live Paystack key is configured.
                  </div>
                )}
                {!bankVerified && schoolBank.verification_reason && (
                  <div style={{
                    marginTop: 10,
                    padding: '10px 12px',
                    borderRadius: 'var(--radius-sm)',
                    border: '1px solid rgba(245,158,11,0.35)',
                    background: 'rgba(245,158,11,0.10)',
                    color: 'var(--warning)',
                    fontSize: 12,
                    lineHeight: 1.5,
                  }}>
                    {schoolBank.verification_reason}
                  </div>
                )}
              </div>
            ) : (
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 10 }}>
                No payout account set up yet.
              </div>
            )}
            {bankKeyMode !== 'live' && (
              <div role="status" aria-live="polite" style={{
                marginBottom: 12,
                padding: '10px 12px',
                borderRadius: 'var(--radius-sm)',
                background: 'rgba(245,158,11,0.10)',
                border: '1px solid rgba(245,158,11,0.30)',
                color: 'var(--text-secondary)',
                fontSize: 12,
                lineHeight: 1.5,
                overflowWrap: 'anywhere',
              }}>
                Your account will be saved and verified by the SchoolPay team.
                {bankKeyMode === 'test' && <span> Automatic account-name lookup is disabled in test mode to preserve the limited test lookup allowance.</span>}
                {lookupLimitReached && <span> The daily bank-lookup limit has been reached.</span>}
              </div>
            )}
            <div className="responsive-form-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 220px), 1fr))', gap: 12, marginBottom: 10 }}>
              <label>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Bank</div>
                <select
                  id="school-bank-code"
                  value={bankForm.bank_code}
                  onChange={e => {
                    const selected = bankList.find(b => b.code === e.target.value)
                    cancelPendingResolve()
                    setResolvedAccountName('')
                    setResolveAccountError('')
                    setBankForm(f => ({ ...f, bank_code: e.target.value, bank_name: selected?.name || '' }))
                  }}
                  style={{ ...iStyle, cursor: 'pointer' }}
                  disabled={bankListLoading}
                  aria-describedby="school-bank-lookup-guidance"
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
                  id="school-bank-account-number"
                  style={iStyle}
                  value={bankForm.account_number}
                  onChange={e => {
                    cancelPendingResolve()
                    setResolvedAccountName('')
                    setResolveAccountError('')
                    setBankForm(f => ({ ...f, account_number: e.target.value.replace(/\D/g, '').slice(0, 10) }))
                  }}
                  placeholder="10-digit NUBAN"
                  type="tel"
                  inputMode="numeric"
                  autoComplete="off"
                  maxLength={10}
                  aria-invalid={Boolean(resolveAccountError)}
                  aria-describedby="school-bank-lookup-guidance bank-resolve-status"
                />
                <div id="school-bank-lookup-guidance" style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 5 }}>
                  {bankKeyMode === 'live'
                    ? 'With a live key, account-name lookup starts after you choose a bank and enter 10 digits.'
                    : 'You can save these details without an automatic lookup.'}
                </div>
                {resolvingAccount && (
                  <div id="bank-resolve-status" role="status" aria-live="polite" style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 6 }}>Checking the account name…</div>
                )}
                {resolvedAccountName && !resolvingAccount && (
                  <div id="bank-resolve-status" role="status" aria-live="polite" style={{ fontSize: 12, color: 'var(--success)', marginTop: 6, fontWeight: 600, overflowWrap: 'anywhere' }}>
                    ✓ {resolvedAccountName}
                  </div>
                )}
                {resolveAccountError && !resolvingAccount && (
                  <div id="bank-resolve-status" role="alert" aria-live="assertive" style={{ fontSize: 11, color: 'var(--danger)', marginTop: 6, overflowWrap: 'anywhere' }}>
                    ✗ {resolveAccountError}
                  </div>
                )}
              </label>
              <label>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Account Name (optional)</div>
                <input
                  style={iStyle}
                  value={bankForm.account_name}
                  onChange={e => setBankForm(f => ({ ...f, account_name: e.target.value }))}
                  placeholder="Name on the bank account"
                />
              </label>
              {!bankListLoading && bankList.length === 0 && (
                <label>
                  <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>Bank Name</div>
                  <input
                    style={iStyle}
                    value={bankForm.bank_name}
                    onChange={e => setBankForm(f => ({ ...f, bank_name: e.target.value }))}
                    placeholder="e.g. Guaranty Trust Bank"
                  />
                </label>
              )}
            </div>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 10 }}>
              Account name is shown to parents for bank transfers until SchoolPay verifies the account.
            </div>
            {bankError && (
              <div style={{ fontSize: 11, color: 'var(--danger)', marginBottom: 8 }}>{bankError}</div>
            )}
            {bankSuccess && (
              <div style={{ fontSize: 11, color: 'var(--success)', marginBottom: 8 }}>{bankSuccess}</div>
            )}
            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <Button variant="primary" loading={bankSaving} onClick={saveSchoolBank}>
                Save Bank Account
              </Button>
            </div>
          </>
        )}
      </div>

      <ReferralCard />
    </div>
  )
}
