// src/pages/ClassResults.jsx
// Class-level report-card workflow. All stage rules, allowed actions and the
// next class step come from the server (GET workflow/status); the UI only
// renders them and collects confirmation.

import { Fragment, useEffect, useState } from 'react'
import {
  AlertCircle, CheckCircle2, Clock, ChevronDown, RefreshCw,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../lib/api'
import friendlyError from '../lib/friendlyError'
import { normaliseBulkOutcomes, outcomeCounts } from '../lib/reportOutcomes'
import { useAuth } from '../lib/auth'
import { PageHeader, Button, Select, Spinner, Modal } from '../components/ui'

const STATUS_LABEL = {
  draft: 'In progress', submitted: 'Submitted', reviewed: 'Under review',
  approved: 'Approved', released: 'Released', held: 'Held for unpaid fees',
}
const STATUS_COLOR = {
  draft: '#94a3b8', submitted: '#fbbf24', reviewed: '#60a5fa',
  approved: '#4ade80', released: '#818cf8', held: '#f87171',
}

function statusBadge(status, holdReason) {
  const key = holdReason ? 'held' : status
  return {
    label: STATUS_LABEL[key] || status,
    color: STATUS_COLOR[key] || '#94a3b8',
    icon: key === 'held' ? <AlertCircle size={10} /> : (
      status === 'draft' ? <Clock size={10} /> : <CheckCircle2 size={10} />
    ),
  }
}

function missingLines(missing) {
  return (missing || []).map(m => `${m.subject} — ${m.component}`).join(', ')
}

export default function ClassResults() {
  const { user } = useAuth()
  const isAdmin = user?.role === 'school_admin'
  const [terms, setTerms] = useState([])
  const [arms, setArms] = useState([])
  const [termId, setTermId] = useState('')
  const [classId, setClassId] = useState('')
  const [arm, setArm] = useState('')
  const [data, setData] = useState(null)
  const [statusInfo, setStatusInfo] = useState(null)
  const [module, setModule] = useState(null)
  const [loading, setLoading] = useState(false)
  const [selectMode, setSelectMode] = useState(false)
  const [selected, setSelected] = useState(new Set())
  const [confirm, setConfirm] = useState(null)
  const [reasonDialog, setReasonDialog] = useState(null)
  const [reasonText, setReasonText] = useState('')
  const [outcomes, setOutcomes] = useState(null)
  const [openMenuId, setOpenMenuId] = useState(null)
  const [acting, setActing] = useState(false)
  const [howOpen, setHowOpen] = useState(false)

  useEffect(() => {
    Promise.all([
      api.get('/academic/terms'),
      api.get('/modules'),
    ]).then(([t, m]) => {
      setTerms(t.data?.data || [])
      setModule((m.data?.data || []).find(x => x.module_key === 'report_cards'))
    }).catch(() => toast.error('Could not load results setup.'))
  }, [])

  useEffect(() => {
    if (!termId) { setArms([]); setClassId(''); setArm(''); return }
    api.get(`/report-cards/my-arms?term_id=${encodeURIComponent(termId)}`)
      .then(r => { setArms(r.data?.data || []); setClassId(''); setArm('') })
      .catch(e => toast.error(friendlyError(e)))
  }, [termId])

  const load = async (keepOutcomes = false) => {
    if (!termId || !classId) return
    setLoading(true)
    if (!keepOutcomes) setOutcomes(null)
    try {
      const query = `term_id=${termId}&class_id=${classId}${arm ? `&arm=${encodeURIComponent(arm)}` : ''}`
      const [r, st] = await Promise.all([
        api.get(`/report-cards/results?${query}`),
        api.get(`/report-cards/workflow/status?${query}`),
      ])
      setData(r.data?.data || null)
      setStatusInfo(st.data?.data || null)
    } catch (e) {
      setData(null)
      setStatusInfo(null)
      console.log('Report card results request failed:', e.response?.status, e.response?.data)
      toast.error(friendlyError(e))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [termId, classId, arm])

  const next = statusInfo?.next_action || null
  const flow = (statusInfo && Array.isArray(statusInfo.flow)) ? statusInfo.flow : []
  const settingsInEffect = statusInfo?.settings_in_effect || null
  const workflowByStudent = (statusInfo?.students || []).reduce((acc, row) => {
    acc[row.student_id] = row
    return acc
  }, {})

  const students = (data && data.students) || []
  const incomplete = (data && data.incomplete) || []
  const held = Array.isArray(statusInfo?.students) ? statusInfo.students.filter(s => s.hold_reason) : []
  const released = Array.isArray(statusInfo?.students) ? statusInfo.students.filter(s => s.status === 'released') : []

  const toggleSelect = (studentId) => {
    setSelected(prev => {
      const nextSet = new Set(prev)
      if (nextSet.has(studentId)) nextSet.delete(studentId)
      else nextSet.add(studentId)
      return nextSet
    })
  }

  const allSelected = students.length > 0 && students.every(s => selected.has(s.student_id))

  const openConfirm = () => {
    if (!next) return
    const ids = selectMode && selected.size > 0
      ? next.student_ids.filter(id => selected.has(id))
      : (next.student_ids || [])
    if (!ids.length) return
    setConfirm({
      action: next.action,
      label: next.label,
      affected: ids.length,
      skipped: next.skipped_count || 0,
      skippedList: Array.isArray(next.skipped) ? next.skipped : [],
      notes: Array.isArray(next.notes) ? next.notes : [],
      targetIds: ids,
    })
    setOutcomes(null)
  }

  const runConfirm = async () => {
    if (!confirm) return
    setActing(true)
    try {
      const res = await api.post('/report-cards/workflow/bulk', {
        action: confirm.action, term_id: termId, student_ids: confirm.targetIds,
      })
      setOutcomes(normaliseBulkOutcomes(res.data?.data, statusInfo?.students))
    } catch (e) {
      console.log('Report card bulk request failed:', e.response?.status, e.response?.data)
      toast.error(friendlyError(e))
    } finally {
      setActing(false)
      setConfirm(null)
      setSelectMode(false)
      setSelected(new Set())
      // Keep the outcomes panel visible after the workflow status reload.
      load(true)
    }
  }

  // ── Per-student exception actions (server allowed_actions) ──
  const runAction = async (action, studentId, reason = null) => {
    try {
      await api.post('/report-cards/workflow/action', { action, term_id: termId, student_id: studentId, reason })
      toast.success(`${STATUS_LABEL[action] || 'Action'} complete`)
      load()
    } catch (e) {
      toast.error(friendlyError(e))
    }
  }

  const act = (action, studentId, reasonRequired = false) => {
    setOpenMenuId(null)
    if (reasonRequired) {
      setReasonText('')
      setReasonDialog({ action, studentId })
      return
    }
    return runAction(action, studentId)
  }

  const submitReason = () => {
    if (!reasonDialog || !reasonText.trim()) return
    const { action, studentId } = reasonDialog
    setReasonDialog(null)
    return runAction(action, studentId, reasonText.trim())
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
    } catch (e) { toast.error(friendlyError(e)) }
  }

  const menuItems = (studentId) => {
    const w = workflowByStudent[studentId] || {}
    const actions = w.allowed_actions || []
    const items = []
    if (actions.includes('return_to_draft')) {
      items.push({ label: 'Send back to teacher', onClick: () => act('return_to_draft', studentId, true) })
    }
    if (actions.includes('reopen')) {
      items.push({ label: w.status === 'released' ? 'Undo release' : 'Undo approval', onClick: () => act('reopen', studentId, true) })
    }
    if (w.status === 'released' && w.public_token) {
      items.push({ label: 'Copy link', onClick: () => copyLink(w.public_token) })
    }
    if (isAdmin && w.status === 'released') {
      items.push({ label: 'Revoke link', onClick: () => revokeLink(studentId) })
    }
    return items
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
      toast.error(friendlyError(e))
    }
  }

  const confirmDialog = confirm && (
    <Modal
      title={`Confirm: ${confirm.label}`}
      onClose={() => setConfirm(null)}
      width={520}
      dismissible={false}
      footer={(
        <>
          <Button variant="ghost" onClick={() => setConfirm(null)}>Cancel</Button>
          <Button onClick={runConfirm} loading={acting} disabled={acting} style={{ background: 'var(--gold-500)', color: 'var(--navy-950)', fontWeight: 600 }}>
            Confirm {confirm.label}
          </Button>
        </>
      )}
    >
      <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 14 }}>
        This will <strong>{confirm.label.toLowerCase()}</strong> <strong>{confirm.affected}</strong> student{confirm.affected === 1 ? '' : 's'}.
        {confirm.skipped > 0 && ` <strong>${confirm.skipped}</strong> will be skipped.`}
      </div>
      {confirm.skippedList?.length > 0 && (
        <div style={{ marginBottom: 12 }}>
          <p style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-secondary)', margin: '0 0 6px' }}>Skipped:</p>
          <ul style={{ margin: 0, paddingLeft: 16, fontSize: 12.5, color: 'var(--text-secondary)' }}>
            {confirm.skippedList.map(x => (
              <li key={x.student_id} style={{ marginBottom: 3 }}>{x.full_name} — {x.reason}</li>
            ))}
          </ul>
        </div>
      )}
      {confirm.notes?.length > 0 && (
        <div>
          <p style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-secondary)', margin: '0 0 6px' }}>Note:</p>
          <ul style={{ margin: 0, paddingLeft: 16, fontSize: 12.5, color: 'var(--text-secondary)' }}>
            {confirm.notes.map(x => (
              <li key={x.student_id} style={{ marginBottom: 3 }}>{x.full_name} — {x.reason}</li>
            ))}
          </ul>
        </div>
      )}
    </Modal>
  )

  const reasonModal = reasonDialog && (
    <Modal
      title={`Reason for ${STATUS_LABEL[reasonDialog.action] || reasonDialog.action}`}
      onClose={() => setReasonDialog(null)}
      width={480}
      dismissible={false}
      footer={(
        <>
          <Button variant="ghost" onClick={() => setReasonDialog(null)}>Cancel</Button>
          <Button onClick={submitReason} disabled={!reasonText.trim()} style={{ background: 'var(--gold-500)', color: 'var(--navy-950)', fontWeight: 600 }}>
            Continue
          </Button>
        </>
      )}
    >
      <p style={{ fontSize: 13, color: 'var(--text-secondary)', marginTop: 0 }}>
        {reasonDialog.action === 'reopen' && workflowByStudent[reasonDialog.studentId]?.status === 'released'
          ? 'This card will stop being public. Its shared link will no longer work, and the card goes back to In progress.'
          : 'This card goes back to In progress. Teachers can edit scores and remarks again. Any shared link will stop working.'}
      </p>
      <p style={{ fontSize: 12, color: 'var(--text-muted)' }}>
        Give a short reason. It will be recorded in the report card history.
      </p>
      {(reasonDialog.action === 'return_to_draft' || reasonDialog.action === 'reopen') && statusInfo?.positions_on && (
        <p style={{ fontSize: 13, color: '#fbbf24', marginBottom: 12 }}>
          Other students' positions in this class were calculated with the old scores. After correcting, approve the class again.
        </p>
      )}
      <textarea
        autoFocus
        value={reasonText}
        onChange={e => setReasonText(e.target.value)}
        rows={4}
        placeholder="Type a reason…"
        style={{
          width: '100%', boxSizing: 'border-box', padding: 10,
          background: 'var(--navy-800)', border: '1px solid rgba(255,255,255,0.1)',
          borderRadius: 'var(--radius-sm)', color: 'var(--text-primary)', fontSize: 13,
        }}
      />
    </Modal>
  )

  const outcomeTotals = outcomeCounts(outcomes)
  const outcomesPanel = outcomes && outcomes.length > 0 && (
    <section className="card" style={{ minWidth: 0, marginTop: 16, overflowWrap: 'anywhere' }}>
      <h2 style={{ fontSize: 16, fontFamily: 'var(--font-display)', margin: '0 0 10px' }}>Outcomes</h2>
      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 10 }}>
        <span style={{ padding: '4px 10px', borderRadius: 20, background: 'rgba(34,197,94,0.12)', color: '#4ade80', fontSize: 12, fontWeight: 600, whiteSpace: 'nowrap' }}>
          Released: {outcomeTotals.released + outcomeTotals.done}
        </span>
        <span style={{ padding: '4px 10px', borderRadius: 20, background: 'rgba(239,68,68,0.12)', color: '#f87171', fontSize: 12, fontWeight: 600, whiteSpace: 'nowrap' }}>
          Held: {outcomeTotals.held}
        </span>
        <span style={{ padding: '4px 10px', borderRadius: 20, background: 'rgba(239,68,68,0.12)', color: '#f87171', fontSize: 12, fontWeight: 600, whiteSpace: 'nowrap' }}>
          Errors: {outcomeTotals.error}
        </span>
      </div>
      <ul style={{ margin: 0, paddingLeft: 16, fontSize: 12.5, color: 'var(--text-secondary)', maxHeight: 220, overflowY: 'auto' }}>
        {outcomes.map(o => (
          <li key={o.student_id} style={{ marginBottom: 4, display: 'flex', gap: 8 }}>
            <span style={{ flexShrink: 0, fontSize: 11, fontWeight: 700, textTransform: 'uppercase', color: o.outcome === 'released' || o.outcome === 'done' ? '#4ade80' : '#f87171' }}>
              {o.outcome === 'done' ? 'released' : o.outcome}
            </span>
            <span>{o.full_name || String(o.student_id).slice(0, 8)}</span>
            {o.reason && ` — ${friendlyError(o.reason)}`}
            {o.notice && !o.reason && ` — ${friendlyError(o.notice)}`}
          </li>
        ))}
      </ul>
    </section>
  )

  return (
    <div style={{ minWidth: 0 }}>
      {confirm && confirmDialog}
      {reasonDialog && reasonModal}
      <PageHeader
        title="Class Results"
        subtitle="Review positions, completeness and report-card workflow for the selected term, class and arm."
        action={data && <Button onClick={() => download(`/report-cards/pdf/class?term_id=${termId}&class_id=${classId}${arm ? `&arm=${encodeURIComponent(arm)}` : ''}`)}>Download class PDF</Button>}
      />
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(min(100%,180px),1fr))', gap: 12, marginBottom: 18 }}>
        <Select label="Term" value={termId} onChange={e => { setTermId(e.target.value); setClassId(''); setArm(''); }}>
          <option value="">Select term…</option>
          {terms.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
        </Select>
        <Select label="Class" value={classId} onChange={e => { setClassId(e.target.value); setArm(''); }}>
          <option value="">Select class…</option>
          {[...new Map(arms.map(a => [a.class_id, { id: a.class_id, name: a.class_name || a.class_id }])).values()].map(c => (
            <option key={c.id} value={c.id}>{c.name}</option>
          ))}
        </Select>
        <Select label="Arm" value={arm} onChange={e => setArm(e.target.value)}>
          <option value="">Whole class</option>
          {[...new Set(arms.filter(a => a.class_id === classId).map(a => a.arm).filter(Boolean))].map(a => (
            <option key={a} value={a}>{a}</option>
          ))}
        </Select>
      </div>

      {!data && <div style={{ color: 'var(--text-muted)' }}>Choose a term and class to load results.</div>}
      {data && (
        <>
          <section className="card" style={{ minWidth: 0, marginBottom: 18 }}>
            <button
              type="button"
              onClick={() => setHowOpen(o => !o)}
              style={{ width: '100%', display: 'flex', alignItems: 'center', gap: 8, background: 'none', border: 'none', color: 'var(--text-primary)', cursor: 'pointer', fontSize: 15, fontWeight: 600, textAlign: 'left' }}
            >
              <ChevronDown size={14} style={{ transform: howOpen ? 'rotate(180deg)' : 'none' }} /> How this works
            </button>
            {howOpen && (
              <div style={{ marginTop: 12, display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit,minmax(min(100%,260px),1fr))' }}>
                <div>
                  <strong style={{ fontSize: 13 }}>Teacher</strong>
                  <ul style={{ margin: '6px 0 0', paddingLeft: 18, fontSize: 12.5, color: 'var(--text-secondary)' }}>
                    <li>Enter scores and class-teacher remarks for your assigned subjects and arms.</li>
                    <li>Submit a class when all scores are in; incomplete students are skipped and listed.</li>
                    <li>Send a card back to In progress if the admin asks for a correction.</li>
                  </ul>
                </div>
                <div>
                  <strong style={{ fontSize: 13 }}>School administrator</strong>
                  <ul style={{ margin: '6px 0 0', paddingLeft: 18, fontSize: 12.5, color: 'var(--text-secondary)' }}>
                    <li>Approve class reviews and approves submitted cards in one step.</li>
                    <li>Release approved cards to give parents a link; unpaid balances stay Approved.</li>
                    <li>Undo approval or release to return a card to In progress.</li>
                  </ul>
                </div>
              </div>
            )}
          </section>

          {statusInfo && (
            <section className="card" style={{ minWidth: 0, marginBottom: 18 }}>
              <h2 style={{ fontSize: 17, fontFamily: 'var(--font-display)', margin: '0 0 10px' }}>Report card flow</h2>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 8 }}>
                {flow.filter(f => ['draft', 'submitted', 'approved', 'released'].includes(f.status)).map(f => {
                  const current = f.status === statusInfo.current_stage
                  return (
                    <span key={f.status} style={{
                      padding: '6px 10px', borderRadius: 20, fontSize: 12.5, fontWeight: 600,
                      border: `1px solid ${current ? 'var(--gold-500)' : 'rgba(255,255,255,0.1)'}`,
                      background: current ? 'rgba(212,168,67,0.12)' : 'rgba(255,255,255,0.03)',
                      color: current ? 'var(--gold-400)' : 'var(--text-secondary)',
                    }}>
                      {f.label}: {f.count}
                    </span>
                  )
                })}
                {(statusInfo.counts?.held || 0) > 0 && (
                  <span style={{ padding: '6px 10px', borderRadius: 20, fontSize: 12.5, fontWeight: 600, border: '1px solid rgba(239,68,68,0.25)', color: '#f87171' }}>
                    Held: {statusInfo.counts?.held || 0}
                  </span>
                )}
              </div>
              <p style={{ margin: 0, fontSize: 13, color: 'var(--text-secondary)' }}>{statusInfo.message || 'Choose a term and class to see the workflow.'}</p>
              <p style={{ margin: '6px 0 0', fontSize: 12, color: 'var(--text-muted)' }}>
                {statusInfo.positions_on
                  ? 'Positions are on for this class: the whole class moves together. Every student must be complete before submission and approved before release.'
                  : 'Positions are off for this class: students move independently, and incomplete students are skipped and listed.'}
              </p>
              {settingsInEffect && (
                <>
                  <p style={{ margin: '8px 0 0', fontSize: 12.5, color: 'var(--text-secondary)' }}>
                    Settings in effect: {settingsInEffect.template_key === 'compact' ? 'Compact' : 'Classic'} ·
                    {' '}Positions {settingsInEffect.show_position ? 'on' : 'off'} ·
                    {' '}{settingsInEffect.decimals} decimal{settingsInEffect.decimals === 1 ? '' : 's'} ·
                    {' '}Fee hold {settingsInEffect.hold_until_fees_cleared ? 'on' : 'off'} ·
                    {' '}{settingsInEffect.grade_scale_name}
                    {isAdmin && <> · <a href="/report-cards/settings" style={{ color: 'var(--gold-400)' }}>Change settings</a></>}
                  </p>
                  <small style={{ display: 'block', marginTop: 4, color: 'var(--text-muted)' }}>
                    Cards are frozen when approved; later setting changes do not affect approved cards.
                  </small>
                </>
              )}
              {next && (
                <div style={{ marginTop: 14 }}>
                  <Button
                    onClick={openConfirm}
                    loading={acting}
                    disabled={acting}
                    style={{ background: 'var(--gold-500)', color: 'var(--navy-950)', fontWeight: 600 }}
                  >
                    {acting ? <RefreshCw size={14} /> : null}
                    {next.label}
                  </Button>
                </div>
              )}
            </section>
          )}

          {!next && (
            <div style={{ marginBottom: 12 }}>
              <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                {isAdmin ? 'Admin actions appear here as students move through the workflow.' : 'Only the class teacher can submit this class.'}
              </span>
            </div>
          )}

          {!selectMode && (
            <Button variant="secondary" size="sm" onClick={() => setSelectMode(true)}>Select students</Button>
          )}
          {selectMode && (
            <>
              <Button variant="secondary" size="sm" onClick={() => setSelectMode(false)}>Done selecting</Button>
              <span style={{ fontSize: 12, color: 'var(--text-muted)', marginLeft: 8 }}>{selected.size} selected</span>
            </>
          )}

          <ModuleBanner module={module} />
          {loading ? <Spinner /> : (
            <>
              {held.length > 0 && (
                <section className="card" style={{ marginBottom: 16 }}>
                  <h2 style={{ fontSize: 16, marginTop: 0 }}>Held for fees ({held.length})</h2>
                  {held.map(s => <p key={s.student_id}>{s.full_name || String(s.student_id).slice(0, 8)}: {s.hold_reason}</p>)}
                </section>
              )}
              {released.length > 0 && (
                <section className="card" style={{ marginBottom: 16 }}>
                  <h2 style={{ fontSize: 16, marginTop: 0 }}>Released ({released.length})</h2>
                  {released.map(s => (
                    <p key={s.student_id} style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                      {s.full_name || String(s.student_id).slice(0, 8)}
                      {s.public_token && <Button size="sm" onClick={() => copyLink(s.public_token)}>Copy link</Button>}
                      {isAdmin && <Button size="sm" variant="secondary" onClick={() => revokeLink(s.student_id)}>Revoke link</Button>}
                    </p>
                  ))}
                </section>
              )}
              {incomplete.length > 0 && (
                <section className="card" style={{ marginBottom: 16 }}>
                  <h2 style={{ fontSize: 16, marginTop: 0 }}>Incomplete students ({incomplete.length})</h2>
                  {incomplete.map(s => <p key={s.student_id}><strong>{s.full_name}</strong>: {missingLines(s.missing)}</p>)}
                </section>
              )}
              <div className="card" style={{ minWidth: 0 }}>
                <div className="table-wrap"><table className="report-card-table report-card-table-wide report-table" style={{ minWidth: 620 }}>
                  <thead>
                    <tr>
                      {selectMode && <th style={{ width: 40, minWidth: 40 }}><input type="checkbox" checked={allSelected} onChange={() => {
                        if (allSelected) setSelected(new Set())
                        else setSelected(new Set(students.map(s => s.student_id)))
                      }} /></th>}
                      <th style={{ minWidth: 160 }}>Student</th><th style={{ minWidth: 80 }}>Position</th><th style={{ minWidth: 80 }}>Average</th><th style={{ minWidth: 80 }}>Total</th><th style={{ minWidth: 130 }}>Status</th><th className="actions-cell">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {students.map(s => {
                      const w = workflowByStudent[s.student_id] || {}
                      const { label, color, icon } = statusBadge(w.status || 'draft', w.hold_reason)
                      const items = menuItems(s.student_id)
                      return (
                        <Fragment key={s.student_id}>
                          <tr>
                            {selectMode && (
                              <td style={{ padding: '8px 10px', fontSize: 13 }}>
                                <input type="checkbox" checked={selected.has(s.student_id)} onChange={() => toggleSelect(s.student_id)} style={{ width: 16, height: 16, accentColor: 'var(--gold-500)' }} />
                              </td>
                            )}
                            <td className="nowrap-cell" style={{ padding: '8px 10px', fontSize: 13 }}>{s.full_name}</td>
                            <td className="nowrap-cell" style={{ padding: '8px 10px', fontSize: 13 }}>{s.position || '—'}</td>
                            <td className="nowrap-cell" style={{ padding: '8px 10px', fontSize: 13 }}>{s.average_percent ?? '—'}</td>
                            <td className="nowrap-cell" style={{ padding: '8px 10px', fontSize: 13 }}>{s.total ?? '—'}</td>
                            <td className="nowrap-cell" style={{ padding: '8px 10px', fontSize: 12, fontWeight: 600, color }}>{icon} {label}</td>
                            <td className="actions-cell" style={{ padding: '8px 6px', fontSize: 12 }}>
                              <Button size="sm" variant="ghost" onClick={() => setOpenMenuId(openMenuId === s.student_id ? null : s.student_id)}>
                                Actions <ChevronDown size={12} />
                              </Button>
                            </td>
                          </tr>
                          {openMenuId === s.student_id && (
                            <tr className="card-actions-row">
                              <td colSpan={selectMode ? 7 : 6} style={{ padding: '8px 10px', borderTop: 'none' }}>
                                <div className="row-actions" style={{ width: 'auto', minWidth: 0, maxWidth: 'none', flexWrap: 'wrap' }}>
                                  {items.map((item, i) => (
                                    <Button key={i} size="sm" variant="secondary" onClick={item.onClick}>{item.label}</Button>
                                  ))}
                                  {items.length === 0 && <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>No actions available</span>}
                                </div>
                              </td>
                            </tr>
                          )}
                        </Fragment>
                      )
                    })}
                  </tbody>
                </table></div>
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
