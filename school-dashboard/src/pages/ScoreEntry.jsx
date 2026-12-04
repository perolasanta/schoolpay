// src/pages/ScoreEntry.jsx
// Teacher/admin score grid. No calculations or release workflow here.

import { useEffect, useMemo, useRef, useState } from 'react'
import { AlertCircle, Lock, Save } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../lib/api'
import { useAuth } from '../lib/auth'
import { PageHeader, Button, Select, Skeleton } from '../components/ui'

const sel = {
  background: 'var(--navy-800)', border: '1px solid rgba(255,255,255,0.1)',
  borderRadius: 'var(--radius-sm)', padding: '9px 12px',
  color: 'var(--text-primary)', width: '100%', fontSize: 13,
}
const th = { textAlign: 'left', fontSize: 11, textTransform: 'uppercase', color: 'var(--text-muted)', padding: '9px 10px', whiteSpace: 'nowrap' }
const td = { padding: '7px 10px', fontSize: 13, borderTop: '1px solid var(--border)' }

const emptyGrid = { students: [], components: [], scores: {} }

function ModuleBanner({ module }) {
  if (!module || module.state === 'active') return null
  if (module.state === 'trial') {
    const days = module.trial_ends_at
      ? Math.ceil((new Date(module.trial_ends_at).getTime() - Date.now()) / 86400000)
      : null
    return (
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, background: 'rgba(245,158,11,0.10)', border: '1px solid rgba(245,158,11,0.25)', color: '#fbbf24', borderRadius: 'var(--radius-sm)', padding: '10px 14px', fontSize: 13, marginBottom: 16 }}>
        <AlertCircle size={16} style={{ flexShrink: 0 }} />
        <span>Free trial {Number.isFinite(days) ? `— ${Math.max(0, days)} day${days === 1 ? '' : 's'} left` : 'active'}. Scores are marked TRIAL and cannot be released until the module is unlocked.</span>
      </div>
    )
  }
  return (
    <div style={{ display: 'flex', alignItems: 'flex-start', gap: 8, background: 'rgba(239,68,68,0.10)', border: '1px solid rgba(239,68,68,0.25)', color: '#f87171', borderRadius: 'var(--radius-sm)', padding: '10px 14px', fontSize: 13, marginBottom: 16 }}>
      <Lock size={16} style={{ flexShrink: 0, marginTop: 2 }} />
      <span>
        {module.state === 'locked' ? 'Report Cards is locked for your school.' : 'Report Cards is read-only (trial ended or suspended).'}
        {' '}To unlock permanently, make a bank transfer to SchoolPay and contact your SchoolPay account manager with your school name and payment reference.
      </span>
    </div>
  )
}

export default function ScoreEntry() {
  const { user } = useAuth()
  const isAdmin = user?.role === 'school_admin'
  const [terms, setTerms] = useState([])
  const [sessions, setSessions] = useState([])
  const [classes, setClasses] = useState([])
  const [subjects, setSubjects] = useState([])
  const [assignments, setAssignments] = useState([])
  const [armsByClass, setArmsByClass] = useState({})
  const [module, setModule] = useState(null)
  const [termId, setTermId] = useState('')
  const [classId, setClassId] = useState('')
  const [arm, setArm] = useState('')
  const [subjectId, setSubjectId] = useState('')
  const [grid, setGrid] = useState(emptyGrid)
  const [values, setValues] = useState({})
  const [original, setOriginal] = useState({})
  const [loadingGrid, setLoadingGrid] = useState(false)
  const [saving, setSaving] = useState(false)
  const [loadError, setLoadError] = useState('')
  const cellRefs = useRef({})

  useEffect(() => {
    Promise.all([
      api.get('/academic/terms'),
      api.get('/academic/sessions'),
      api.get('/academic/classes'),
      api.get('/report-cards/scores/my-assignments'),
      api.get('/modules'),
    ]).then(([t, s, c, a, m]) => {
      setTerms(t.data?.data || [])
      setSessions(s.data?.data || [])
      setClasses(c.data?.data || [])
      setAssignments(a.data?.data?.subject_teacher || [])
      setModule((m.data?.data || []).find(x => x.module_key === 'report_cards') || null)
    }).catch(() => setLoadError('Could not load score setup.'))

    if (isAdmin) {
      api.get('/report-cards/subjects').then(res => setSubjects(res.data?.data || [])).catch(() => {})
    }
  }, [isAdmin])

  const selectedTerm = terms.find(t => t.id === termId)
  const sessionId = selectedTerm?.session_id

  useEffect(() => {
    if (!sessionId) { setArmsByClass({}); return }
    api.get(`/students/class-summary?session_id=${sessionId}`)
      .then(res => {
        const map = {}
        for (const row of res.data?.data || []) {
          map[row.class_id] = (row.arms || []).map(a => a.arm).filter(Boolean)
        }
        setArmsByClass(map)
      })
      .catch(() => {})
  }, [sessionId])

  const classOptions = useMemo(() => {
    if (isAdmin) return classes
    const ids = [...new Set(assignments.map(a => a.class_id))]
    return classes.filter(c => ids.includes(c.id))
  }, [isAdmin, classes, assignments])

  const armOptions = useMemo(() => {
    if (isAdmin) return armsByClass[classId] || []
    return [...new Set(assignments.filter(a => a.class_id === classId).map(a => a.arm).filter(Boolean))]
  }, [isAdmin, armsByClass, assignments, classId])

  const assignmentSubjects = useMemo(() => {
    const map = new Map()
    for (const a of assignments) {
      if (a.subject_id && a.subject_name) map.set(a.subject_id, { id: a.subject_id, name: a.subject_name })
    }
    return [...map.values()]
  }, [assignments])

  const subjectOptions = useMemo(() => {
    if (isAdmin) return subjects
    return assignmentSubjects.filter(s => assignments.some(
      a => a.class_id === classId && a.subject_id === s.id && (a.arm || null) === (arm || null)
    ))
  }, [isAdmin, subjects, assignmentSubjects, assignments, classId, arm])

  const canWrite = module?.state === 'trial' || module?.state === 'active'
  const ready = Boolean(termId && classId && subjectId)

  useEffect(() => {
    if (!ready) { setGrid(emptyGrid); setValues({}); setOriginal({}); return }
    setLoadingGrid(true)
    setLoadError('')
    const params = new URLSearchParams({ class_id: classId, subject_id: subjectId, term_id: termId })
    if (arm) params.set('arm', arm)
    api.get(`/report-cards/scores/grid?${params}`)
      .then(res => {
        const data = res.data?.data || emptyGrid
        setGrid(data)
        const initial = {}
        for (const student of data.students || []) {
          for (const component of data.components || []) {
            initial[`${student.student_id}:${component.id}`] = data.scores?.[student.student_id]?.[component.id] ?? ''
          }
        }
        setValues(initial)
        setOriginal(initial)
      })
      .catch(err => setLoadError(err.response?.data?.detail?.message || err.response?.data?.detail || 'Could not load scores.'))
      .finally(() => setLoadingGrid(false))
  }, [ready, termId, classId, subjectId, arm])

  const cellErrors = useMemo(() => {
    const result = {}
    for (const component of grid.components || []) {
      const max = Number(component.max_score)
      for (const student of grid.students || []) {
        const key = `${student.student_id}:${component.id}`
        const value = values[key]
        if (value === '' || value === null || value === undefined) continue
        const number = Number(value)
        if (!Number.isFinite(number) || number < 0 || number > max) {
          result[key] = `Enter a score between 0 and ${max}.`
        }
      }
    }
    return result
  }, [values, grid])

  const dirtyKeys = useMemo(
    () => Object.keys(values).filter(key => String(values[key] ?? '') !== String(original[key] ?? '')),
    [values, original]
  )
  const hasErrors = Object.keys(cellErrors).length > 0

  const setCell = (key, value) => {
    setValues(prev => ({ ...prev, [key]: value }))
  }

  const save = async () => {
    if (!canWrite || hasErrors || !dirtyKeys.length) return
    setSaving(true)
    const rows = dirtyKeys.map(key => {
      const [student_id, component_id] = key.split(':')
      return { student_id, component_id, score: values[key] }
    })
    try {
      const res = await api.put('/report-cards/scores/bulk', {
        class_id: classId, arm: arm || null, subject_id: subjectId, term_id: termId, rows,
      })
      const result = res.data?.data || {}
      if (result.errors?.length) {
        toast.error(result.errors.map(e => e.message).join(' · '))
      } else {
        toast.success(`${result.saved} score${result.saved === 1 ? '' : 's'} saved.`)
        setOriginal({ ...values })
      }
    } catch (err) {
      toast.error(err.response?.data?.detail?.message || err.response?.data?.detail || 'Could not save scores.')
    } finally {
      setSaving(false)
    }
  }

  const onCellKeyDown = (event, rowIndex, columnIndex) => {
    if (event.key !== 'Enter') return
    event.preventDefault()
    cellRefs.current[`${rowIndex + 1}:${columnIndex}`]?.focus()
  }

  return (
    <div style={{ width: '100%', maxWidth: '100%', minWidth: 0, boxSizing: 'border-box' }}>
      <PageHeader
        title="Score Entry"
        subtitle="Pick a term, class/arm and subject, then fill the marking grid."
        action={dirtyKeys.length > 0 ? (
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, color: '#fbbf24', padding: '6px 10px', border: '1px solid rgba(245,158,11,0.25)', borderRadius: 20 }}>
            <AlertCircle size={13} /> {dirtyKeys.length} unsaved change{dirtyKeys.length === 1 ? '' : 's'}
          </span>
        ) : null}
      />

      <ModuleBanner module={module} />
      {loadError && <div className="card" style={{ color: 'var(--danger)', marginBottom: 16, overflowWrap: 'anywhere' }}>{loadError}</div>}

      <div style={{ display: 'grid', gap: 10, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 190px), 1fr))', marginBottom: 18 }}>
        <div>
          <label style={{ fontSize: 11, color: 'var(--text-muted)' }}>Term</label>
          <select style={sel} value={termId} onChange={e => { setTermId(e.target.value); setClassId(''); setSubjectId(''); setArm('') }}>
            <option value="">Select term…</option>
            {terms.map(t => <option key={t.id} value={t.id}>{t.name}{sessions.find(s => s.id === t.session_id) ? ` · ${sessions.find(s => s.id === t.session_id).name}` : ''}</option>)}
          </select>
        </div>
        <div>
          <label style={{ fontSize: 11, color: 'var(--text-muted)' }}>Class</label>
          <select style={sel} value={classId} onChange={e => { setClassId(e.target.value); setArm(''); setSubjectId('') }}>
            <option value="">Select class…</option>
            {classOptions.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </div>
        <div>
          <label style={{ fontSize: 11, color: 'var(--text-muted)' }}>Arm</label>
          <select style={sel} value={arm} onChange={e => { setArm(e.target.value); setSubjectId('') }}>
            <option value="">Whole class</option>
            {armOptions.map(a => <option key={a} value={a}>{a}</option>)}
          </select>
        </div>
        <div>
          <label style={{ fontSize: 11, color: 'var(--text-muted)' }}>Subject</label>
          <Select value={subjectId} onChange={e => setSubjectId(e.target.value)}>
            <option value="">Select subject…</option>
            {subjectOptions.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
          </Select>
        </div>
      </div>

      {!ready && <div className="card" style={{ color: 'var(--text-muted)' }}>Choose a term, class and subject to load the score grid.</div>}
      {loadingGrid && <Skeleton height={140} />}

      {ready && !loadingGrid && (
        <>
          <div className="table-wrap" style={{ maxWidth: '100%', overflowX: 'auto', overscrollBehaviorX: 'contain' }}>
            <table style={{ minWidth: 180 + (grid.components || []).length * 120 }}>
              <thead>
                <tr>
                  <th style={th}>Student</th>
                  {(grid.components || []).map(component => (
                    <th key={component.id} style={{ ...th, textAlign: 'center' }}>
                      <div>{component.name}</div>
                      <div style={{ fontWeight: 400, color: 'var(--gold-400)', fontSize: 10 }}>max {component.max_score}</div>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {(grid.students || []).map((student, rowIndex) => (
                  <tr key={student.student_id}>
                    <td style={{ ...td, minWidth: 180 }}>
                      <div style={{ fontWeight: 500 }}>{student.full_name || 'Student'}</div>
                      <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{student.admission_number}</div>
                    </td>
                    {(grid.components || []).map((component, columnIndex) => {
                      const key = `${student.student_id}:${component.id}`
                      const error = cellErrors[key]
                      return (
                        <td key={component.id} style={{ ...td, textAlign: 'center' }}>
                          <input
                            ref={el => { cellRefs.current[`${rowIndex}:${columnIndex}`] = el }}
                            type="number"
                            min="0"
                            max={Number(component.max_score)}
                            step="any"
                            value={values[key] ?? ''}
                            disabled={!canWrite}
                            aria-invalid={Boolean(error)}
                            aria-label={`${student.full_name || 'Student'} ${component.name}`}
                            onChange={e => setCell(key, e.target.value)}
                            onKeyDown={e => onCellKeyDown(e, rowIndex, columnIndex)}
                            style={{
                              width: 96, textAlign: 'center', background: 'var(--navy-800)',
                              border: `1px solid ${error ? 'var(--danger)' : 'rgba(255,255,255,0.1)'}`,
                              borderRadius: 'var(--radius-sm)', color: 'var(--text-primary)',
                              padding: '7px 6px', fontSize: 13,
                            }}
                          />
                          {error && <div style={{ color: 'var(--danger)', fontSize: 10, marginTop: 3 }}>{error}</div>}
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
            {!grid.students?.length && <div style={{ color: 'var(--text-muted)', fontSize: 13, padding: 12 }}>No students are enrolled in this class/arm for the selected session.</div>}
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 12, marginTop: 16 }}>
            <Button onClick={save} loading={saving} disabled={!canWrite || !dirtyKeys.length || hasErrors}>
              <Save size={14} /> Save scores
            </Button>
            {hasErrors && <span style={{ color: 'var(--danger)', fontSize: 12 }}>Fix the highlighted cells before saving.</span>}
            {!canWrite && <span style={{ color: 'var(--text-muted)', fontSize: 12 }}>This module is read-only for your school.</span>}
            {!hasErrors && canWrite && !dirtyKeys.length && <span style={{ color: 'var(--text-muted)', fontSize: 12 }}>No unsaved changes.</span>}
            <span style={{ color: 'var(--text-muted)', fontSize: 11, marginLeft: 'auto' }}>Press Enter to move down a column.</span>
          </div>
        </>
      )}
    </div>
  )
}
