// src/pages/Setup.jsx
// Academic setup: Sessions → Terms → Classes
// school_admin only. This must be done before invoices can be generated.

import { useState, useEffect, useCallback } from 'react'
import { Plus, Pencil, CheckCircle, ChevronDown, ChevronRight, BookOpen, Calendar, GraduationCap } from 'lucide-react'
import { PageHeader, Button, Modal, Spinner, EmptyState, Skeleton } from '../components/ui'
import api from '../lib/api'
import toast from 'react-hot-toast'

// ── Helpers ──────────────────────────────────────────────────
const fmtDate = d => d ? new Date(d).toLocaleDateString('en-NG', { day: 'numeric', month: 'short', year: 'numeric' }) : '—'

const iStyle = {
  width: '100%', background: 'var(--navy-800)', border: '1px solid var(--border)',
  borderRadius: 'var(--radius-sm)', padding: '9px 12px', color: 'var(--text-primary)',
  outline: 'none', fontSize: 14, boxSizing: 'border-box',
}
const lStyle = { fontSize: 12, color: 'var(--text-muted)', marginBottom: 5, display: 'block', fontWeight: 500 }

// ── Section card ─────────────────────────────────────────────
function SectionCard({ icon: Icon, title, subtitle, color = 'var(--gold-400)', children, action }) {
  return (
    <div className="card" style={{ marginBottom: 20 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div style={{ width: 36, height: 36, borderRadius: 8, background: `${color}18`, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
            <Icon size={17} style={{ color }} />
          </div>
          <div>
            <div style={{ fontWeight: 600, fontSize: 15 }}>{title}</div>
            {subtitle && <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{subtitle}</div>}
          </div>
        </div>
        {action}
      </div>
      {children}
    </div>
  )
}

// ── Badge ────────────────────────────────────────────────────
function ActiveBadge() {
  return <span style={{ fontSize: 10, fontWeight: 700, background: 'rgba(74,222,128,0.12)', color: '#4ade80', border: '1px solid rgba(74,222,128,0.25)', borderRadius: 20, padding: '2px 8px', marginLeft: 8 }}>ACTIVE</span>
}

// ════════════════════════════════════════════════════════════
export default function Setup() {
  // Sessions state
  const [sessions, setSessions]         = useState([])
  const [sessionsLoading, setSessionsLoading] = useState(true)
  const [showSessionModal, setShowSessionModal] = useState(false)
  const [editSession, setEditSession]   = useState(null)
  const [sessionForm, setSessionForm]   = useState({ name: '', start_date: '', end_date: '' })
  const [sessionSaving, setSessionSaving] = useState(false)

  // Terms state
  const [terms, setTerms]               = useState([])
  const [termsLoading, setTermsLoading] = useState(true)
  const [showTermModal, setShowTermModal] = useState(false)
  const [editTerm, setEditTerm]         = useState(null)
  const [termForm, setTermForm]         = useState({ name: '', session_id: '', start_date: '', end_date: '' })
  const [termSaving, setTermSaving]     = useState(false)

  // Classes state
  const [classes, setClasses]           = useState([])
  const [classesLoading, setClassesLoading] = useState(true)
  const [showClassModal, setShowClassModal] = useState(false)
  const [editClass, setEditClass]       = useState(null)
  const [classForm, setClassForm]       = useState({ name: '', arm: '', level: '' })
  const [classSaving, setClassSaving]   = useState(false)

  // ── Loaders ───────────────────────────────────────────────
  const loadSessions = useCallback(async () => {
    setSessionsLoading(true)
    try {
      const res = await api.get('/academic/sessions')
      setSessions(res.data.data || [])
    } catch { setSessions([]) }
    finally { setSessionsLoading(false) }
  }, [])

  const loadTerms = useCallback(async () => {
    setTermsLoading(true)
    try {
      const res = await api.get('/academic/terms')
      setTerms(res.data.data || [])
    } catch { setTerms([]) }
    finally { setTermsLoading(false) }
  }, [])

  const loadClasses = useCallback(async () => {
    setClassesLoading(true)
    try {
      const res = await api.get('/academic/classes')
      setClasses(res.data.data || [])
    } catch { setClasses([]) }
    finally { setClassesLoading(false) }
  }, [])

  useEffect(() => { loadSessions(); loadTerms(); loadClasses() }, [loadSessions, loadTerms, loadClasses])

  // ── Sessions ──────────────────────────────────────────────
  const openAddSession = () => {
    setEditSession(null)
    setSessionForm({ name: '', start_date: '', end_date: '' })
    setShowSessionModal(true)
  }
  const openEditSession = (s) => {
    setEditSession(s)
    setSessionForm({ name: s.name, start_date: s.start_date?.slice(0,10) || '', end_date: s.end_date?.slice(0,10) || '' })
    setShowSessionModal(true)
  }
  const saveSession = async () => {
    if (!sessionForm.name.trim()) return toast.error('Session name is required')
    setSessionSaving(true)
    try {
      if (editSession) {
        await api.patch(`/academic/sessions/${editSession.id}`, sessionForm)
        toast.success('Session updated')
      } else {
        await api.post('/academic/sessions', sessionForm)
        toast.success('Session created')
      }
      setShowSessionModal(false)
      loadSessions()
    } catch (err) { toast.error(err.response?.data?.detail || 'Failed to save session') }
    finally { setSessionSaving(false) }
  }
  const setActiveSession = async (id) => {
    try {
      await api.patch(`/academic/sessions/${id}`, { is_active: true })
      toast.success('Active session updated')
      loadSessions()
    } catch (err) { toast.error(err.response?.data?.detail || 'Failed') }
  }

  // ── Terms ─────────────────────────────────────────────────
  const openAddTerm = () => {
    setEditTerm(null)
    const activeSession = sessions.find(s => s.is_active)
    setTermForm({ name: '', session_id: activeSession?.id || '', start_date: '', end_date: '' })
    setShowTermModal(true)
  }
  const openEditTerm = (t) => {
    setEditTerm(t)
    setTermForm({ name: t.name, session_id: t.session_id, start_date: t.start_date?.slice(0,10) || '', end_date: t.end_date?.slice(0,10) || '' })
    setShowTermModal(true)
  }
  const saveTerm = async () => {
    if (!termForm.name.trim()) return toast.error('Term name is required')
    if (!termForm.session_id) return toast.error('Please select a session')
    setTermSaving(true)
    try {
      if (editTerm) {
        await api.patch(`/academic/terms/${editTerm.id}`, termForm)
        toast.success('Term updated')
      } else {
        await api.post('/academic/terms', termForm)
        toast.success('Term created')
      }
      setShowTermModal(false)
      loadTerms()
    } catch (err) { toast.error(err.response?.data?.detail || 'Failed to save term') }
    finally { setTermSaving(false) }
  }
  const setActiveTerm = async (id) => {
    try {
      await api.patch(`/academic/terms/${id}`, { is_active: true })
      toast.success('Active term updated')
      loadTerms()
    } catch (err) { toast.error(err.response?.data?.detail || 'Failed') }
  }

  // ── Classes ───────────────────────────────────────────────
  const openAddClass = () => {
    setEditClass(null)
    setClassForm({ name: '', arm: '', level: '' })
    setShowClassModal(true)
  }
  const openEditClass = (c) => {
    setEditClass(c)
    setClassForm({ name: c.name, arm: c.arm || '', level: c.level || '' })
    setShowClassModal(true)
  }
  const saveClass = async () => {
    if (!classForm.name.trim()) return toast.error('Class name is required')
    setClassSaving(true)
    try {
      if (editClass) {
        await api.patch(`/academic/classes/${editClass.id}`, classForm)
        toast.success('Class updated')
      } else {
        await api.post('/academic/classes', classForm)
        toast.success('Class created')
      }
      setShowClassModal(false)
      loadClasses()
    } catch (err) { toast.error(err.response?.data?.detail || 'Failed to save class') }
    finally { setClassSaving(false) }
  }

  const activeSession = sessions.find(s => s.is_active)

  return (
    <div className="animate-in">
      <PageHeader
        title="Academic Setup"
        subtitle="Configure sessions, terms and classes before generating invoices"
      />

      {/* ── Step indicator ── */}
      <div style={{ display: 'flex', gap: 8, marginBottom: 24, flexWrap: 'wrap' }}>
        {[
          { step: '1', label: 'Create Session', done: sessions.length > 0 },
          { step: '2', label: 'Set Active Session', done: !!activeSession },
          { step: '3', label: 'Create Terms', done: terms.length > 0 },
          { step: '4', label: 'Create Classes', done: classes.length > 0 },
        ].map(({ step, label, done }) => (
          <div key={step} style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '6px 12px', borderRadius: 20, background: done ? 'rgba(74,222,128,0.08)' : 'var(--navy-800)', border: `1px solid ${done ? 'rgba(74,222,128,0.2)' : 'var(--border)'}`, fontSize: 12 }}>
            <span style={{ width: 18, height: 18, borderRadius: '50%', background: done ? '#4ade80' : 'var(--border)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 10, fontWeight: 700, color: done ? '#0d1526' : 'var(--text-muted)', flexShrink: 0 }}>
              {done ? '✓' : step}
            </span>
            <span style={{ color: done ? '#4ade80' : 'var(--text-muted)' }}>{label}</span>
          </div>
        ))}
      </div>

      {/* ── SESSIONS ── */}
      <SectionCard
        icon={Calendar}
        title="Academic Sessions"
        subtitle='e.g. "2024/2025". Only one can be active at a time.'
        color="var(--gold-400)"
        action={<Button size="sm" variant="primary" onClick={openAddSession}><Plus size={13} /> New Session</Button>}
      >
        {sessionsLoading ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {[1,2,3].map((i) => (
              <div key={`s-${i}`} style={{ padding: '10px 14px', background: 'var(--navy-800)', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border)' }}>
                <Skeleton width={180} height={12} style={{ marginBottom: 6 }} />
                <Skeleton width={140} height={10} />
              </div>
            ))}
          </div>
        ) : sessions.length === 0 ? (
          <EmptyState icon="📅" title="No sessions yet" description='Create your first session e.g. "2024/2025"' />
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {sessions.map(s => (
              <div key={s.id} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '10px 14px', background: 'var(--navy-800)', borderRadius: 'var(--radius-sm)', border: s.is_active ? '1px solid rgba(74,222,128,0.25)' : '1px solid var(--border)' }}>
                <div>
                  <span style={{ fontWeight: 600 }}>{s.name}</span>
                  {s.is_active && <ActiveBadge />}
                  <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>{fmtDate(s.start_date)} — {fmtDate(s.end_date)}</div>
                </div>
                <div style={{ display: 'flex', gap: 6 }}>
                  {!s.is_active && (
                    <Button size="sm" variant="ghost" onClick={() => setActiveSession(s.id)}>
                      <CheckCircle size={12} /> Set Active
                    </Button>
                  )}
                  <Button size="sm" variant="ghost" onClick={() => openEditSession(s)}>
                    <Pencil size={12} />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </SectionCard>

      {/* ── TERMS ── */}
      <SectionCard
        icon={BookOpen}
        title="Terms"
        subtitle="First, Second, Third Term. Link each to a session."
        color="#60a5fa"
        action={<Button size="sm" variant="primary" onClick={openAddTerm} disabled={sessions.length === 0}><Plus size={13} /> New Term</Button>}
      >
        {termsLoading ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {[1,2,3].map((i) => (
              <div key={`t-${i}`} style={{ padding: '10px 14px', background: 'var(--navy-800)', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border)' }}>
                <Skeleton width={160} height={12} style={{ marginBottom: 6 }} />
                <Skeleton width={120} height={10} />
              </div>
            ))}
          </div>
        ) : terms.length === 0 ? (
          <EmptyState icon="📖" title="No terms yet" description="Create a session first, then add terms." />
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {terms.map(t => {
              const session = sessions.find(s => s.id === t.session_id)
              return (
                <div key={t.id} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '10px 14px', background: 'var(--navy-800)', borderRadius: 'var(--radius-sm)', border: t.is_active ? '1px solid rgba(74,222,128,0.25)' : '1px solid var(--border)' }}>
                  <div>
                    <span style={{ fontWeight: 600 }}>{t.name}</span>
                    {t.is_active && <ActiveBadge />}
                    <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>
                      {session?.name || '—'} · {fmtDate(t.start_date)} — {fmtDate(t.end_date)}
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: 6 }}>
                    {!t.is_active && (
                      <Button size="sm" variant="ghost" onClick={() => setActiveTerm(t.id)}>
                        <CheckCircle size={12} /> Set Active
                      </Button>
                    )}
                    <Button size="sm" variant="ghost" onClick={() => openEditTerm(t)}>
                      <Pencil size={12} />
                    </Button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </SectionCard>

      {/* ── CLASSES ── */}
      <SectionCard
        icon={GraduationCap}
        title="Classes"
        subtitle='e.g. JSS 1, Primary 3. Reused across sessions.'
        color="#f472b6"
        action={<Button size="sm" variant="primary" onClick={openAddClass}><Plus size={13} /> New Class</Button>}
      >
        {classesLoading ? (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            {[1,2,3,4,5].map((i) => (
              <div key={`c-${i}`} style={{ padding: '8px 14px', background: 'var(--navy-800)', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border)' }}>
                <Skeleton width={90} height={12} />
              </div>
            ))}
          </div>
        ) : classes.length === 0 ? (
          <EmptyState icon="🏫" title="No classes yet" description='Add classes like "JSS 1", "Primary 3", "SS 2"' />
        ) : (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
            {classes.map(c => (
              <div key={c.id} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '8px 14px', background: 'var(--navy-800)', borderRadius: 'var(--radius-sm)', border: '1px solid var(--border)' }}>
                <span style={{ fontWeight: 600, fontSize: 14 }}>{c.name}</span>
                {c.arm && <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{c.arm}</span>}
                <button onClick={() => openEditClass(c)} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-muted)', display: 'flex', padding: 0 }}>
                  <Pencil size={11} />
                </button>
              </div>
            ))}
          </div>
        )}
      </SectionCard>

      {/* ── SESSION MODAL ── */}
      {showSessionModal && (
        <Modal title={editSession ? 'Edit Session' : 'New Academic Session'} onClose={() => setShowSessionModal(false)} width={440}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div>
              <label style={lStyle}>Session Name * <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(e.g. 2024/2025)</span></label>
              <input style={iStyle} value={sessionForm.name} onChange={e => setSessionForm(f => ({ ...f, name: e.target.value }))} placeholder="2024/2025" />
            </div>
            <div className="responsive-form-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              <div>
                <label style={lStyle}>Start Date</label>
                <input style={iStyle} type="date" value={sessionForm.start_date} onChange={e => setSessionForm(f => ({ ...f, start_date: e.target.value }))} />
              </div>
              <div>
                <label style={lStyle}>End Date</label>
                <input style={iStyle} type="date" value={sessionForm.end_date} onChange={e => setSessionForm(f => ({ ...f, end_date: e.target.value }))} />
              </div>
            </div>
            <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
              <Button variant="ghost" onClick={() => setShowSessionModal(false)}>Cancel</Button>
              <Button variant="primary" loading={sessionSaving} onClick={saveSession}>
                {editSession ? 'Save Changes' : 'Create Session'}
              </Button>
            </div>
          </div>
        </Modal>
      )}

      {/* ── TERM MODAL ── */}
      {showTermModal && (
        <Modal title={editTerm ? 'Edit Term' : 'New Term'} onClose={() => setShowTermModal(false)} width={440}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div>
              <label style={lStyle}>Term Name * <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(e.g. First Term)</span></label>
              <input style={iStyle} value={termForm.name} onChange={e => setTermForm(f => ({ ...f, name: e.target.value }))} placeholder="First Term" />
            </div>
            <div>
              <label style={lStyle}>Session *</label>
              <select style={iStyle} value={termForm.session_id} onChange={e => setTermForm(f => ({ ...f, session_id: e.target.value }))}>
                <option value="">Select session…</option>
                {sessions.map(s => <option key={s.id} value={s.id}>{s.name}{s.is_active ? ' (active)' : ''}</option>)}
              </select>
            </div>
            <div className="responsive-form-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              <div>
                <label style={lStyle}>Start Date</label>
                <input style={iStyle} type="date" value={termForm.start_date} onChange={e => setTermForm(f => ({ ...f, start_date: e.target.value }))} />
              </div>
              <div>
                <label style={lStyle}>End Date</label>
                <input style={iStyle} type="date" value={termForm.end_date} onChange={e => setTermForm(f => ({ ...f, end_date: e.target.value }))} />
              </div>
            </div>
            <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
              <Button variant="ghost" onClick={() => setShowTermModal(false)}>Cancel</Button>
              <Button variant="primary" loading={termSaving} onClick={saveTerm}>
                {editTerm ? 'Save Changes' : 'Create Term'}
              </Button>
            </div>
          </div>
        </Modal>
      )}

      {/* ── CLASS MODAL ── */}
      {showClassModal && (
        <Modal title={editClass ? 'Edit Class' : 'New Class'} onClose={() => setShowClassModal(false)} width={440}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div>
              <label style={lStyle}>Class Name * <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(e.g. JSS 1, Primary 3)</span></label>
              <input style={iStyle} value={classForm.name} onChange={e => setClassForm(f => ({ ...f, name: e.target.value }))} placeholder="JSS 1" />
            </div>
            <div className="responsive-form-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              <div>
                <label style={lStyle}>Arm <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(optional, e.g. A, B, Gold)</span></label>
                <input style={iStyle} value={classForm.arm} onChange={e => setClassForm(f => ({ ...f, arm: e.target.value }))} placeholder="A" />
              </div>
              <div>
                <label style={lStyle}>Level <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(optional, e.g. Junior)</span></label>
                <input style={iStyle} value={classForm.level} onChange={e => setClassForm(f => ({ ...f, level: e.target.value }))} placeholder="Junior Secondary" />
              </div>
            </div>
            <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
              <Button variant="ghost" onClick={() => setShowClassModal(false)}>Cancel</Button>
              <Button variant="primary" loading={classSaving} onClick={saveClass}>
                {editClass ? 'Save Changes' : 'Create Class'}
              </Button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  )
}
