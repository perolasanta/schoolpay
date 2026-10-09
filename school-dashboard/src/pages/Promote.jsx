// src/pages/Promote.jsx
// Promote an entire class to the next class for a new session.
// Handles: normal promotion, repeating a class, withdrawing a student.

import { useState, useEffect } from 'react'
import { ArrowRight, RefreshCw, UserX, ChevronDown, Users } from 'lucide-react'
import { PageHeader, Button, Spinner, EmptyState, TableSkeleton } from '../components/ui'
import api from '../lib/api'
import toast from 'react-hot-toast'

const iStyle = {
  width: '100%', background: 'var(--navy-800)', border: '1px solid var(--border)',
  borderRadius: 'var(--radius-sm)', padding: '9px 12px', color: 'var(--text-primary)',
  outline: 'none', fontSize: 14, boxSizing: 'border-box',
}
const lStyle = { fontSize: 12, color: 'var(--text-muted)', marginBottom: 5, display: 'block', fontWeight: 500 }

const ACTION_OPTIONS = [
  { value: 'promote',  label: 'Promote',  color: '#4ade80', icon: '↑' },
  { value: 'repeat',   label: 'Repeat',   color: '#f59e0b', icon: '↺' },
  { value: 'withdraw', label: 'Withdraw', color: '#f87171', icon: '✕' },
]

export default function Promote() {
  const [sessions, setSessions]       = useState([])
  const [classes, setClasses]         = useState([])
  const [students, setStudents]       = useState([])
  const [loadingStudents, setLoadingStudents] = useState(false)
  const [promoting, setPromoting]     = useState(false)

  // Form state
  const [fromSession, setFromSession] = useState('')
  const [fromClass, setFromClass]     = useState('')
  const [toSession, setToSession]     = useState('')
  const [toClass, setToClass]         = useState('')

  // Per-student action map: { studentId: 'promote' | 'repeat' | 'withdraw' }
  const [actions, setActions]         = useState({})
  const [result, setResult]           = useState(null)

  // Load sessions and classes on mount
  useEffect(() => {
    Promise.all([
      api.get('/academic/sessions'),
      api.get('/academic/classes'),
    ]).then(([sRes, cRes]) => {
      const fetchedSessions = sRes.data.data || []
      const fetchedClasses  = cRes.data.data || []
      setSessions(fetchedSessions)
      setClasses(fetchedClasses)

      // Default from = active session, to = next (or same if only one)
      const active = fetchedSessions.find(s => s.is_active)
      if (active) setFromSession(active.id)
    }).catch(() => toast.error('Failed to load sessions and classes'))
  }, [])

  // Load students when from session + class selected
  useEffect(() => {
    if (!fromSession || !fromClass) { setStudents([]); setActions({}); return }
    setLoadingStudents(true)
    api.get(`/students?session_id=${fromSession}&class_id=${fromClass}&page_size=200`)
      .then(res => {
        const items = res.data.data?.items || []
        setStudents(items)
        // Default all to 'promote'
        const defaultActions = {}
        items.forEach(s => { defaultActions[s.id] = 'promote' })
        setActions(defaultActions)
      })
      .catch(() => toast.error('Failed to load students'))
      .finally(() => setLoadingStudents(false))
  }, [fromSession, fromClass])

  const setAction = (studentId, action) => {
    setActions(prev => ({ ...prev, [studentId]: action }))
  }

  const setAll = (action) => {
    const next = {}
    students.forEach(s => { next[s.id] = action })
    setActions(next)
  }

  const counts = students.reduce((acc, s) => {
    const a = actions[s.id] || 'promote'
    acc[a] = (acc[a] || 0) + 1
    return acc
  }, {})

  const handlePromote = async () => {
    if (!fromSession || !fromClass) return toast.error('Select source session and class')
    if (!toSession || !toClass)     return toast.error('Select destination session and class')
    if (fromSession === toSession && fromClass === toClass)
      return toast.error('Source and destination cannot be the same')
    if (students.length === 0) return toast.error('No students to promote')

    const repeatIds   = students.filter(s => actions[s.id] === 'repeat').map(s => s.id)
    const withdrawIds = students.filter(s => actions[s.id] === 'withdraw').map(s => s.id)

    setPromoting(true)
    setResult(null)
    try {
      const res = await api.post('/students/promote', {
        from_class_id:       fromClass,
        to_class_id:         toClass,
        from_session_id:     fromSession,
        to_session_id:       toSession,
        repeat_student_ids:  repeatIds,
        withdraw_student_ids: withdrawIds,
      })
      setResult(res.data.data)
      toast.success(res.data.message)
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Promotion failed')
    } finally { setPromoting(false) }
  }

  const fromClassName  = classes.find(c => c.id === fromClass)?.name || ''
  const toClassName    = classes.find(c => c.id === toClass)?.name   || ''
  const fromSessionName = sessions.find(s => s.id === fromSession)?.name || ''
  const toSessionName   = sessions.find(s => s.id === toSession)?.name   || ''

  return (
    <div className="animate-in">
      <PageHeader
        title="Promote Class"
        subtitle="Move students to the next class for a new session"
      />

      {/* ── Setup panel ── */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div style={{ fontSize: 12, fontWeight: 700, color: 'var(--gold-400)', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 16 }}>Promotion Setup</div>

        <div className="promote-filter-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 40px 1fr', gap: 12, alignItems: 'end' }}>
          {/* FROM */}
          <div>
            <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-muted)', marginBottom: 10, textTransform: 'uppercase', letterSpacing: '0.05em' }}>From</div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div>
                <label style={lStyle}>Session</label>
                <select style={iStyle} value={fromSession} onChange={e => { setFromSession(e.target.value); setStudents([]); setActions({}) }}>
                  <option value="">Select session…</option>
                  {sessions.map(s => <option key={s.id} value={s.id}>{s.name}{s.is_active ? ' (active)' : ''}</option>)}
                </select>
              </div>
              <div>
                <label style={lStyle}>Class</label>
                <select style={iStyle} value={fromClass} onChange={e => setFromClass(e.target.value)}>
                  <option value="">Select class…</option>
                  {classes.map(c => <option key={c.id} value={c.id}>{c.name}{c.arm ? ` (${c.arm})` : ''}</option>)}
                </select>
              </div>
            </div>
          </div>

          {/* Arrow */}
          <div style={{ display: 'flex', justifyContent: 'center', paddingBottom: 8 }}>
            <ArrowRight size={20} style={{ color: 'var(--gold-400)' }} />
          </div>

          {/* TO */}
          <div>
            <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-muted)', marginBottom: 10, textTransform: 'uppercase', letterSpacing: '0.05em' }}>To</div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div>
                <label style={lStyle}>Session</label>
                <select style={iStyle} value={toSession} onChange={e => setToSession(e.target.value)}>
                  <option value="">Select session…</option>
                  {sessions.map(s => <option key={s.id} value={s.id}>{s.name}{s.is_active ? ' (active)' : ''}</option>)}
                </select>
              </div>
              <div>
                <label style={lStyle}>Class</label>
                <select style={iStyle} value={toClass} onChange={e => setToClass(e.target.value)}>
                  <option value="">Select class…</option>
                  {classes.map(c => <option key={c.id} value={c.id}>{c.name}{c.arm ? ` (${c.arm})` : ''}</option>)}
                </select>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* ── Student list ── */}
      {(fromSession && fromClass) && (
        <div className="card" style={{ marginBottom: 20 }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 16 }}>
            <div>
              <div style={{ fontWeight: 600, fontSize: 15 }}>
                {fromClassName} — {fromSessionName}
                {students.length > 0 && <span style={{ fontSize: 12, color: 'var(--text-muted)', marginLeft: 8 }}>{students.length} students</span>}
              </div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>
                Set each student's action. Default is Promote.
              </div>
            </div>

            {/* Bulk action buttons */}
            {students.length > 0 && (
              <div style={{ display: 'flex', gap: 6 }}>
                <button onClick={() => setAll('promote')} style={{ fontSize: 11, padding: '5px 10px', borderRadius: 6, border: '1px solid rgba(74,222,128,0.3)', background: 'rgba(74,222,128,0.08)', color: '#4ade80', cursor: 'pointer', fontWeight: 600 }}>↑ All Promote</button>
                <button onClick={() => setAll('repeat')} style={{ fontSize: 11, padding: '5px 10px', borderRadius: 6, border: '1px solid rgba(245,158,11,0.3)', background: 'rgba(245,158,11,0.08)', color: '#f59e0b', cursor: 'pointer', fontWeight: 600 }}>↺ All Repeat</button>
              </div>
            )}
          </div>

          {loadingStudents ? (
            <TableSkeleton columns={6} rows={6} />
          ) : students.length === 0 ? (
            <EmptyState icon="👤" title="No students found" description="No active students enrolled in this class for the selected session." />
          ) : (
            <>
              {/* Table */}
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Student</th>
                      <th>Admission No.</th>
                      <th>Guardian Phone</th>
                      <th style={{ textAlign: 'center' }}>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {students.map(s => {
                      const action = actions[s.id] || 'promote'
                      return (
                        <tr key={s.id} style={{ opacity: action === 'withdraw' ? 0.5 : 1 }}>
                          <td>
                            <div style={{ fontWeight: 500 }}>{s.full_name}</div>
                            {action === 'repeat' && <div style={{ fontSize: 11, color: '#f59e0b' }}>↺ Will repeat {fromClassName}</div>}
                            {action === 'withdraw' && <div style={{ fontSize: 11, color: '#f87171' }}>✕ Will be withdrawn</div>}
                            {action === 'promote' && toClassName && <div style={{ fontSize: 11, color: '#4ade80' }}>↑ → {toClassName}</div>}
                          </td>
                          <td style={{ fontSize: 12, color: 'var(--text-muted)' }}>{s.admission_number}</td>
                          <td style={{ fontSize: 12, color: 'var(--text-muted)' }}>{s.guardian_phone}</td>
                          <td>
                            <div style={{ display: 'flex', gap: 4, justifyContent: 'center' }}>
                              {ACTION_OPTIONS.map(opt => (
                                <button
                                  key={opt.value}
                                  onClick={() => setAction(s.id, opt.value)}
                                  style={{
                                    padding: '4px 10px', borderRadius: 6, fontSize: 11, fontWeight: 600,
                                    cursor: 'pointer', transition: 'all 0.15s',
                                    border: `1px solid ${action === opt.value ? opt.color : 'var(--border)'}`,
                                    background: action === opt.value ? `${opt.color}18` : 'transparent',
                                    color: action === opt.value ? opt.color : 'var(--text-muted)',
                                  }}
                                >
                                  {opt.icon} {opt.label}
                                </button>
                              ))}
                            </div>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>

              {/* Summary bar */}
              <div style={{ display: 'flex', gap: 16, marginTop: 16, paddingTop: 16, borderTop: '1px solid var(--border)', flexWrap: 'wrap' }}>
                {[
                  { label: 'Promoting', count: counts.promote || 0, color: '#4ade80' },
                  { label: 'Repeating', count: counts.repeat  || 0, color: '#f59e0b' },
                  { label: 'Withdrawing', count: counts.withdraw || 0, color: '#f87171' },
                ].map(({ label, count, color }) => (
                  <div key={label} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <div style={{ width: 8, height: 8, borderRadius: '50%', background: color }} />
                    <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>{label}:</span>
                    <span style={{ fontSize: 13, fontWeight: 700, color }}>{count}</span>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      )}

      {/* ── Result ── */}
      {result && (
        <div className="card" style={{ marginBottom: 20, border: '1px solid rgba(74,222,128,0.2)', background: 'rgba(74,222,128,0.04)' }}>
          <div style={{ fontWeight: 600, color: '#4ade80', marginBottom: 12 }}>✅ Promotion Complete</div>
          <div className="promote-summary-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 10 }}>
            {[
              { label: 'Promoted',   value: result.promoted_count,  color: '#4ade80' },
              { label: 'Repeating',  value: result.repeated_count,  color: '#f59e0b' },
              { label: 'Withdrawn',  value: result.withdrawn_count, color: '#f87171' },
              { label: 'Skipped',    value: result.skipped_count,   color: 'var(--text-muted)' },
            ].map(({ label, value, color }) => (
              <div key={label} style={{ textAlign: 'center', padding: '12px', background: 'var(--navy-800)', borderRadius: 'var(--radius-sm)' }}>
                <div style={{ fontSize: 22, fontWeight: 700, color }}>{value}</div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>{label}</div>
              </div>
            ))}
          </div>
          {result.errors?.length > 0 && (
            <div style={{ marginTop: 12, fontSize: 12, color: '#f87171' }}>
              {result.errors.length} error(s) — check activity logs for details.
            </div>
          )}
        </div>
      )}

      {/* ── Action button ── */}
      {students.length > 0 && (
        <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
          <Button
            variant="primary"
            loading={promoting}
            onClick={handlePromote}
            disabled={!toSession || !toClass}
          >
            <ArrowRight size={14} />
            Run Promotion ({students.length} students)
          </Button>
        </div>
      )}
    </div>
  )
}
