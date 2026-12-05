// src/pages/ClassResults.jsx
// Class-level report-card workflow: status summary, one primary bulk action,
// per-student exception actions and a select-students mode.

import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  AlertCircle, CheckCircle2, Clock, Copy, Link, Edit3, X,
  ChevronDown, RefreshCw,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../lib/api'
import { useAuth } from '../lib/auth'
import { PageHeader, Button, Select, Spinner, Modal } from '../components/ui'

const STATUS_ORDER = ['draft', 'submitted', 'reviewed', 'approved', 'released']
const STATUS_LABEL = {
  draft: 'Draft', submitted: 'Submitted', reviewed: 'Reviewed',
  approved: 'Approved', released: 'Released',
}
const STATUS_COLOR = {
  draft: '#94a3b8', submitted: '#fbbf24', reviewed: '#60a5fa',
  approved: '#4ade80', released: '#818cf8',
}

function statusBadge(status, holdReason) {
  const label = holdReason ? 'Held' : (STATUS_LABEL[status] || status)
  const color = holdReason ? '#f87171' : (STATUS_COLOR[status] || '#94a3b8')
  const icon = holdReason ? <AlertCircle size={10} /> : (
    status === 'released' ? <CheckCircle2 size={10} /> : (
      status === 'approved' ? <CheckCircle2 size={10} /> : <Clock size={10} />
    )
  )
  return { label, color, icon }
}

function missingLines(student) {
  return (student.missing || []).map(m => `${m.subject} — ${m.component}`).join(', ')
}

export default function ClassResults() {
  const { user } = useAuth()
  const isAdmin = user?.role === 'school_admin'
  const isTeacher = user?.role === 'teacher'
  const [terms, setTerms] = useState([])
  const [classes, setClasses] = useState([])
  const [termId, setTermId] = useState('')
  const [classId, setClassId] = useState('')
  const [arm, setArm] = useState('')
  const [data, setData] = useState(null)
  const [statuses, setStatuses] = useState([])
  const [settings, setSettings] = useState(null)
  const [module, setModule] = useState(null)
  const [loading, setLoading] = useState(false)
  const [selectMode, setSelectMode] = useState(false)
  const [selected, setSelected] = useState(new Set())
  const [confirm, setConfirm] = useState(null)
  const [outcomes, setOutcomes] = useState(null)
  const [openMenuId, setOpenMenuId] = useState(null)
  const [acting, setActing] = useState(false)

  useEffect(() => {
    const calls = [
      api.get('/academic/terms'),
      api.get('/academic/classes'),
      api.get('/modules'),
    ]
    if (isAdmin) {
      calls.push(api.get('/report-cards/settings').catch(() => ({ data: { data: null } })))
    }
    Promise.all(calls).then((results) => {
      const [t, c, m] = results
      setTerms(t.data?.data || [])
      setClasses(c.data?.data || [])
      setModule((m.data?.data || []).find(x => x.module_key === 'report_cards'))
      if (isAdmin) setSettings(results[3]?.data?.data || null)
    }).catch(() => toast.error('Could not load results setup.'))
  }, [isAdmin])

  const load = async () => {
    if (!termId || !classId) return
    setLoading(true)
    try {
      const query = `term_id=${termId}&class_id=${classId}${arm ? `&arm=${encodeURIComponent(arm)}` : ''}`
      const [r, st] = await Promise.all([
        api.get(`/report-cards/results?${query}`),
        api.get(`/report-cards/workflow/status?${query}`),
      ])
      setData(r.data?.data || null)
      setStatuses(st.data?.data || [])
      setOutcomes(null)
    } catch (e) {
      setData(null)
      setStatuses([])
      toast.error(e.response?.data?.detail || 'Could not load class results.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [termId, classId, arm])

  const statusByStudent = useMemo(() => {
    const map = {}
    for (const s of statuses) map[s.student_id] = s
    return map
  }, [statuses])

  const statusOf = (studentId) => statusByStudent[studentId] || { status: 'draft' }

  const counts = useMemo(() => {
    const c = { draft: 0, submitted: 0, reviewed: 0, approved: 0, released: 0, held: 0 }
    for (const s of statuses) {
      if (s.hold_reason) { c.held += 1; continue }
      c[s.status] = (c[s.status] || 0) + 1
    }
    return c
  }, [statuses])

  const students = (data && data.students) || []
  const incomplete = (data && data.incomplete) || []
  const byStudent = useMemo(() => {
    const map = {}
    for (const s of students) map[s.student_id] = s
    return map
  }, [students])

  const held = statuses.filter(s => s.hold_reason)
  const released = statuses.filter(s => s.status === 'released')

  // ── Primary bulk action ──────────────────────────────────────
  const primary = useMemo(() => {
    const all = selectMode
      ? [...selected].map(id => byStudent[id]).filter(Boolean)
      : students
    const skipped = []

    if (isTeacher) {
      const eligible = all.filter(s => statusOf(s.student_id).status === 'draft' && s.complete)
      all.forEach(s => {
        if (!(statusOf(s.student_id).status === 'draft' && s.complete)) {
          skipped.push({ student_id: s.student_id, full_name: s.full_name, reason: s.complete ? 'Not in Draft' : `Incomplete: ${missingLines(s)}` })
        }
      })
      if (eligible.length === 0) return null
      return {
        action: 'submit', label: 'Submit class', role: 'teacher',
        eligible, skipped,
        next: 'Submitting sends every complete student card to Submitted; incomplete students are skipped and their missing scores are listed.',
      }
    }

    // school_admin
    if (counts.approved > 0) {
      const eligible = all.filter(s => statusOf(s.student_id).status === 'approved' && !statusOf(s.student_id).hold_reason)
      all.forEach(s => {
        if (!(statusOf(s.student_id).status === 'approved' && !statusOf(s.student_id).hold_reason)) {
          skipped.push({ student_id: s.student_id, full_name: s.full_name, reason: 'Not in Approved' })
        }
      })
      return {
        action: 'release', label: 'Release approved cards', role: 'admin',
        eligible, skipped,
        next: 'Release publishes Approved cards and creates parent links. ' +
          (settings && settings.hold_until_fees_cleared
            ? 'Students with unpaid fee balances will stay Approved and are listed below.'
            : ''),
      }
    }
    if (counts.reviewed > 0) {
      const eligible = all.filter(s => statusOf(s.student_id).status === 'reviewed')
      all.forEach(s => { if (statusOf(s.student_id).status !== 'reviewed') skipped.push({ student_id: s.student_id, full_name: s.full_name, reason: 'Not in Reviewed' }) })
      return {
        action: 'approve', label: 'Approve class', role: 'admin',
        eligible, skipped,
        next: 'Approve moves every Reviewed card to Approved and snapshots it for printing.',
      }
    }
    if (counts.submitted > 0) {
      const eligible = all.filter(s => statusOf(s.student_id).status === 'submitted')
      all.forEach(s => { if (statusOf(s.student_id).status !== 'submitted') skipped.push({ student_id: s.student_id, full_name: s.full_name, reason: 'Not in Submitted' }) })
      return {
        action: 'review', label: 'Review class', role: 'admin',
        eligible, skipped,
        next: 'Review moves every Submitted card to Reviewed so it can be approved.',
      }
    }
    return null
  }, [isTeacher, isAdmin, selectMode, selected, students, statuses, counts, settings])

  const nextLine = useMemo(() => {
    if (!primary) return 'All cards are released, or there is nothing actionable for this class.'
    return primary.next
  }, [primary])

  const toggleSelect = (studentId) => {
    setSelected(prev => {
      const next = new Set(prev)
      if (next.has(studentId)) next.delete(studentId)
      else next.add(studentId)
      return next
    })
  }

  const toggleSelectAll = () => {
    const allIds = students.map(s => s.student_id)
    if (allIds.every(id => selected.has(id))) {
      setSelected(new Set())
    } else {
      setSelected(new Set(allIds))
    }
  }

  const openConfirm = () => {
    if (!primary) return
    setConfirm({
      action: primary.action, label: primary.label,
      affected: primary.eligible.length,
      skipped: primary.skipped.length,
      skippedList: primary.skipped,
      targetIds: primary.eligible.map(s => s.student_id),
    })
    setOutcomes(null)
  }

  const runConfirm = async () => {
    if (!confirm) return
    setActing(true)
    try {
      const res = await api.post('/report-cards/workflow/bulk', {
        action: confirm.action, term_id, student_ids: confirm.targetIds,
      })
      setOutcomes(res.data?.data || [])
    } catch (e) {
      toast.error(e.response?.data?.detail || 'Bulk action failed')
    } finally {
      setActing(false)
      setConfirm(null)
      setSelectMode(false)
      setSelected(new Set())
      load()
    }
  }

  // ── Per-student exception actions ────────────────────────────
  const promptReason = (message) => new Promise(resolve => {
    const reason = window.prompt(message)
    resolve(reason && reason.trim() ? reason : null)
  })

  const act = async (action, studentId, reasonRequired = false) => {
    setOpenMenuId(null)
    let reason = null
    if (reasonRequired) {
      reason = await promptReason('Reason is required')
      if (!reason) return
    }
    let confirmed = true
    if (action === 'release') {
      confirmed = window.confirm(`Release this student's report card?`)
    }
    if (!confirmed) return
    try {
      await api.post('/report-cards/workflow/action', { action, term_id, student_id: studentId, reason })
      toast.success(`${STATUS_LABEL[action] || action} complete`)
      load()
    } catch (e) {
      toast.error(e.response?.data?.detail || 'Action failed')
    }
  }

  const copyLink = (token) => {
    navigator.clipboard?.writeText(`${window.location.origin}/report/${token}`)
    toast.success('Link copied')
  }

  const revokeLink = async (studentId) => {
    setOpenMenuId(null)
    if (!window.confirm('Revoke this parent link?')) return
    try {
      await api.post(`/report-cards/workflow/revoke-link?term_id=${termId}&student_id=${studentId}`)
      toast.success('Link revoked')
      load()
    } catch (e) { toast.error(e.response?.data?.detail || 'Could not revoke link.') }
  }

  const download = async (path) => {
    try {
      const r = await api.get(path, { responseType: 'blob' })
      const url = URL.createObjectURL(r.data)
      const a = document.createElement('a')
      a.href = url
      a.download = 'report-card-preview.pdf'
      a.click()
      URL.revokeObjectURL(url)
    } catch (e) {
      toast.error(e.response?.data?.detail || 'Could not generate PDF preview.')
    }
  }

  const menuItems = (studentId) => {
    const s = students.find(x => x.student_id === studentId)
    const w = statusOf(studentId)
    const items = []
    if (isAdmin && (w.status === 'submitted' || w.status === 'reviewed')) {
      items.push({ label: 'Return to draft', onClick: () => act('return_to_draft', studentId, true) })
    }
    if (isAdmin && (w.status === 'approved' || w.status === 'released')) {
      items.push({ label: 'Reopen', onClick: () => act('reopen', studentId, true) })
    }
    if (w.status === 'released' && w.public_token) {
      items.push({ label: 'Copy link', onClick: () => copyLink(w.public_token) })
    }
    if (isAdmin && w.status === 'released') {
      items.push({ label: 'Revoke link', onClick: () => revokeLink(studentId) })
    }
    return items
  }

  const downloadClassPdf = () => download(`/report-cards/pdf/class?term_id=${termId}&class_id=${classId}${arm ? `&arm=${encodeURIComponent(arm)}` : ''}`)

  const headerCount = students.length
  const summaryBar = (
    <section className="card" style={{ minWidth: 0, marginBottom: 18, overflowWrap: 'anywhere' }}>
      <h2 style={{ fontSize: 17, fontFamily: 'var(--font-display)', margin: '0 0 10px' }}>Status summary</h2>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginBottom: 10 }}>
        {[['draft', 'submitted', 'reviewed', 'approved', 'released', 'held']].flat().map((key, i) => {
          const count = counts[key]
          return (
            <span key={i} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '6px 10px', borderRadius: 20, border: '1px solid rgba(255,255,255,0.1)', background: 'rgba(255,255,255,0.03)', fontSize: 12.5, fontWeight: 500 }}>
              <span style={{ width: 8, height: 8, borderRadius: '50%', background: STATUS_COLOR[key] || '#94a3b8', display: 'inline-block' }} />
              {STATUS_LABEL[key]}: <strong>{count}</strong>
            </span>
          )
        })}
        <span style={{ marginLeft: 'auto', fontSize: 12, color: 'var(--text-muted)' }}>{headerCount} student{headerCount === 1 ? '' : 's'}</span>
      </div>
      <p style={{ margin: 0, fontSize: 13, color: 'var(--text-secondary)' }}>{nextLine}</p>
    </section>
  )

  const primaryButton = primary && (
    <Button
      onClick={openConfirm}
      loading={acting}
      disabled={acting || primary.eligible.length === 0}
      style={{ background: 'var(--gold-500)', color: 'var(--navy-950)', fontWeight: 600 }}
    >
      {acting ? <RefreshCw size={14} style={{ marginRight: 6 }} /> : null}
      {primary.label}
    </Button>
  )

  const confirmDialog = confirm && (
    <Modal title={`Confirm: ${confirm.label}`} onClose={() => setConfirm(null)} width={520}>
      <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 14 }}>
        This will <strong>{confirm.label.toLowerCase()}</strong> <strong>{confirm.affected}</strong> student{confirm.affected === 1 ? '' : 's'}.
        {confirm.skipped > 0 && ` <strong>{confirm.skipped}</strong> will be skipped.`}
      </div>
      {confirm.skippedList.length > 0 && (
        <div style={{ marginBottom: 14 }}>
          <p style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-secondary)', margin: '0 0 6px' }}>Skipped:</p>
          <ul style={{ margin: 0, paddingLeft: 16, fontSize: 12.5, color: 'var(--text-secondary)', maxHeight: 160, overflowY: 'auto' }}>
            {confirm.skippedList.map(x => (
              <li key={x.student_id} style={{ marginBottom: 3 }}>
                {x.full_name} — {x.reason}
              </li>
            ))}
          </ul>
        </div>
      )}
      <div style={{ marginTop: 16, display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
        <Button variant="ghost" onClick={() => setConfirm(null)}>Cancel</Button>
        <Button onClick={runConfirm} loading={acting} disabled={acting} style={{ background: 'var(--gold-500)', color: 'var(--navy-950)', fontWeight: 600 }}>
          Confirm {confirm.label}
        </Button>
      </div>
    </Modal>
  )

  const outcomesPanel = outcomes && outcomes.length > 0 && (
    <section className="card" style={{ minWidth: 0, marginTop: 16, overflowWrap: 'anywhere' }}>
      <h2 style={{ fontSize: 16, fontFamily: 'var(--font-display)', margin: '0 0 10px' }}>Outcomes</h2>
      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 10 }}>
        <span style={{ padding: '4px 10px', borderRadius: 20, background: 'rgba(34,197,94,0.12)', color: '#4ade80', fontSize: 12, fontWeight: 600 }}>
          Done: {outcomes.filter(o => o.outcome === 'done').length}
        </span>
        <span style={{ padding: '4px 10px', borderRadius: 20, background: 'rgba(239,68,68,0.12)', color: '#f87171', fontSize: 12, fontWeight: 600 }}>
          Held: {outcomes.filter(o => o.outcome === 'held').length}
        </span>
        <span style={{ padding: '4px 10px', borderRadius: 20, background: 'rgba(239,68,68,0.12)', color: '#f87171', fontSize: 12, fontWeight: 600 }}>
          Errors: {outcomes.filter(o => o.outcome === 'error').length}
        </span>
      </div>
      <ul style={{ margin: 0, paddingLeft: 16, fontSize: 12.5, color: 'var(--text-secondary)', maxHeight: 220, overflowY: 'auto' }}>
        {outcomes.map(o => (
          <li key={o.student_id} style={{ marginBottom: 4, display: 'flex', gap: 8 }}>
            <span style={{ flexShrink: 0, fontSize: 11, fontWeight: 700, textTransform: 'uppercase', color: o.outcome === 'done' ? '#4ade80' : o.outcome === 'held' ? '#f87171' : '#f87171' }}>
              {o.outcome}
            </span>
            <span>{o.student_id.slice(0, 8)}</span>{o.reason && ` — ${o.reason}`}
          </li>
        ))}
      </ul>
    </section>
  )

  return (
    <div style={{ minWidth: 0 }}>
      {confirm && confirmDialog}
      <PageHeader
        title="Class Results"
        subtitle="Review positions, completeness and report-card workflow for the selected term, class and arm."
        action={data && <Button onClick={downloadClassPdf}>Download class PDF</Button>}
      />
      {!data && <div style={{ color: 'var(--text-muted)' }}>Choose a term and class to load results.</div>}
      {data && (
        <>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 10, flexWrap: 'wrap' }}>
            {summaryBar}
          </div>
          {primaryButton}
          <div style={{ marginTop: 10 }}>
            {!selectMode && (
              <Button variant="secondary" size="sm" onClick={() => setSelectMode(true)}>
                Select students
              </Button>
            )}
            {selectMode && (
              <>
                <Button variant="secondary" size="sm" onClick={() => setSelectMode(false)}>Done selecting</Button>
                <span style={{ fontSize: 12, color: 'var(--text-muted)', marginLeft: 8 }}>{selected.size} selected</span>
              </>
            )}
          </div>
          <ModuleBanner module={module} />
          {loading ? <Spinner /> : (
            <>
              {held.length > 0 && (
                <section className="card" style={{ marginBottom: 16 }}>
                  <h2 style={{ fontSize: 16, marginTop: 0 }}>Held for fees ({held.length})</h2>
                  {held.map(s => <p key={s.student_id}>{s.student_id.slice(0, 8)}: {s.hold_reason}</p>)}
                </section>
              )}
              {released.length > 0 && (
                <section className="card" style={{ marginBottom: 16 }}>
                  <h2 style={{ fontSize: 16, marginTop: 0 }}>Released ({released.length})</h2>
                  {released.map(s => (
                    <p key={s.student_id} style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                      {s.student_id.slice(0, 8)}
                      {s.public_token && (
                        <Button size="sm" onClick={() => copyLink(s.public_token)}>Copy link</Button>
                      )}
                      <Button size="sm" variant="secondary" onClick={() => revokeLink(s.student_id)}>Revoke link</Button>
                    </p>
                  ))}
                </section>
              )}
              {incomplete.length > 0 && (
                <section className="card" style={{ marginBottom: 16 }}>
                  <h2 style={{ fontSize: 16, marginTop: 0 }}>Incomplete students ({incomplete.length})</h2>
                  {incomplete.map(s => (
                    <p key={s.student_id}><strong>{s.full_name}</strong>: {missingLines(s)}</p>
                  ))}
                </section>
              )}
              <div className="card table-wrap">
                <table className="report-table">
                  <thead>
                    <tr>
                      {selectMode && <th style={{ width: 40 }} />}
                      <th>Student</th>
                      <th>Position</th>
                      <th>Average</th>
                      <th>Total</th>
                      <th>Status</th>
                      <th style={{ width: 170 }}>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {students.map(s => {
                      const w = statusOf(s.student_id)
                      const { label, color, icon } = statusBadge(w.status, w.hold_reason)
                      const isSelected = selected.has(s.student_id)
                      return (
                        <tr key={s.student_id} style={{ position: 'relative' }}>
                          {selectMode && (
                            <td style={{ padding: '8px 10px', fontSize: 13 }}>
                              <input
                                type="checkbox"
                                checked={isSelected}
                                onChange={() => toggleSelect(s.student_id)}
                                style={{ width: 16, height: 16, accentColor: 'var(--gold-500)' }}
                              />
                            </td>
                          )}
                          <td style={{ padding: '8px 10px', fontSize: 13, whiteSpace: 'nowrap' }}>{s.full_name}</td>
                          <td style={{ padding: '8px 10px', fontSize: 13 }}>{s.position || '—'}</td>
                          <td style={{ padding: '8px 10px', fontSize: 13 }}>{s.average_percent ?? '—'}</td>
                          <td style={{ padding: '8px 10px', fontSize: 13 }}>{s.total ?? '—'}</td>
                          <td style={{ padding: '8px 10px', fontSize: 12, fontWeight: 600, color }}>
                            {icon} {label}
                          </td>
                          <td style={{ padding: '8px 6px', fontSize: 12 }}>
                            <div style={{ display: 'flex', gap: 4 }}>
                              <Button size="sm" variant="ghost" onClick={() => setOpenMenuId(openMenuId === studentId ? null : studentId)}>
                                Actions <ChevronDown size={12} />
                              </Button>
                              {openMenuId === studentId && (
                                <div style={{ position: 'absolute', top: '100%', right: 0, background: 'var(--navy-800)', border: '1px solid var(--border)', borderRadius: 'var(--radius-sm)', padding: '6px 0', minWidth: 140, zIndex: 10, boxShadow: 'var(--shadow-lg)' }}>
                                  {menuItems(s.student_id).map((item, i) => (
                                    <button
                                      key={i}
                                      onClick={(e) => { e.stopPropagation(); item.onClick() }}
                                      style={{ display: 'block', width: '100%', textAlign: 'left', padding: '6px 12px', fontSize: 12.5, background: 'none', border: 'none', color: 'var(--text-primary)', cursor: 'pointer', borderBottom: '1px solid rgba(255,255,255,0.05)' }}
                                    >
                                      {item.label}
                                    </button>
                                  ))}
                                  {menuItems(s.student_id).length === 0 && <div style={{ padding: '6px 12px', fontSize: 12, color: 'var(--text-muted)' }}>No actions available</div>}
                                </div>
                              )}
                            </div>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
                {!students.length && <div style={{ color: 'var(--text-muted)', fontSize: 13, padding: 12 }}>No students found.</div>}
              </div>
              {outcomesPanel}
            </>
          )}
        </>
      )}
    </div>
  )
}

function ModuleBanner({ module }) {
  if (!module || module.state === 'active') return null
  const trial = module.state === 'trial'
  const days = module.trial_ends_at ? Math.ceil((new Date(module.trial_ends_at).getTime() - Date.now()) / 86400000) : null
  return <div className="card" style={{ marginBottom: 16, color: trial ? '#fbbf24' : '#f87171' }}>{trial ? `Free trial — ${Math.max(0, days || 0)} days left. PDF previews are watermarked.` : 'Report Cards is locked or read-only. Contact your SchoolPay account manager to unlock it.'}</div>
}
