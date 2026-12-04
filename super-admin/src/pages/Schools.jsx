// src/pages/Schools.jsx
import { useState, useEffect, useCallback } from 'react'
import { Search, CheckCircle, XCircle, Eye, Plus, Building2 } from 'lucide-react'
import { PageHeader, Button, Modal, EmptyState, Spinner, TableSkeleton, Skeleton } from '../components/ui'
import api, { fmt, fmtDate } from '../lib/api'
import { useAuth } from '../lib/auth'
import toast from 'react-hot-toast'

const NIGERIAN_STATES = [
  'Abia','Adamawa','Akwa Ibom','Anambra','Bauchi','Bayelsa','Benue','Borno',
  'Cross River','Delta','Ebonyi','Edo','Ekiti','Enugu','FCT - Abuja','Gombe',
  'Imo','Jigawa','Kaduna','Kano','Katsina','Kebbi','Kogi','Kwara',
  'Lagos','Nasarawa','Niger','Ogun','Ondo','Osun','Oyo','Plateau',
  'Rivers','Sokoto','Taraba','Yobe','Zamfara',
]

const EMPTY_FORM = {
  name: '', subdomain: '', email: '', phone: '', address: '', state: '',
  minimum_billing_floor: 100,
  admin_name: '', admin_email: '', admin_password: '',
  start_trial: true, referred_by_subdomain: '',
  bank_code: '', account_number: '', bank_name: '', account_name: '',
  termii_api_key: '', termii_sender_id: '',
  referral_code: '',
}

function slugify(name) {
  return name.toLowerCase().replace(/[^a-z0-9]/g, '-').replace(/-+/g, '-').replace(/^-|-$/g, '')
}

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

const bankAccountIsVerified = (bank) => Boolean(bank?.is_verified) &&
  (bank?.verification_status == null || bank.verification_status === 'verified')

function formatCountdown(targetIso, nowMs) {
  if (!targetIso) return null
  const target = new Date(targetIso).getTime()
  if (!Number.isFinite(target)) return null
  const diffMs = target - nowMs
  if (diffMs <= 0) return { text: 'Reset due', due: true }
  const totalSeconds = Math.floor(diffMs / 1000)
  const days = Math.floor(totalSeconds / 86400)
  const hours = Math.floor((totalSeconds % 86400) / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  const seconds = totalSeconds % 60
  const parts = []
  if (days > 0) parts.push(`${days}d`)
  parts.push(`${String(hours).padStart(2, '0')}h`)
  parts.push(`${String(minutes).padStart(2, '0')}m`)
  if (days === 0) parts.push(`${String(seconds).padStart(2, '0')}s`)
  return { text: parts.join(' '), due: false }
}

export default function Schools() {
  const { user } = useAuth()
  const isPlatformAdmin = user?.role === 'platform_admin'
  const [schools, setSchools]         = useState([])
  const [loading, setLoading]         = useState(true)
  const [search, setSearch]           = useState('')
  const [statusFilter, setStatus]     = useState('')
  const [detail, setDetail]           = useState(null)
  const [detailData, setDetailData]   = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [actionLoading, setActionLoading] = useState(null)
  const [onlineLoading, setOnlineLoading] = useState(null)
  const [verifyLoading, setVerifyLoading] = useState(null)
  const [demoResetLoading, setDemoResetLoading] = useState(null)
  const [demoSeedLoading, setDemoSeedLoading] = useState(false)
  const [nowMs, setNowMs]             = useState(() => Date.now())

  // Onboarding modal state
  const [showOnboard, setShowOnboard] = useState(false)
  const [form, setForm]               = useState(EMPTY_FORM)
  const [submitting, setSubmitting]   = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const [bankList, setBankList]       = useState([])
  const [bankListLoading, setBankListLoading] = useState(false)
  const [resolvingAccount, setResolvingAccount] = useState(false)
  const [resolvedAccountName, setResolvedAccountName] = useState('')
  const [resolveAccountError, setResolveAccountError] = useState('')
  const [lastResolvedKey, setLastResolvedKey] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const params = new URLSearchParams()
      if (statusFilter) params.set('status_filter', statusFilter)
      if (search) params.set('search', search)
      const res = await api.get(`/platform/schools?${params}`)
      setSchools(res.data.data || [])
    } catch { setSchools([]) }
    finally { setLoading(false) }
  }, [search, statusFilter])

  useEffect(() => { load() }, [load])
  useEffect(() => {
    const t = setInterval(() => setNowMs(Date.now()), 1000)
    return () => clearInterval(t)
  }, [])

  useEffect(() => {
    if (!showOnboard || bankList.length) return
    const loadBanks = async () => {
      setBankListLoading(true)
      try {
        const res = await api.get('/platform/banks')
        setBankList(res.data?.data || [])
      } catch {
        setBankList([])
      } finally {
        setBankListLoading(false)
      }
    }
    loadBanks()
  }, [showOnboard, bankList.length])

  const [searchInput, setSearchInput] = useState('')
  useEffect(() => {
    const t = setTimeout(() => setSearch(searchInput), 400)
    return () => clearTimeout(t)
  }, [searchInput])

  const openDetail = async (school) => {
    setDetail(school)
    setDetailLoading(true)
    try {
      const res = await api.get(`/platform/schools/${school.id}`)
      setDetailData(res.data)
    } catch { setDetailData(null) }
    finally { setDetailLoading(false) }
  }

  const handleActivate = async (schoolId) => {
    setActionLoading(schoolId)
    try {
      await api.post(`/platform/schools/${schoolId}/activate`)
      toast.success('School activated')
      load()
      if (detail?.id === schoolId) setDetail(d => ({ ...d, subscription_status: 'active' }))
    } catch (err) { toast.error(err.response?.data?.detail || 'Failed') }
    finally { setActionLoading(null) }
  }

  const handleSuspend = async (schoolId) => {
    if (!window.confirm('Suspend this school? They will lose access to financial features.')) return
    setActionLoading(schoolId)
    try {
      await api.post(`/platform/schools/${schoolId}/suspend`)
      toast.success('School suspended')
      load()
      if (detail?.id === schoolId) setDetail(d => ({ ...d, subscription_status: 'suspended' }))
    } catch (err) { toast.error(err.response?.data?.detail || 'Failed') }
    finally { setActionLoading(null) }
  }

  const handleToggleOnline = async (schoolId, nextEnabled) => {
    const bank = detailData?.bank_account
    const bankVerified = bankAccountIsVerified(bank)
    const confirmation = nextEnabled
      ? bankVerified
        ? 'Enable online payments (Paystack) for this school?'
        : 'Warning: this school’s bank account is unverified. Enabling the platform flag will not make checkout available until the bank is verified. Enable the platform flag anyway?'
      : 'Disable online payments (Paystack) for this school?'
    if (!window.confirm(confirmation)) return

    setOnlineLoading(schoolId)
    try {
      await api.post(`/platform/schools/${schoolId}/online-payments`, { enabled: nextEnabled })
      toast.success(nextEnabled ? 'Online payments platform flag enabled' : 'Online payments disabled')
      setDetailData(prev => prev ? {
        ...prev,
        school: { ...prev.school, online_payments_enabled: nextEnabled },
        effective_online_payments_enabled: Boolean(
          nextEnabled && prev.paystack_enabled && bankVerified
        ),
      } : prev)
      load()
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to update online payments')
    } finally {
      setOnlineLoading(null)
    }
  }

  const handleVerifyBank = async (schoolId) => {
    const currentName = detailData?.bank_account?.account_name || ''
    const accountName = window.prompt(
      'Account name to show to parents (optional):',
      currentName === 'Pending verification' ? '' : currentName
    )
    if (accountName === null) return
    setVerifyLoading(schoolId)
    try {
      await api.post(`/platform/schools/${schoolId}/bank-account/verify`, {
        account_name: accountName.trim() || undefined,
        note: 'Manually verified by platform admin',
      })
      toast.success('Bank account marked as verified')
      if (detail) await openDetail(detail)
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to verify bank account')
    } finally {
      setVerifyLoading(null)
    }
  }

  const handleResetDemo = async (schoolId) => {
    if (!window.confirm('Reset this demo school to the original seed data?')) return
    setDemoResetLoading(schoolId)
    try {
      await api.post(`/platform/schools/${schoolId}/demo/reset`)
      toast.success('Demo school reset')
      await load()
      if (detail?.id === schoolId) await openDetail(detail)
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to reset demo school')
    } finally {
      setDemoResetLoading(null)
    }
  }

  const handleSeedDemo = async () => {
    if (!window.confirm('Create the demo school and seed demo data?')) return
    setDemoSeedLoading(true)
    try {
      await api.post('/platform/schools/demo/seed')
      toast.success('Demo school seeded')
      load()
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to seed demo school')
    } finally {
      setDemoSeedLoading(false)
    }
  }
  const handleFormChange = (field, value) => {
    setForm(prev => {
      const next = { ...prev, [field]: value }
      // Auto-suggest subdomain from school name
      if (field === 'name' && !prev.subdomain_manually_set) {
        next.subdomain = slugify(value)
      }
      return next
    })
  }

  const normalizeAccountNumber = (value) => (value || '').replace(/\D/g, '').slice(0, 10)

  const triggerAccountResolve = async (bankCode, accountNumber) => {
    const acct = normalizeAccountNumber(accountNumber)
    if (!bankCode || acct.length !== 10) return
    const key = `${bankCode}:${acct}`
    if (key === lastResolvedKey) return

    setResolvingAccount(true)
    setResolvedAccountName('')
    setResolveAccountError('')
    try {
      const res = await api.get('/platform/banks/resolve', {
        params: { account_number: acct, bank_code: bankCode },
      })
      const name = res.data?.data?.account_name || ''
      if (name) {
        setResolvedAccountName(name)
      } else {
        setResolveAccountError('Could not verify account. Check number and bank.')
      }
      setLastResolvedKey(key)
    } catch (err) {
      setResolveAccountError(err.response?.data?.detail || 'Could not verify account. Please try again.')
      setLastResolvedKey(key)
    } finally {
      setResolvingAccount(false)
    }
  }

  const handleSubdomainChange = (value) => {
    setForm(prev => ({ ...prev, subdomain: slugify(value), subdomain_manually_set: true }))
  }

  const handleSubmit = async () => {
    // Validation
    if (!form.name.trim()) return toast.error('School name is required')
    if (!form.subdomain.trim()) return toast.error('Subdomain is required')
    if (!form.email.trim()) return toast.error('School email is required')
    if (!form.admin_name.trim()) return toast.error('Admin name is required')
    if (!form.admin_email.trim()) return toast.error('Admin email is required')
    if (!form.admin_password || form.admin_password.length < 8)
      return toast.error('Password must be at least 8 characters')

    setSubmitting(true)
    try {
      const payload = { ...form }
      delete payload.subdomain_manually_set
      if (!payload.referred_by_subdomain) delete payload.referred_by_subdomain
      if (!payload.referral_code) delete payload.referral_code

      const res = await api.post('/platform/schools', payload)
      const data = res.data

      toast.success(`${data.school_name} onboarded! Admin: ${form.admin_email}`)
      setShowOnboard(false)
      setForm(EMPTY_FORM)
      load()
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Onboarding failed. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  const iStyle = {
    width: '100%', background: 'var(--navy-800)', border: '1px solid var(--border)',
    borderRadius: 'var(--radius-sm)', padding: '9px 12px', color: 'var(--text-primary)',
    outline: 'none', fontSize: 14, boxSizing: 'border-box',
  }
  const lStyle = { fontSize: 12, color: 'var(--text-muted)', marginBottom: 5, display: 'block', fontWeight: 500 }
  const rowStyle = { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }
  const sectionHead = { fontSize: 11, fontWeight: 700, color: 'var(--gold-400)', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 12, marginTop: 8 }

  const STATUS_OPTS = ['', 'active', 'trial', 'suspended', 'cancelled']

  return (
    <div className="animate-in">
      <PageHeader
        title="All Schools"
        subtitle={`${schools.length} schools on the platform`}
        action={isPlatformAdmin ? (
          <div className="platform-action-row" style={{ display: 'flex', gap: 8 }}>
            <Button variant="ghost" loading={demoSeedLoading} onClick={handleSeedDemo}>
              Seed Demo
            </Button>
            <Button variant="primary" onClick={() => setShowOnboard(true)}>
              <Plus size={14} /> Add School
            </Button>
          </div>
        ) : null}
      />

      {/* Filters */}
      <div className="platform-filter-toolbar" style={{ display: 'flex', gap: 12, marginBottom: 20, flexWrap: 'wrap' }}>
        <div style={{ flex: 1, minWidth: 220, position: 'relative' }}>
          <Search size={14} style={{ position: 'absolute', left: 11, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)', pointerEvents: 'none' }} />
          <input placeholder="Search by name or subdomain…" value={searchInput} onChange={e => setSearchInput(e.target.value)}
            style={{ width: '100%', background: 'var(--navy-800)', border: '1px solid var(--border)', borderRadius: 'var(--radius-sm)', padding: '9px 14px 9px 32px', color: 'var(--text-primary)', outline: 'none', fontSize: 14 }} />
        </div>
        <select value={statusFilter} onChange={e => setStatus(e.target.value)}
          style={{ background: 'var(--navy-800)', border: '1px solid var(--border)', borderRadius: 'var(--radius-sm)', padding: '9px 14px', color: 'var(--text-primary)', outline: 'none', cursor: 'pointer' }}>
          {STATUS_OPTS.map(s => <option key={s} value={s}>{s || 'All statuses'}</option>)}
        </select>
      </div>

      {/* Table */}
      <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
        {loading ? (
          <TableSkeleton columns={7} rows={8} />
        ) : schools.length === 0 ? (
          <EmptyState icon="🏫" title="No schools yet" description="Click 'Add School' to onboard your first school." />
        ) : (
          <div className="table-wrap">
            <table className="stacked-table">
              <thead>
                <tr>
                  <th>School</th>
                  <th>Subdomain</th>
                  <th>State</th>
                  <th>Students</th>
                  <th>Current Sub</th>
                  <th>Status</th>
                  <th>Joined</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {schools.map(sc => {
                  const isLoading = actionLoading === sc.id
                  const sub = sc.latest_subscription
                  const countdown = sc.mode === 'demo' ? formatCountdown(sc.demo_expires_at, nowMs) : null
                  return (
                    <tr key={sc.id}>
                      <td data-label="School">
                        <div style={{ fontWeight: 500 }}>{sc.name}</div>
                        {sc.mode === 'demo' && (
                          <div style={{ marginTop: 6, display: 'flex', flexDirection: 'column', gap: 4 }}>
                            <span className="badge badge-demo">demo</span>
                            <span style={{ fontSize: 11, color: countdown?.due ? 'var(--danger)' : 'var(--text-muted)' }}>
                              Next reset: {countdown?.text || '—'}
                            </span>
                          </div>
                        )}
                        <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{sc.email}</div>
                      </td>
                      <td data-label="Subdomain"><code style={{ fontSize: 12, color: 'var(--gold-400)', background: 'rgba(212,168,67,0.08)', padding: '2px 6px', borderRadius: 4 }}>{sc.subdomain}</code></td>
                      <td data-label="State" style={{ fontSize: 12, color: 'var(--text-muted)' }}>{sc.state || '—'}</td>
                      <td data-label="Students" style={{ fontWeight: 600 }}>{sc.active_students}</td>
                      <td data-label="Current Sub" style={{ fontSize: 12 }}>
                        {sub ? (
                          <div>
                            <div style={{ color: 'var(--text-secondary)' }}>{sub.term_label}</div>
                            <div style={{ color: 'var(--gold-400)', fontWeight: 600 }}>{fmt(sub.amount_due)}</div>
                          </div>
                        ) : <span style={{ color: 'var(--text-muted)' }}>—</span>}
                      </td>
                      <td data-label="Status"><span className={`badge badge-${sc.subscription_status}`}>{sc.subscription_status}</span></td>
                      <td data-label="Joined" style={{ fontSize: 12, color: 'var(--text-muted)' }}>{fmtDate(sc.created_at)}</td>
                      <td data-label="Actions">
                        <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                          <Button size="sm" variant="ghost" onClick={() => openDetail(sc)} title="View detail">
                            <Eye size={13} />
                          </Button>
                          {isPlatformAdmin && (sc.subscription_status === 'suspended' ? (
                            <Button size="sm" variant="success" loading={isLoading} onClick={() => handleActivate(sc.id)}>
                              <CheckCircle size={12} /> Activate
                            </Button>
                          ) : (
                            <Button size="sm" variant="danger" loading={isLoading} onClick={() => handleSuspend(sc.id)}>
                              <XCircle size={12} /> Suspend
                            </Button>
                          ))}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* ── ONBOARD SCHOOL MODAL ─────────────────────────── */}
      {showOnboard && (
        <Modal title="Onboard New School" onClose={() => { setShowOnboard(false); setForm(EMPTY_FORM) }} width={620}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>

            {/* School Info */}
            <div style={sectionHead}>🏫 School Information</div>

            <div>
              <label style={lStyle}>School Name *</label>
              <input style={iStyle} value={form.name} onChange={e => handleFormChange('name', e.target.value)} placeholder="e.g. Bright Future Academy" />
            </div>

            <div className="platform-settings-grid" style={rowStyle}>
              <div>
                <label style={lStyle}>Subdomain * <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(schoolpay.com.ng/pay/...)</span></label>
                <input style={iStyle} value={form.subdomain} onChange={e => handleSubdomainChange(e.target.value)} placeholder="e.g. brightfuture" />
              </div>
              <div>
                <label style={lStyle}>School Email *</label>
                <input style={iStyle} type="email" value={form.email} onChange={e => handleFormChange('email', e.target.value)} placeholder="admin@school.com" />
              </div>
            </div>

            <div className="platform-settings-grid" style={rowStyle}>
              <div>
                <label style={lStyle}>Phone</label>
                <input style={iStyle} value={form.phone} onChange={e => handleFormChange('phone', e.target.value)} placeholder="08012345678" />
              </div>
              <div>
                <label style={lStyle}>State</label>
                <select style={iStyle} value={form.state} onChange={e => handleFormChange('state', e.target.value)}>
                  <option value="">Select state…</option>
                  {NIGERIAN_STATES.map(s => <option key={s} value={s}>{s}</option>)}
                </select>
              </div>
            </div>

            <div>
              <label style={lStyle}>Address</label>
              <input style={iStyle} value={form.address} onChange={e => handleFormChange('address', e.target.value)} placeholder="School street address" />
            </div>

            <div className="platform-settings-grid" style={rowStyle}>
              <div>
                <label style={lStyle}>Min. Billing Floor <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(students)</span></label>
                <input style={iStyle} type="number" min={50} value={form.minimum_billing_floor} onChange={e => handleFormChange('minimum_billing_floor', parseInt(e.target.value) || 100)} />
              </div>
              <div>
                <label style={lStyle}>Referred By <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(subdomain, optional)</span></label>
                <input style={iStyle} value={form.referred_by_subdomain} onChange={e => handleFormChange('referred_by_subdomain', e.target.value)} placeholder="e.g. referringschool" />
              </div>
            </div>
            <div>
              <label style={lStyle}>Referral Code <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(optional)</span></label>
              <input style={iStyle} value={form.referral_code} onChange={e => handleFormChange('referral_code', e.target.value)} placeholder="e.g. ABC-1234" />
            </div>

            {/* Admin Account */}
            <div style={{ ...sectionHead, marginTop: 4 }}>👤 First Admin Account</div>

            <div className="platform-settings-grid" style={rowStyle}>
              <div>
                <label style={lStyle}>Admin Full Name *</label>
                <input style={iStyle} value={form.admin_name} onChange={e => handleFormChange('admin_name', e.target.value)} placeholder="e.g. Mrs. Adaeze Obi" />
              </div>
              <div>
                <label style={lStyle}>Admin Email *</label>
                <input style={iStyle} type="email" value={form.admin_email} onChange={e => handleFormChange('admin_email', e.target.value)} placeholder="admin@brightfuture.com" />
              </div>
            </div>

            <div>
              <label style={lStyle}>Password * <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(min. 8 characters)</span></label>
              <div style={{ position: 'relative' }}>
                <input
                  style={iStyle}
                  type={showPassword ? 'text' : 'password'}
                  value={form.admin_password}
                  onChange={e => handleFormChange('admin_password', e.target.value)}
                  placeholder="Temporary password — school will change this"
                />
                <button
                  onClick={() => setShowPassword(p => !p)}
                  style={{ position: 'absolute', right: 10, top: '50%', transform: 'translateY(-50%)', background: 'none', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', fontSize: 12 }}
                >
                  {showPassword ? 'Hide' : 'Show'}
                </button>
              </div>
            </div>

            {/* Subscription */}
            <div style={{ ...sectionHead, marginTop: 4 }}>💳 Subscription</div>

            <div className="platform-action-row" style={{ display: 'flex', gap: 10 }}>
              {[
                { value: true, label: '30-Day Free Trial', desc: 'School gets 30 days free before billing starts' },
                { value: false, label: 'Active Immediately', desc: 'Subscription starts now — use for paid onboarding' },
              ].map(opt => (
                <div
                  key={String(opt.value)}
                  onClick={() => handleFormChange('start_trial', opt.value)}
                  style={{
                    flex: 1, padding: '12px 14px', borderRadius: 'var(--radius-sm)', cursor: 'pointer',
                    border: `2px solid ${form.start_trial === opt.value ? 'var(--gold-400)' : 'var(--border)'}`,
                    background: form.start_trial === opt.value ? 'rgba(212,168,67,0.06)' : 'var(--navy-800)',
                  }}
                >
                  <div style={{ fontWeight: 600, fontSize: 13, color: form.start_trial === opt.value ? 'var(--gold-400)' : 'var(--text-primary)', marginBottom: 3 }}>{opt.label}</div>
                  <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{opt.desc}</div>
                </div>
              ))}
            </div>

            {/* Payment setup */}
            <div style={{ ...sectionHead, marginTop: 4 }}>🏦 Bank Details (Optional)</div>
            <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: -6 }}>
              Provide bank details now to verify the account. A Paystack subaccount is created only when online payments are enabled.
            </div>
            <div className="platform-settings-grid" style={rowStyle}>
              <div>
                <label style={lStyle}>Bank</label>
                <select
                  style={{ ...iStyle, cursor: 'pointer' }}
                  value={form.bank_code}
                  onChange={e => {
                    const bankCode = e.target.value
                    const selectedBank = bankList.find(b => b.code === bankCode)
                    handleFormChange('bank_code', bankCode)
                    handleFormChange('bank_name', selectedBank?.name || '')
                    setResolvedAccountName('')
                    setResolveAccountError('')
                    setLastResolvedKey('')
                    if (form.account_number) triggerAccountResolve(bankCode, form.account_number)
                  }}
                  disabled={bankListLoading}
                >
                  <option value="">{bankListLoading ? 'Loading banks…' : 'Select a bank'}</option>
                  {bankList.map(b => (
                    <option key={b.code} value={b.code}>{b.name}</option>
                  ))}
                </select>
              </div>
              <div>
                <label style={lStyle}>Account Number</label>
                <input
                  style={iStyle}
                  value={form.account_number}
                  onChange={e => {
                    const next = normalizeAccountNumber(e.target.value)
                    handleFormChange('account_number', next)
                    setResolvedAccountName('')
                    setResolveAccountError('')
                    setLastResolvedKey('')
                  }}
                  onBlur={() => triggerAccountResolve(form.bank_code, form.account_number)}
                  placeholder="10-digit account number"
                />
                {resolvingAccount && (
                  <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 6 }}>Verifying account…</div>
                )}
                {resolvedAccountName && !resolvingAccount && (
                  <div style={{ fontSize: 12, color: 'var(--success)', marginTop: 6, fontWeight: 600 }}>
                    ✓ {resolvedAccountName}
                  </div>
                )}
                {resolveAccountError && !resolvingAccount && (
                  <div style={{ fontSize: 11, color: 'var(--danger)', marginTop: 6 }}>
                    ✗ {resolveAccountError}
                  </div>
                )}
              </div>
            </div>
            <div>
              <label style={lStyle}>Account Name <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(optional, used when Paystack is unavailable)</span></label>
              <input
                style={iStyle}
                value={form.account_name}
                onChange={e => handleFormChange('account_name', e.target.value)}
                placeholder="Name on the school bank account"
              />
            </div>

            {/* SMS setup */}
            <div style={{ ...sectionHead, marginTop: 4 }}>✉️ SMS (Termii)</div>
            <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: -6 }}>
              Optional. If left blank, the platform key will be used.
            </div>
            <div className="platform-settings-grid" style={rowStyle}>
              <div>
                <label style={lStyle}>Termii API Key</label>
                <input style={iStyle} value={form.termii_api_key} onChange={e => handleFormChange('termii_api_key', e.target.value)} placeholder="TERMII API key" />
              </div>
              <div>
                <label style={lStyle}>Termii Sender ID</label>
                <input style={iStyle} value={form.termii_sender_id} onChange={e => handleFormChange('termii_sender_id', e.target.value)} placeholder="e.g. SchoolPay" />
              </div>
            </div>

            {/* Preview */}
            {form.name && form.subdomain && (
              <div style={{ background: 'rgba(212,168,67,0.05)', border: '1px solid rgba(212,168,67,0.15)', borderRadius: 'var(--radius-sm)', padding: '10px 14px', fontSize: 12, color: 'var(--text-muted)' }}>
                <Building2 size={12} style={{ marginRight: 6, color: 'var(--gold-400)' }} />
                Dashboard: <strong style={{ color: 'var(--text-primary)' }}>{form.subdomain}.schoolpay.com.ng</strong>
                {' '}· Pay page: <strong style={{ color: 'var(--text-primary)' }}>pay.schoolpay.com.ng/pay/[token]</strong>
              </div>
            )}

            {/* Actions */}
            <div className="platform-action-row" style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', paddingTop: 4 }}>
              <Button variant="ghost" onClick={() => { setShowOnboard(false); setForm(EMPTY_FORM) }}>Cancel</Button>
              <Button variant="primary" loading={submitting} onClick={handleSubmit}>
                <Plus size={14} /> Onboard School
              </Button>
            </div>
          </div>
        </Modal>
      )}

      {/* ── DETAIL MODAL (unchanged) ─────────────────────── */}
      {detail && (
        <Modal title={detail.name} onClose={() => { setDetail(null); setDetailData(null) }} width={580}>
          {detailLoading ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <Skeleton width={180} height={12} />
              <Skeleton height={34} />
              <Skeleton width={160} height={12} />
              <Skeleton height={34} />
              <Skeleton width={140} height={12} />
              <Skeleton height={34} />
            </div>
          ) : detailData ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
              <div className="platform-settings-triple" style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 10 }}>
                {[
                  { label: 'Staff', value: detailData.staff_count },
                  { label: 'Total Payments', value: fmt(detailData.total_payments_processed) },
                  { label: 'Subscriptions', value: detailData.subscriptions.length },
                ].map(({ label, value }) => (
                  <div key={label} style={{ background: 'var(--navy-800)', borderRadius: 'var(--radius-sm)', padding: '12px 14px', textAlign: 'center' }}>
                    <div style={{ fontFamily: 'var(--font-display)', fontSize: 20, color: 'var(--gold-400)', marginBottom: 4 }}>{value}</div>
                    <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{label}</div>
                  </div>
                ))}
              </div>

              <div className="platform-settings-grid" style={{ fontSize: 13, display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                {[
                  ['Email', detailData.school.email],
                  ['Phone', detailData.school.phone],
                  ['State', detailData.school.state],
                  ['Address', detailData.school.address],
                  ['Status', detailData.school.subscription_status],
                  ['Bank Account', (() => {
                    const bank = detailData.bank_account
                    if (bank?.is_verified || bank?.verification_status === 'verified') {
                      return (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '2px 8px', borderRadius: 999, background: 'rgba(34,197,94,0.15)', color: 'var(--success)', fontSize: 11, fontWeight: 600 }}>
                          Verified
                        </span>
                      )
                    }
                    if (bank) {
                      return (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '2px 8px', borderRadius: 999, background: 'rgba(245,158,11,0.15)', color: 'var(--warning)', fontSize: 11, fontWeight: 600 }}>
                          Unverified, pending review
                        </span>
                      )
                    }
                    return (
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '2px 8px', borderRadius: 999, background: 'rgba(148,163,184,0.12)', color: 'var(--text-muted)', fontSize: 11, fontWeight: 600 }}>
                        Not set
                      </span>
                    )
                  })()],
                  ['Online Payments (effective)', (
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '2px 8px', borderRadius: 999, background: detailData.effective_online_payments_enabled ? 'rgba(34,197,94,0.15)' : 'rgba(148,163,184,0.12)', color: detailData.effective_online_payments_enabled ? 'var(--success)' : 'var(--text-muted)', fontSize: 11, fontWeight: 600 }}>
                      {detailData.effective_online_payments_enabled ? 'Enabled' : 'Disabled'}
                    </span>
                  )],
                  ['Verification Source', verificationSourceLabel(detailData.bank_account?.verification_source)],
                  ['Resolved Account Name', detailData.bank_account?.account_name || '—'],
                  ['Key Mode', verificationKeyModeLabel(detailData.bank_account?.verification_key_mode)],
                  ['Current Paystack Key Mode', verificationKeyModeLabel(detailData.school.key_mode)],
                  ['Verification Reason', detailData.bank_account?.verification_reason || '—'],
                  ['Trial Ends', detailData.school.trial_ends_at ? detailData.school.trial_ends_at.slice(0,10) : '—'],
                  ['Mode', detailData.school.mode || 'live'],
                  ['Last Reset', detailData.school.demo_last_reset_at ? detailData.school.demo_last_reset_at.slice(0,10) : '—'],
                  ['Next Reset', (() => {
                    if (detailData.school.mode !== 'demo') return '—'
                    const countdown = formatCountdown(detailData.school.demo_expires_at, nowMs)
                    return countdown?.text || '—'
                  })()],
                ].map(([label, value]) => (
                  <div key={label} style={{ background: 'var(--navy-800)', borderRadius: 'var(--radius-sm)', padding: '10px 12px' }}>
                    <div style={{ fontSize: 10, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: 3 }}>{label}</div>
                    <div style={{ color: 'var(--text-primary)' }}>{value || '—'}</div>
                  </div>
                ))}
              </div>

              {detailData.subscriptions.length > 0 && (
                <div>
                  <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: 10 }}>Subscription History</div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                    {detailData.subscriptions.slice(0, 5).map(sub => (
                      <div key={sub.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 12px', background: 'var(--navy-800)', borderRadius: 'var(--radius-sm)', fontSize: 13 }}>
                        <div>
                          <span style={{ color: 'var(--text-secondary)' }}>{sub.term_label}</span>
                          <span style={{ color: 'var(--text-muted)', fontSize: 11, marginLeft: 8 }}>{sub.student_count} students</span>
                        </div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                          <span style={{ color: 'var(--gold-400)', fontWeight: 600 }}>{fmt(sub.amount_due)}</span>
                          <span className={`badge badge-${sub.status}`}>{sub.status}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div style={{ background: 'var(--navy-800)', border: '1px solid var(--border)', borderRadius: 'var(--radius-sm)', padding: 14, display: 'flex', flexDirection: 'column', gap: 12 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
                  <div>
                    <div style={{ fontSize: 13, fontWeight: 600 }}>Online payments (Paystack)</div>
                    <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                      Platform flag: {detailData.school.online_payments_enabled ? 'on' : 'off'} · Effective: {detailData.effective_online_payments_enabled ? 'available' : 'unavailable'}.
                    </div>
                  </div>
                  {isPlatformAdmin ? (
                    <Button
                      size="sm"
                      variant={detailData.school.online_payments_enabled ? 'danger' : 'success'}
                      loading={onlineLoading === detail.id}
                      onClick={() => handleToggleOnline(detail.id, !detailData.school.online_payments_enabled)}
                    >
                      {detailData.school.online_payments_enabled ? 'Disable' : 'Enable'}
                    </Button>
                  ) : <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>Read only</span>}
                </div>
                {detailData.school.online_payments_enabled && !detailData.effective_online_payments_enabled && (
                  <div role="status" style={{ fontSize: 12, color: 'var(--warning)' }}>
                      {!detailData.paystack_enabled
                      ? 'The platform-wide Paystack switch is off.'
                      : !bankAccountIsVerified(detailData.bank_account)
                        ? 'The school bank account is unverified; checkout remains unavailable until verification.'
                        : 'Online checkout is currently unavailable.'}
                  </div>
                )}
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
                  <div>
                    <div style={{ fontSize: 13, fontWeight: 600 }}>Bank account</div>
                    <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                      {detailData.bank_account
                        ? `${detailData.bank_account.bank_name} · ${detailData.bank_account.account_name}`
                        : 'No bank account saved yet.'}
                    </div>
                  </div>
                  {isPlatformAdmin && <Button
                    size="sm"
                    variant="success"
                    loading={verifyLoading === detail.id}
                    disabled={
                      !detailData.bank_account ||
                      detailData.bank_account.is_verified ||
                      detailData.bank_account.verification_status === 'verified'
                    }
                    onClick={() => handleVerifyBank(detail.id)}
                  >
                    Mark verified
                  </Button>}
                </div>
                {detailData.bank_account?.verification_key_mode === 'test' &&
                  (detailData.bank_account?.is_verified || detailData.bank_account?.verification_status === 'verified') && (
                  <div role="alert" style={{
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
                {detailData.bank_account &&
                  !(detailData.bank_account.is_verified || detailData.bank_account.verification_status === 'verified') &&
                  detailData.bank_account.verification_reason && (
                  <div style={{
                    padding: '10px 12px',
                    borderRadius: 'var(--radius-sm)',
                    border: '1px solid rgba(245,158,11,0.35)',
                    background: 'rgba(245,158,11,0.10)',
                    color: 'var(--warning)',
                    fontSize: 12,
                    lineHeight: 1.5,
                  }}>
                    {detailData.bank_account.verification_reason}
                  </div>
                )}
              </div>

              <div className="platform-action-row" style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', paddingTop: 4 }}>
                {isPlatformAdmin && detailData.school.mode === 'demo' && (
                  <Button variant="ghost" loading={demoResetLoading === detail.id} onClick={() => handleResetDemo(detail.id)}>
                    Reset Demo Data
                  </Button>
                )}
                {isPlatformAdmin && (detail.subscription_status === 'suspended' ? (
                  <Button variant="success" loading={actionLoading === detail.id} onClick={() => handleActivate(detail.id)}>
                    <CheckCircle size={14} /> Activate School
                  </Button>
                ) : (
                  <Button variant="danger" loading={actionLoading === detail.id} onClick={() => handleSuspend(detail.id)}>
                    <XCircle size={14} /> Suspend School
                  </Button>
                ))}
              </div>
            </div>
          ) : (
            <p style={{ color: 'var(--text-muted)', textAlign: 'center' }}>Could not load school details.</p>
          )}
        </Modal>
      )}
    </div>
  )
}
