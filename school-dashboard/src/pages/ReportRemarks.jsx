import { useEffect, useState } from 'react'
import toast from 'react-hot-toast'
import api from '../lib/api'
import friendlyError from '../lib/friendlyError'
import { useAuth } from '../lib/auth'
import { PageHeader, Button, Select, Spinner } from '../components/ui'

export default function ReportRemarks() {
  const { user } = useAuth()
  const isAdmin = user?.role === 'school_admin'
  const [terms, setTerms] = useState([])
  const [arms, setArms] = useState([])
  const [students, setStudents] = useState([])
  const [termId, setTermId] = useState('')
  const [classId, setClassId] = useState('')
  const [arm, setArm] = useState('')
  const [remarks, setRemarks] = useState({})
  const [original, setOriginal] = useState({})
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState('')

  useEffect(() => {
    api.get('/academic/terms')
      .then(r => setTerms(r.data?.data || []))
      .catch(() => toast.error('Could not load terms.'))
  }, [])

  // Only class-teacher arms are offered to teachers; admins see every arm.
  useEffect(() => {
    if (!termId) { setArms([]); setClassId(''); setArm(''); return }
    api.get(`/report-cards/my-arms?term_id=${encodeURIComponent(termId)}`)
      .then(r => {
        const all = r.data?.data || []
        setArms(isAdmin ? all : all.filter(a => a.scope === 'class_teacher'))
        setClassId(''); setArm('')
      })
      .catch(e => toast.error(friendlyError(e)))
  }, [termId, isAdmin])

  const classes = [...new Map(arms.map(a => [a.class_id, { id: a.class_id, name: a.class_name || a.class_id }])).values()]
  const armOptions = [...new Set(arms.filter(a => a.class_id === classId).map(a => a.arm).filter(Boolean))]

  const load = async () => {
    if (!termId || !classId) return
    setLoading(true)
    try {
      const res = await api.get(`/report-cards/results?term_id=${termId}&class_id=${classId}${arm ? `&arm=${encodeURIComponent(arm)}` : ''}`)
      const data = res.data?.data || {}
      setStudents(data.students || [])
      const next = {}
      for (const s of data.students || []) {
        next[s.student_id] = {
          class_teacher_remark: data.remarks?.[s.student_id]?.class_teacher_remark || '',
          principal_remark: data.remarks?.[s.student_id]?.principal_remark || '',
        }
      }
      setRemarks(next)
      setOriginal(JSON.parse(JSON.stringify(next)))
    } catch (e) {
      toast.error(friendlyError(e))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [termId, classId, arm])

  const dirty = id => JSON.stringify(remarks[id]) !== JSON.stringify(original[id])
  const save = async id => {
    setSaving(id)
    try {
      const payload = isAdmin ? remarks[id] : { class_teacher_remark: remarks[id]?.class_teacher_remark || '' }
      await api.put(`/report-cards/remarks?term_id=${termId}&student_id=${id}`, payload)
      setOriginal(o => ({ ...o, [id]: { ...remarks[id] } }))
      toast.success('Remark saved.')
    } catch (e) {
      toast.error(friendlyError(e))
    } finally {
      setSaving('')
    }
  }

  return (
    <div style={{ minWidth: 0 }}>
      <PageHeader title="Report Remarks" subtitle="Enter class-teacher and principal remarks per student." />
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(min(100%,180px),1fr))', gap: 12, marginBottom: 18 }}>
        <Select label="Term" value={termId} onChange={e => setTermId(e.target.value)}>
          <option value="">Select term…</option>
          {terms.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
        </Select>
        <Select label="Class" value={classId} onChange={e => { setClassId(e.target.value); setArm('') }}>
          <option value="">Select class…</option>
          {classes.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
        </Select>
        <Select label="Arm" value={arm} onChange={e => setArm(e.target.value)}>
          <option value="">Whole class</option>
          {armOptions.map(a => <option key={a} value={a}>{a}</option>)}
        </Select>
      </div>
      {loading ? <Spinner /> : (
        <div className="card" style={{ minWidth: 0 }}>
          <div className="table-wrap"><table className="report-card-table report-card-table-wide" style={{ minWidth: 520 }}>
            <thead><tr>
              <th style={{ minWidth: 150 }}>Student</th>
              <th style={{ minWidth: 200 }}>Class teacher remark</th>
              <th style={{ minWidth: 200 }}>Principal remark</th>
              <th style={{ minWidth: 90 }}>Save</th>
            </tr></thead>
            <tbody>
              {students.map(s => (
                <tr key={s.student_id}>
                  <td style={{ whiteSpace: 'nowrap' }}>{s.full_name}</td>
                  <td>
                    <textarea
                      value={remarks[s.student_id]?.class_teacher_remark || ''}
                      onChange={e => setRemarks(r => ({ ...r, [s.student_id]: { ...r[s.student_id], class_teacher_remark: e.target.value } }))}
                      rows="2" style={{ width: '100%', minWidth: 220 }}
                    />
                  </td>
                  <td>
                    <textarea
                      disabled={!isAdmin}
                      value={remarks[s.student_id]?.principal_remark || ''}
                      onChange={e => setRemarks(r => ({ ...r, [s.student_id]: { ...r[s.student_id], principal_remark: e.target.value } }))}
                      rows="2" style={{ width: '100%', minWidth: 220 }}
                    />
                  </td>
                  <td className="actions-cell"><div className="row-actions"><Button size="sm" disabled={!dirty(s.student_id)} loading={saving === s.student_id} onClick={() => save(s.student_id)}>Save</Button></div></td>
                </tr>
              ))}
            </tbody>
          </table></div>
          {!students.length && <p style={{ color: 'var(--text-muted)' }}>Choose a term and class to load students.</p>}
        </div>
      )}
    </div>
  )
}
