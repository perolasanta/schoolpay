// src/pages/ReportCardsSetup.jsx
// Admin-only setup for report-card academics. No calculations or PDFs.

import { useCallback, useEffect, useState } from 'react'
import toast from 'react-hot-toast'
import api from '../lib/api'
import friendlyError from '../lib/friendlyError'
import { PageHeader, Button, Input, Select, Spinner } from '../components/ui'

const PATHS = {
  subject: '/report-cards/subjects',
  classSubject: '/report-cards/class-subjects',
  component: '/report-cards/components',
  subjectTeacher: '/report-cards/assignments/subject-teacher',
  classTeacher: '/report-cards/assignments/class-teacher',
}

const EMPTY = {
  subject: { name: '', code: '' },
  classSubject: { class_id: '', arm: '', subject_id: '' },
  component: { name: '', max_score: '', sort_order: '0' },
  subjectTeacher: { user_id: '', subject_id: '', class_id: '', arm: '', session_id: '' },
  classTeacher: { user_id: '', class_id: '', arm: '', session_id: '' },
}

const selectStyle = {
  background: 'var(--navy-800)', border: '1px solid rgba(255,255,255,0.1)',
  borderRadius: 'var(--radius-sm)', padding: '9px 12px',
  color: 'var(--text-primary)', width: '100%', fontSize: 13,
}
const thStyle = { textAlign: 'left', fontSize: 11, textTransform: 'uppercase', color: 'var(--text-muted)', padding: '8px 10px', overflowWrap: 'normal', wordBreak: 'normal' }
const head = (minWidth) => ({ ...thStyle, minWidth })
const tdStyle = {
  padding: '8px 10px', fontSize: 13, borderTop: '1px solid var(--border)',
  whiteSpace: 'normal', overflowWrap: 'normal', wordBreak: 'normal', minWidth: 0,
}
const short = { whiteSpace: 'nowrap' }
const actionsCell = { ...tdStyle, width: 130, minWidth: 130, maxWidth: 130, whiteSpace: 'nowrap' }

function SectionCard({ title, hint, children, wide = false }) {
  return (
    <section className="card" style={{ minWidth: 0, gridColumn: wide ? '1 / -1' : undefined }}>
      <h2 style={{ fontSize: 17, fontFamily: 'var(--font-display)', margin: '0 0 4px' }}>{title}</h2>
      <p style={{ fontSize: 12.5, color: 'var(--text-muted)', margin: '0 0 14px' }}>{hint}</p>
      {children}
    </section>
  )
}

function Empty({ text }) {
  return <p style={{ fontSize: 13, color: 'var(--text-muted)', margin: 0 }}>{text}</p>
}

export default function ReportCardsSetup() {
  const [data, setData] = useState({
    subjects: [], classSubjects: [], components: [],
    subjectTeachers: [], classTeachers: [], sessions: [], classes: [], teachers: [],
  })
  const [forms, setForms] = useState(EMPTY)
  const [editing, setEditing] = useState({})
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const [subjects, classSubjects, components, subjectTeachers, classTeachers, sessions, classes, users] = await Promise.all([
        api.get('/report-cards/subjects?active_only=false'),
        api.get('/report-cards/class-subjects'),
        api.get('/report-cards/components?active_only=false'),
        api.get('/report-cards/assignments/subject-teacher'),
        api.get('/report-cards/assignments/class-teacher'),
        api.get('/academic/sessions'),
        api.get('/academic/classes'),
        api.get('/users'),
      ])
      setData({
        subjects: subjects.data?.data || [],
        classSubjects: classSubjects.data?.data || [],
        components: components.data?.data || [],
        subjectTeachers: subjectTeachers.data?.data || [],
        classTeachers: classTeachers.data?.data || [],
        sessions: sessions.data?.data || [],
        classes: classes.data?.data || [],
        teachers: (users.data?.data || []).filter(u => u.role === 'teacher'),
      })
    } catch (err) {
      toast.error(friendlyError(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { load() }, [load])

  const change = (kind, field, value) => {
    setForms(prev => ({ ...prev, [kind]: { ...prev[kind], [field]: value } }))
  }

  const payloadFor = (kind) => {
    const form = forms[kind]
    const active = { is_active: true }
    if (kind === 'subject') return { name: form.name.trim(), code: form.code?.trim() || null, ...active }
    if (kind === 'classSubject') {
      return { class_id: form.class_id, subject_id: form.subject_id, arm: form.arm?.trim().toUpperCase() || null, ...active }
    }
    if (kind === 'component') {
      return {
        name: form.name.trim(), max_score: Number(form.max_score),
        sort_order: Number(form.sort_order || 0), ...active,
      }
    }
    const base = { user_id: form.user_id, class_id: form.class_id, arm: form.arm?.trim().toUpperCase() || null, session_id: form.session_id, ...active }
    return kind === 'subjectTeacher' ? { ...base, subject_id: form.subject_id } : base
  }

  const submit = async (kind) => {
    setSaving(kind)
    const body = payloadFor(kind)
    if (kind === 'component' && (!body.name || !(body.max_score > 0))) {
      toast.error('Enter a component name and a max score above zero.')
      setSaving('')
      return
    }
    try {
      const id = editing[kind]
      if (id) await api.patch(`${PATHS[kind]}/${id}`, body)
      else await api.post(PATHS[kind], body)
      toast.success(id ? 'Updated' : 'Added')
      setForms(prev => ({ ...prev, [kind]: { ...EMPTY[kind] } }))
      setEditing(prev => ({ ...prev, [kind]: null }))
      await load()
    } catch (err) {
      toast.error(friendlyError(err))
    } finally {
      setSaving('')
    }
  }

  const edit = (kind, row) => {
    setEditing(prev => ({ ...prev, [kind]: row.id }))
    const pick = {
      subject: { name: row.name, code: row.code || '' },
      classSubject: { class_id: row.class_id, subject_id: row.subject_id, arm: row.arm || '' },
      component: { name: row.name, max_score: String(row.max_score ?? ''), sort_order: String(row.sort_order ?? 0) },
      subjectTeacher: { user_id: row.user_id, subject_id: row.subject_id, class_id: row.class_id, arm: row.arm || '', session_id: row.session_id },
      classTeacher: { user_id: row.user_id, class_id: row.class_id, arm: row.arm || '', session_id: row.session_id },
    }
    setForms(prev => ({ ...prev, [kind]: pick[kind] }))
  }

  const deactivate = async (kind, id) => {
    if (!window.confirm('Deactivate this record?')) return
    try {
      await api.post(`${PATHS[kind]}/${id}/deactivate`)
      toast.success('Deactivated')
      await load()
    } catch (err) {
      toast.error(friendlyError(err))
    }
  }

  const actions = (kind, row) => (
    <div className="row-actions">
      <Button size="sm" variant="ghost" onClick={() => edit(kind, row)}>Edit</Button>
      <Button size="sm" variant="danger" onClick={() => deactivate(kind, row.id)}>Deactivate</Button>
    </div>
  )

  const classLabel = (id) => data.classes.find(c => c.id === id)?.name || id?.slice(0, 8)
  const subjectLabel = (id) => data.subjects.find(s => s.id === id)?.name || id?.slice(0, 8)
  const sessionLabel = (id) => data.sessions.find(s => s.id === id)?.name || id?.slice(0, 8)
  const teacherLabel = (id) => data.teachers.find(t => t.id === id)?.full_name || id?.slice(0, 8)

  // Who scores this subject for the class/arm: the assigned subject teacher,
  // otherwise the class teacher is the default scorer.
  const scorerLabel = (row) => {
    const assigned = data.subjectTeachers.find(a =>
      a.subject_id === row.subject_id && a.class_id === row.class_id &&
      (a.arm === row.arm || !a.arm || !row.arm)
    )
    if (assigned) return teacherLabel(assigned.user_id)
    const classTeacher = data.classTeachers.find(c =>
      c.class_id === row.class_id &&
      (c.arm === row.arm || !c.arm || !row.arm)
    )
    return classTeacher
      ? `Class teacher (default) — ${teacherLabel(classTeacher.user_id)}`
      : 'Class teacher (default)'
  }

  const sessionOptions = <><option value="">Select session…</option>{data.sessions.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</>
  const classOptions = <><option value="">Select class…</option>{data.classes.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</>
  const subjectOptions = <><option value="">Select subject…</option>{data.subjects.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</>
  const teacherOptions = <><option value="">Select teacher…</option>{data.teachers.map(t => <option key={t.id} value={t.id}>{t.full_name}</option>)}</>

  return (
    <div style={{ width: '100%', maxWidth: '100%', minWidth: 0, boxSizing: 'border-box' }}>
      <PageHeader title="Report Cards Setup" subtitle="Subjects, class mapping, marking components and teacher assignments." />
      {loading && <Spinner />}

      {!loading && (
        <div style={{ display: 'grid', gap: 16, width: '100%', minWidth: 0, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 480px), 1fr))' }}>
          <SectionCard title="Subjects" hint="Add a subject once; then map it to classes.">
            <div className="table-wrap"><table className="report-card-table" style={{ minWidth: 420 }}>
              <thead><tr><th style={head(150)}>Name</th><th style={head(80)}>Code</th><th style={head(80)}>Status</th><th style={head(130)}>Actions</th></tr></thead>
              <tbody>{data.subjects.map(row => (
                <tr key={row.id}>
                  <td style={tdStyle}>{row.name}</td><td style={{ ...tdStyle, ...short }}>{row.code || '—'}</td>
                  <td style={{ ...tdStyle, ...short }}>{row.is_active ? 'Active' : 'Inactive'}</td>
                  <td style={actionsCell}>{actions('subject', row)}</td>
                </tr>
              ))}</tbody>
            </table></div>
            {!data.subjects.length && <Empty text="No subjects yet." />}
            <div style={{ display: 'grid', gap: 8, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 140px), 1fr))', marginTop: 12 }}>
              <Input label="Name" value={forms.subject.name} onChange={e => change('subject', 'name', e.target.value)} />
              <Input label="Code" value={forms.subject.code} onChange={e => change('subject', 'code', e.target.value)} />
              <div style={{ display: 'flex', alignItems: 'flex-end', gap: 8 }}>
                <Button size="sm" loading={saving === 'subject'} onClick={() => submit('subject')}>{editing.subject ? 'Save' : 'Add subject'}</Button>
              </div>
            </div>
          </SectionCard>

          <SectionCard title="Assessment components" hint="Marking columns, e.g. CA1, CA2, Exam. Max scores need not total 100.">
            <div className="table-wrap"><table className="report-card-table" style={{ minWidth: 420 }}>
              <thead><tr><th style={head(160)}>Name</th><th style={head(70)}>Max</th><th style={head(70)}>Order</th><th style={head(130)}>Actions</th></tr></thead>
              <tbody>{data.components.map(row => (
                <tr key={row.id}>
                  <td style={tdStyle}>{row.name}</td><td style={{ ...tdStyle, ...short }}>{row.max_score}</td><td style={{ ...tdStyle, ...short }}>{row.sort_order}</td>
                  <td style={actionsCell}>{actions('component', row)}</td>
                </tr>
              ))}</tbody>
            </table></div>
            {!data.components.length && <Empty text="No components yet." />}
            <div style={{ display: 'grid', gap: 8, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 110px), 1fr))', marginTop: 12 }}>
              <Input label="Name" value={forms.component.name} onChange={e => change('component', 'name', e.target.value)} />
              <Input label="Max score" type="number" min="0.01" step="0.01" value={forms.component.max_score} onChange={e => change('component', 'max_score', e.target.value)} />
              <Input label="Order" type="number" value={forms.component.sort_order} onChange={e => change('component', 'sort_order', e.target.value)} />
              <div style={{ display: 'flex', alignItems: 'flex-end' }}>
                <Button size="sm" loading={saving === 'component'} onClick={() => submit('component')}>{editing.component ? 'Save' : 'Add'}</Button>
              </div>
            </div>
          </SectionCard>

          <SectionCard wide title="Class ⇄ subjects" hint="Map subjects to a class or a specific arm (blank arm = whole class).">
            <div className="table-wrap"><table className="report-card-table report-card-table-wide" style={{ minWidth: 560 }}>
              <thead><tr><th style={head(120)}>Class</th><th style={head(60)}>Arm</th><th style={head(150)}>Subject</th><th style={head(180)}>Scorer</th><th style={head(130)}>Actions</th></tr></thead>
              <tbody>{data.classSubjects.map(row => (
                <tr key={row.id}>
                  <td style={tdStyle}>{classLabel(row.class_id)}</td><td style={{ ...tdStyle, ...short }}>{row.arm || '—'}</td><td style={tdStyle}>{subjectLabel(row.subject_id)}</td>
                  <td style={tdStyle}>{scorerLabel(row)}</td>
                  <td style={actionsCell}>{actions('classSubject', row)}</td>
                </tr>
              ))}</tbody>
            </table></div>
            {!data.classSubjects.length && <Empty text="No class/subject mappings yet." />}
            <div style={{ display: 'grid', gap: 8, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 130px), 1fr))', marginTop: 12 }}>
              <div><label style={{ fontSize: 11, color: 'var(--text-muted)' }}>Class</label><select style={selectStyle} value={forms.classSubject.class_id} onChange={e => change('classSubject', 'class_id', e.target.value)}>{classOptions}</select></div>
              <div><label style={{ fontSize: 11, color: 'var(--text-muted)' }}>Subject</label><select style={selectStyle} value={forms.classSubject.subject_id} onChange={e => change('classSubject', 'subject_id', e.target.value)}>{subjectOptions}</select></div>
              <Input label="Arm (optional)" value={forms.classSubject.arm} onChange={e => change('classSubject', 'arm', e.target.value)} />
              <div style={{ display: 'flex', alignItems: 'flex-end' }}><Button size="sm" loading={saving === 'classSubject'} onClick={() => submit('classSubject')}>{editing.classSubject ? 'Save' : 'Add'}</Button></div>
            </div>
          </SectionCard>

          <SectionCard wide title="Subject teachers" hint="Teachers may enter scores only for their assigned subject/class/arm/session.">
            <div className="table-wrap"><table className="report-card-table report-card-table-wide" style={{ minWidth: 560 }}>
              <thead><tr><th style={head(150)}>Teacher</th><th style={head(150)}>Subject</th><th style={head(120)}>Class / Arm</th><th style={head(110)}>Session</th><th style={head(130)}>Actions</th></tr></thead>
              <tbody>{data.subjectTeachers.map(row => (
                <tr key={row.id}>
                  <td style={tdStyle}>{teacherLabel(row.user_id)}</td><td style={tdStyle}>{subjectLabel(row.subject_id)}</td>
                  <td style={tdStyle}>{classLabel(row.class_id)}{row.arm ? ` / ${row.arm}` : ''}</td><td style={{ ...tdStyle, ...short }}>{sessionLabel(row.session_id)}</td>
                  <td style={actionsCell}>{actions('subjectTeacher', row)}</td>
                </tr>
              ))}</tbody>
            </table></div>
            {!data.subjectTeachers.length && <Empty text="No subject teachers assigned yet." />}
            <div style={{ display: 'grid', gap: 8, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 130px), 1fr))', marginTop: 12 }}>
              <div><label style={{ fontSize: 11, color: 'var(--text-muted)' }}>Teacher</label><select style={selectStyle} value={forms.subjectTeacher.user_id} onChange={e => change('subjectTeacher', 'user_id', e.target.value)}>{teacherOptions}</select></div>
              <div><label style={{ fontSize: 11, color: 'var(--text-muted)' }}>Subject</label><select style={selectStyle} value={forms.subjectTeacher.subject_id} onChange={e => change('subjectTeacher', 'subject_id', e.target.value)}>{subjectOptions}</select></div>
              <div><label style={{ fontSize: 11, color: 'var(--text-muted)' }}>Class</label><select style={selectStyle} value={forms.subjectTeacher.class_id} onChange={e => change('subjectTeacher', 'class_id', e.target.value)}>{classOptions}</select></div>
              <div><label style={{ fontSize: 11, color: 'var(--text-muted)' }}>Session</label><select style={selectStyle} value={forms.subjectTeacher.session_id} onChange={e => change('subjectTeacher', 'session_id', e.target.value)}>{sessionOptions}</select></div>
              <Input label="Arm (optional)" value={forms.subjectTeacher.arm} onChange={e => change('subjectTeacher', 'arm', e.target.value)} />
              <div style={{ display: 'flex', alignItems: 'flex-end' }}><Button size="sm" loading={saving === 'subjectTeacher'} onClick={() => submit('subjectTeacher')}>{editing.subjectTeacher ? 'Save' : 'Assign'}</Button></div>
            </div>
          </SectionCard>

          <SectionCard wide title="Class teachers" hint="One class teacher per class/arm/session.">
            <div className="table-wrap"><table className="report-card-table report-card-table-wide" style={{ minWidth: 480 }}>
              <thead><tr><th style={head(150)}>Teacher</th><th style={head(130)}>Class / Arm</th><th style={head(110)}>Session</th><th style={head(130)}>Actions</th></tr></thead>
              <tbody>{data.classTeachers.map(row => (
                <tr key={row.id}>
                  <td style={tdStyle}>{teacherLabel(row.user_id)}</td>
                  <td style={tdStyle}>{classLabel(row.class_id)}{row.arm ? ` / ${row.arm}` : ''}</td><td style={{ ...tdStyle, ...short }}>{sessionLabel(row.session_id)}</td>
                  <td style={actionsCell}>{actions('classTeacher', row)}</td>
                </tr>
              ))}</tbody>
            </table></div>
            {!data.classTeachers.length && <Empty text="No class teachers assigned yet." />}
            <div style={{ display: 'grid', gap: 8, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 130px), 1fr))', marginTop: 12 }}>
              <div><label style={{ fontSize: 11, color: 'var(--text-muted)' }}>Teacher</label><select style={selectStyle} value={forms.classTeacher.user_id} onChange={e => change('classTeacher', 'user_id', e.target.value)}>{teacherOptions}</select></div>
              <div><label style={{ fontSize: 11, color: 'var(--text-muted)' }}>Class</label><select style={selectStyle} value={forms.classTeacher.class_id} onChange={e => change('classTeacher', 'class_id', e.target.value)}>{classOptions}</select></div>
              <div><label style={{ fontSize: 11, color: 'var(--text-muted)' }}>Session</label><select style={selectStyle} value={forms.classTeacher.session_id} onChange={e => change('classTeacher', 'session_id', e.target.value)}>{sessionOptions}</select></div>
              <Input label="Arm (optional)" value={forms.classTeacher.arm} onChange={e => change('classTeacher', 'arm', e.target.value)} />
              <div style={{ display: 'flex', alignItems: 'flex-end' }}><Button size="sm" loading={saving === 'classTeacher'} onClick={() => submit('classTeacher')}>{editing.classTeacher ? 'Save' : 'Assign'}</Button></div>
            </div>
          </SectionCard>
        </div>
      )}
    </div>
  )
}
