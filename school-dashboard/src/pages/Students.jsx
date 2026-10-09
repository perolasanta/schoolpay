// src/pages/Students.jsx
import { useState, useEffect, useCallback } from 'react'
import {
  Search, Phone, ChevronRight, Users, ArrowLeft, UserPlus, Upload, Download,
} from 'lucide-react'
import { PageHeader, Button, Select, EmptyState, Spinner, Modal, CardGridSkeleton, TableSkeleton } from '../components/ui'
import api, { formatNaira } from '../lib/api'
import toast from 'react-hot-toast'
import { can } from '../lib/permissions'
import { useAuth } from '../lib/auth'


const fmt = (n) => formatNaira(n ?? 0)

const iStyle = {
  width: '100%', background: 'var(--navy-800)', border: '1px solid var(--border)',
  borderRadius: 'var(--radius-sm)', padding: '9px 12px', color: 'var(--text-primary)',
  outline: 'none', fontSize: 14, boxSizing: 'border-box',
}
const lStyle = { fontSize: 12, color: 'var(--text-muted)', marginBottom: 5, display: 'block', fontWeight: 500 }
const row2 = { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }

const EMPTY_FORM = {
  first_name: '', last_name: '', middle_name: '',
  admission_number: '', guardian_phone: '', guardian_name: '',
  guardian_relationship: 'Mother', gender: '', date_of_birth: '',
  scholarship_percent: 0, state_of_origin: '',
  class_id: '', session_id: '',
}

const NIGERIAN_STATES = [
  'Abia','Adamawa','Akwa Ibom','Anambra','Bauchi','Bayelsa','Benue','Borno',
  'Cross River','Delta','Ebonyi','Edo','Ekiti','Enugu','FCT - Abuja','Gombe',
  'Imo','Jigawa','Kaduna','Kano','Katsina','Kebbi','Kogi','Kwara',
  'Lagos','Nasarawa','Niger','Ogun','Ondo','Osun','Oyo','Plateau',
  'Rivers','Sokoto','Taraba','Yobe','Zamfara',
]

function CollectionBar({ rate, height = 6 }) {
  const pct = Math.min(Math.max(rate || 0, 0), 100)
  const color = pct >= 80 ? 'var(--success)' : pct >= 50 ? 'var(--warning)' : 'var(--danger)'
  return (
    <div style={{ background: 'var(--navy-700)', borderRadius: 4, height, overflow: 'hidden', marginTop: 8 }}>
      <div style={{ width: `${pct}%`, height: '100%', background: color, borderRadius: 4, transition: 'width 0.6s ease' }} />
    </div>
  )
}

function StatusDots({ paid, partial, unpaid }) {
  return (
    <div style={{ display: 'flex', gap: 12, marginTop: 10 }}>
      {[
        { label: 'Paid',    count: paid,    color: 'var(--success)' },
        { label: 'Partial', count: partial, color: 'var(--warning)' },
        { label: 'Unpaid',  count: unpaid,  color: 'var(--danger)'  },
      ].map(({ label, count, color }) => (
        <div key={label} style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
          <div style={{ width: 7, height: 7, borderRadius: '50%', background: color }} />
          <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{label}: </span>
          <span style={{ fontSize: 11, fontWeight: 600, color }}>{count ?? 0}</span>
        </div>
      ))}
    </div>
  )
}

export default function Students() {
  const [view, setView]                   = useState('classes')
  const { user }                          = useAuth()
  const [selectedClass, setSelectedClass] = useState(null)
  const [selectedArm, setSelectedArm]     = useState(null)

  const [classSummary, setClassSummary]   = useState([])
  const [students, setStudents]           = useState([])
  const [total, setTotal]                 = useState(0)
  const [sessions, setSessions]           = useState([])
  const [allClasses, setAllClasses]       = useState([])
  const [sessionId, setSessionId]         = useState('')
  const [terms, setTerms]                 = useState([])
  const [loading, setLoading]             = useState(true)

  const [search, setSearch]               = useState('')
  const [searchInput, setSearchInput]     = useState('')
  const [paymentFilter, setPaymentFilter] = useState('')
  const [page, setPage]                   = useState(1)
  const PAGE_SIZE = 50

  // Modal state — kept at top level so modals never remount on re-render
  const [showAdd, setShowAdd]           = useState(false)
  const [addForm, setAddForm]           = useState(EMPTY_FORM)
  const [addSaving, setAddSaving]       = useState(false)
  const [showImport, setShowImport]     = useState(false)
  const [importFile, setImportFile]     = useState(null)
  const [importing, setImporting]       = useState(false)
  const [importResult, setImportResult] = useState(null)

  useEffect(() => {
    Promise.all([
      api.get('/academic/sessions'),
      api.get('/academic/classes'),
    ]).then(([sRes, cRes]) => {
      const list = sRes.data.data || []
      const cls  = cRes.data.data || []
      setSessions(list)
      setAllClasses(cls)
      const active = list.find(s => s.is_active) || list[0]
      if (active) {
        setSessionId(active.id)
        setAddForm(f => ({ ...f, session_id: active.id }))
      } else {
        setLoading(false)
      }
    }).catch(() => { setSessions([]); setLoading(false) })
  }, [])

  useEffect(() => {
    if (!sessionId) { setTerms([]); return }
    api.get(`/academic/terms?session_id=${sessionId}`)
      .then(res => setTerms(res.data.data || []))
      .catch(() => setTerms([]))
  }, [sessionId])

  useEffect(() => {
    if (!sessionId) return
    setLoading(true)
    api.get(`/students/class-summary?session_id=${sessionId}`)
      .then(res => setClassSummary(res.data.data || []))
      .catch(() => setClassSummary([]))
      .finally(() => setLoading(false))
  }, [sessionId])

  const loadStudents = useCallback(async () => {
    if (view !== 'students') return
    setLoading(true)
    try {
      const trimmedSearch = (search || '').trim()
      const looksLikeAdmissionNumber = trimmedSearch.length >= 3 && !/\s/.test(trimmedSearch) && /\d/.test(trimmedSearch)
      const admissionNumber = looksLikeAdmissionNumber ? trimmedSearch : ''
      const params = new URLSearchParams({
        page, page_size: PAGE_SIZE,
        ...(sessionId     && { session_id:     sessionId }),
        ...(selectedClass && { class_id:       selectedClass.class_id }),
        ...(selectedArm   && { arm:            selectedArm }),
        ...(trimmedSearch && { search: trimmedSearch }),
        ...(admissionNumber && { admission_number: admissionNumber }),
        ...(paymentFilter && { payment_status: paymentFilter }),
      })
      const res = await api.get(`/students?${params}`)
      setStudents(res.data.data?.items || [])
      setTotal(res.data.data?.total || 0)
    } catch {
      setStudents([])
    } finally {
      setLoading(false)
    }
  }, [view, page, sessionId, selectedClass, selectedArm, search, paymentFilter])

  useEffect(() => { loadStudents() }, [loadStudents])

  useEffect(() => {
    const t = setTimeout(() => { setSearch(searchInput); setPage(1) }, 400)
    return () => clearTimeout(t)
  }, [searchInput])

  const refreshSummary = () => {
    api.get(`/students/class-summary?session_id=${sessionId}`)
      .then(res => setClassSummary(res.data.data || []))
  }

  const openClass = (cls) => {
    setSelectedClass(cls); setSelectedArm(null); setPage(1)
    setSearchInput(''); setSearch(''); setPaymentFilter('')
    setView(cls.arms?.length > 0 ? 'arms' : 'students')
  }
  const openArm = (arm) => { setSelectedArm(arm); setPage(1); setView('students') }
  const goBack  = () => {
    if (view === 'students' && selectedArm) { setSelectedArm(null); setView('arms') }
    else { setSelectedClass(null); setSelectedArm(null); setView('classes') }
  }

  const handleAddStudent = async () => {
    if (!addForm.first_name.trim())       return toast.error('First name is required')
    if (!addForm.last_name.trim())        return toast.error('Last name is required')
    if (!addForm.admission_number.trim()) return toast.error('Admission number is required')
    if (!addForm.guardian_phone.trim())   return toast.error('Guardian phone is required')
    if (!addForm.guardian_name.trim())    return toast.error('Guardian name is required')
    setAddSaving(true)
    try {
      const payload = { ...addForm }
      if (!payload.class_id)        delete payload.class_id
      if (!payload.session_id)      delete payload.session_id
      if (!payload.gender)          delete payload.gender
      if (!payload.date_of_birth)   delete payload.date_of_birth
      if (!payload.middle_name)     delete payload.middle_name
      if (!payload.state_of_origin) delete payload.state_of_origin
      await api.post('/students', payload)
      toast.success(`${addForm.first_name} ${addForm.last_name} added`)
      setShowAdd(false)
      setAddForm({ ...EMPTY_FORM, session_id: sessionId })
      if (view === 'classes') refreshSummary()
      else loadStudents()
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to add student')
    } finally { setAddSaving(false) }
  }

  const handleImport = async () => {
    if (!importFile) return toast.error('Please select a file')
    setImporting(true); setImportResult(null)
    try {
      const formData = new FormData()
      formData.append('file', importFile)
      const active = sessions.find(s => s.is_active)
      if (active) formData.append('session_id', active.id)
      const res = await api.post('/students/bulk-import', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      setImportResult(res.data.data)
      toast.success(res.data.message)
      refreshSummary()
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Import failed. Check your file and try again.')
    } finally { setImporting(false) }
  }

  const totalPages      = Math.ceil(total / PAGE_SIZE)
  const selectedSession = sessions.find(s => s.id === sessionId)
  const termNames       = terms.map(t => t.name).filter(Boolean)
  const scopeSubtitle   = selectedSession?.name
    ? `${selectedSession.name} • ${termNames.length > 0 ? `Terms: ${termNames.join(', ')}` : 'All terms'}`
    : 'All terms'

  const Breadcrumb = () => (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 20, fontSize: 13, color: 'var(--text-muted)' }}>
      <button onClick={() => { setSelectedClass(null); setSelectedArm(null); setView('classes') }}
        style={{ background: 'none', border: 'none', color: view === 'classes' ? 'var(--text-primary)' : 'var(--text-muted)', cursor: 'pointer', padding: 0, fontSize: 13 }}>
        All Classes
      </button>
      {selectedClass && <>
        <ChevronRight size={14} />
        <button onClick={() => selectedClass.arms?.length ? setView('arms') : null}
          style={{ background: 'none', border: 'none', color: view === 'arms' ? 'var(--text-primary)' : 'var(--text-muted)', cursor: selectedClass.arms?.length ? 'pointer' : 'default', padding: 0, fontSize: 13 }}>
          {selectedClass.class_name}
        </button>
      </>}
      {selectedArm && <>
        <ChevronRight size={14} />
        <span style={{ color: 'var(--text-primary)' }}>Arm {selectedArm}</span>
      </>}
    </div>
  )

  return (
    <div className="animate-in">

      {/* ────────────────────────────────────────────────────────
          MODALS — rendered once at root, never remount on re-render.
          This is what fixes the input focus bug.
      ──────────────────────────────────────────────────────── */}

      {showAdd && (
        <Modal title="Add New Student" onClose={() => setShowAdd(false)} width={600}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: 'var(--gold-400)', textTransform: 'uppercase', letterSpacing: '0.08em' }}>Student Details</div>

              <div className="responsive-form-grid" style={row2}>
              <div>
                <label style={lStyle}>First Name *</label>
                <input style={iStyle} value={addForm.first_name} autoComplete="off"
                  onChange={e => setAddForm(f => ({ ...f, first_name: e.target.value }))} placeholder="e.g. Amara" />
              </div>
              <div>
                <label style={lStyle}>Last Name *</label>
                <input style={iStyle} value={addForm.last_name} autoComplete="off"
                  onChange={e => setAddForm(f => ({ ...f, last_name: e.target.value }))} placeholder="e.g. Okafor" />
              </div>
            </div>

              <div className="responsive-form-grid" style={row2}>
              <div>
                <label style={lStyle}>Middle Name</label>
                <input style={iStyle} value={addForm.middle_name} autoComplete="off"
                  onChange={e => setAddForm(f => ({ ...f, middle_name: e.target.value }))} placeholder="e.g. Chisom" />
              </div>
              <div>
                <label style={lStyle}>Admission Number *</label>
                <input style={iStyle} value={addForm.admission_number} autoComplete="off"
                  onChange={e => setAddForm(f => ({ ...f, admission_number: e.target.value }))} placeholder="e.g. ADM/2024/001" />
              </div>
            </div>

              <div className="responsive-form-grid" style={row2}>
              <div>
                <label style={lStyle}>Gender</label>
                <select style={iStyle} value={addForm.gender} onChange={e => setAddForm(f => ({ ...f, gender: e.target.value }))}>
                  <option value="">Select…</option>
                  <option value="male">Male</option>
                  <option value="female">Female</option>
                </select>
              </div>
              <div>
                <label style={lStyle}>Date of Birth</label>
                <input style={iStyle} type="date" value={addForm.date_of_birth}
                  onChange={e => setAddForm(f => ({ ...f, date_of_birth: e.target.value }))} />
              </div>
            </div>

            <div style={{ fontSize: 11, fontWeight: 700, color: 'var(--gold-400)', textTransform: 'uppercase', letterSpacing: '0.08em', marginTop: 4 }}>Guardian Information</div>

              <div className="responsive-form-grid" style={row2}>
              <div>
                <label style={lStyle}>Guardian Phone * <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(for SMS)</span></label>
                <input style={iStyle} value={addForm.guardian_phone} autoComplete="off"
                  onChange={e => setAddForm(f => ({ ...f, guardian_phone: e.target.value }))} placeholder="e.g. 08012345678" />
              </div>
              <div>
                <label style={lStyle}>Guardian Name *</label>
                <input style={iStyle} value={addForm.guardian_name} autoComplete="off"
                  onChange={e => setAddForm(f => ({ ...f, guardian_name: e.target.value }))} placeholder="e.g. Mrs. Ngozi Okafor" />
              </div>
            </div>

              <div className="responsive-form-grid" style={row2}>
              <div>
                <label style={lStyle}>Relationship</label>
                <select style={iStyle} value={addForm.guardian_relationship}
                  onChange={e => setAddForm(f => ({ ...f, guardian_relationship: e.target.value }))}>
                  {['Mother','Father','Guardian','Uncle','Aunt','Grandparent','Other'].map(r => <option key={r} value={r}>{r}</option>)}
                </select>
              </div>
              <div>
                <label style={lStyle}>State of Origin</label>
                <select style={iStyle} value={addForm.state_of_origin}
                  onChange={e => setAddForm(f => ({ ...f, state_of_origin: e.target.value }))}>
                  <option value="">Select state…</option>
                  {NIGERIAN_STATES.map(s => <option key={s} value={s}>{s}</option>)}
                </select>
              </div>
            </div>

            <div style={{ fontSize: 11, fontWeight: 700, color: 'var(--gold-400)', textTransform: 'uppercase', letterSpacing: '0.08em', marginTop: 4 }}>Enrollment</div>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: -8 }}>Enroll in a class now, or do it later from the Promote page.</div>

            <div style={row2}>
              <div>
                <label style={lStyle}>Session</label>
                <select style={iStyle} value={addForm.session_id} onChange={e => setAddForm(f => ({ ...f, session_id: e.target.value }))}>
                  <option value="">Select session…</option>
                  {sessions.map(s => <option key={s.id} value={s.id}>{s.name}{s.is_active ? ' (active)' : ''}</option>)}
                </select>
              </div>
              <div>
                <label style={lStyle}>Class</label>
                <select style={iStyle} value={addForm.class_id} onChange={e => setAddForm(f => ({ ...f, class_id: e.target.value }))}>
                  <option value="">Select class…</option>
                  {allClasses.map(c => <option key={c.id} value={c.id}>{c.name}{c.arm ? ` (${c.arm})` : ''}</option>)}
                </select>
              </div>
            </div>

            <div style={{ maxWidth: 180 }}>
              <label style={lStyle}>Scholarship %</label>
              <input style={iStyle} type="number" min="0" max="100" value={addForm.scholarship_percent}
                onChange={e => setAddForm(f => ({ ...f, scholarship_percent: parseInt(e.target.value) || 0 }))} />
            </div>

            <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', paddingTop: 4 }}>
              <Button variant="ghost" onClick={() => setShowAdd(false)}>Cancel</Button>
              {can(user, 'add_student') && (
                <Button variant="primary" loading={addSaving} onClick={handleAddStudent}>
                  <UserPlus size={14} /> Add Student
                </Button>
              )}
            </div>
          </div>
        </Modal>
      )}

      {showImport && (
        <Modal title="Bulk Import Students"
          onClose={() => { setShowImport(false); setImportFile(null); setImportResult(null) }} width={520}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div style={{ background: 'rgba(212,168,67,0.06)', border: '1px solid rgba(212,168,67,0.15)', borderRadius: 'var(--radius-sm)', padding: '14px 16px' }}>
              <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6 }}>Step 1 — Download the template</div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 10 }}>
                Fill in student details. Class names must exactly match what you created in Academic Setup.
              </div>
              <a href="/api/v1/students/bulk-import/template"
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6, background: 'rgba(212,168,67,0.1)', color: 'var(--gold-400)', border: '1px solid rgba(212,168,67,0.2)', borderRadius: 8, padding: '8px 14px', fontSize: 13, fontWeight: 600, textDecoration: 'none' }}>
                <Download size={13} /> Download Template (.xlsx)
              </a>
            </div>

            <div>
              <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}>Step 2 — Upload filled template</div>
              <div onClick={() => document.getElementById('import-file-input').click()}
                style={{ border: '2px dashed var(--border)', borderRadius: 'var(--radius-sm)', padding: '24px', textAlign: 'center', cursor: 'pointer', background: importFile ? 'rgba(74,222,128,0.04)' : 'var(--navy-800)', borderColor: importFile ? 'rgba(74,222,128,0.3)' : 'var(--border)' }}>
                <Upload size={24} style={{ color: importFile ? '#4ade80' : 'var(--text-muted)', marginBottom: 8 }} />
                <div style={{ fontSize: 13, color: importFile ? '#4ade80' : 'var(--text-muted)' }}>
                  {importFile ? importFile.name : 'Click to select .xlsx file'}
                </div>
                {importFile && <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>{(importFile.size / 1024).toFixed(1)} KB</div>}
              </div>
              <input id="import-file-input" type="file" accept=".xlsx" style={{ display: 'none' }}
                onChange={e => { setImportFile(e.target.files[0] || null); setImportResult(null) }} />
            </div>

            {sessions.find(s => s.is_active) && (
              <div style={{ fontSize: 12, color: 'var(--text-muted)', background: 'var(--navy-800)', borderRadius: 'var(--radius-sm)', padding: '10px 14px' }}>
                📌 Students will be enrolled in the active session: <strong style={{ color: 'var(--text-primary)' }}>{sessions.find(s => s.is_active)?.name}</strong>
              </div>
            )}

            {importResult && (
              <div style={{ background: 'rgba(74,222,128,0.06)', border: '1px solid rgba(74,222,128,0.2)', borderRadius: 'var(--radius-sm)', padding: '14px 16px' }}>
                <div style={{ fontWeight: 600, color: '#4ade80', marginBottom: 8 }}>✅ Import Complete</div>
                <div style={{ fontSize: 13, display: 'flex', flexDirection: 'column', gap: 4 }}>
                  <div>✓ Created: <strong>{importResult.created_count}</strong> students</div>
                  <div>⟳ Skipped: <strong>{importResult.skipped_count}</strong> (already exist)</div>
                  {importResult.error_count > 0 && (
                    <div style={{ color: '#f87171' }}>✗ Errors: <strong>{importResult.error_count}</strong> rows — check file and retry</div>
                  )}
                </div>
              </div>
            )}

            <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
              <Button variant="ghost" onClick={() => { setShowImport(false); setImportFile(null); setImportResult(null) }}>Close</Button>
              {can(user, 'generate_invoices') && (
                <Button variant="primary" loading={importing} onClick={handleImport} disabled={!importFile}>
                  <Upload size={14} /> Import Students
                </Button>
              )}
            </div>
          </div>
        </Modal>
      )}

      {/* ── VIEW: Classes ── */}
      {view === 'classes' && (
        <>
          <PageHeader title="Students" subtitle={`Select a class to view students • ${scopeSubtitle}`}
            action={
              <div className="filter-toolbar" style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                <Select value={sessionId} onChange={e => setSessionId(e.target.value)} style={{ minWidth: 160 }}>
                  {sessions.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
                </Select>
                {can(user, 'add_student') && (
                  <Button variant="ghost" size="sm" onClick={() => { setImportFile(null); setImportResult(null); setShowImport(true) }}>
                    <Upload size={13} /> Bulk Import
                  </Button>
                )}
                {can(user, 'add_student') && (
                  <Button variant="primary" size="sm" onClick={() => setShowAdd(true)}>
                    <UserPlus size={13} /> Add Student
                  </Button>
                )}
              </div>
            }
          />

          {loading ? (
            <CardGridSkeleton cards={4} />
          ) : classSummary.length === 0 ? (
            <EmptyState icon="🎓" title="No classes found"
              description="No students are enrolled for this session yet. Add students or use Bulk Import." />
          ) : (
            <>
            {can (user, 'view_dashboard') && ( 
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 12, marginBottom: 28 }}>
                {[
                  { label: 'Total Students', value: classSummary.reduce((s, c) => s + c.student_count, 0),          color: 'var(--gold-500)' },
                  { label: 'Total Invoiced',  value: fmt(classSummary.reduce((s, c) => s + c.total_invoiced, 0)),    color: 'var(--text-primary)' },
                  { label: 'Collected',       value: fmt(classSummary.reduce((s, c) => s + c.total_collected, 0)),   color: 'var(--success)' },
                  { label: 'Outstanding',     value: fmt(classSummary.reduce((s, c) => s + c.total_outstanding, 0)), color: 'var(--danger)' },
                ].map(({ label, value, color }) => (
                  <div key={label} className="card" style={{ padding: '14px 18px' }}>
                    <div style={{ fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.06em', marginBottom: 6 }}>{label}</div>
                    <div style={{ fontSize: 18, fontFamily: 'var(--font-display)', color }}>{value}</div>
                  </div>
                ))}
              </div>
            )}

              <div className="student-card-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 16 }}>
                {classSummary.map(cls => (
                  <button key={cls.class_id} onClick={() => openClass(cls)}
                    style={{ background: 'var(--navy-900)', border: '1px solid var(--border)', borderRadius: 'var(--radius-lg)', padding: 20, cursor: 'pointer', textAlign: 'left', transition: 'all 0.15s', color: 'inherit', display: 'block', width: '100%' }}>
                    <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', marginBottom: 12 }}>
                      <div>
                        <div style={{ fontFamily: 'var(--font-display)', fontSize: 18, color: 'var(--text-primary)', marginBottom: 2 }}>{cls.class_name}</div>
                        {cls.arms?.length > 0 && (
                          <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                            {cls.arms.length} arm{cls.arms.length > 1 ? 's' : ''}: {cls.arms.map(a => a.arm).join(', ')}
                          </div>
                        )}
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 12, color: 'var(--text-muted)' }}>
                        <Users size={13} /> {cls.student_count}
                      </div>
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>Collection rate</span>
                      <span style={{ fontSize: 13, fontWeight: 700, color: cls.collection_rate >= 80 ? 'var(--success)' : cls.collection_rate >= 50 ? 'var(--warning)' : 'var(--danger)' }}>{cls.collection_rate}%</span>
                    </div>
                    <CollectionBar rate={cls.collection_rate} />
                    <StatusDots paid={cls.paid_count} partial={cls.partial_count} unpaid={cls.unpaid_count} />
                    {cls.total_outstanding > 0 && (
                      <div style={{ marginTop: 12, padding: '6px 10px', background: 'rgba(239,68,68,0.06)', border: '1px solid rgba(239,68,68,0.15)', borderRadius: 6, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                        <span style={{ fontSize: 11, color: 'var(--danger)' }}>Outstanding</span>
                        <span style={{ fontSize: 12, fontWeight: 700, color: 'var(--danger)' }}>{fmt(cls.total_outstanding)}</span>
                      </div>
                    )}
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end', marginTop: 12, gap: 4, fontSize: 12, color: 'var(--gold-400)' }}>
                      View students <ChevronRight size={13} />
                    </div>
                  </button>
                ))}
              </div>
            </>
          )}
        </>
      )}

      {/* ── VIEW: Arms ── */}
      {view === 'arms' && selectedClass && (
        <>
          <PageHeader title={selectedClass.class_name} subtitle={`Select an arm • ${scopeSubtitle}`}
            action={<Button variant="secondary" onClick={goBack}><ArrowLeft size={15} /> All Classes</Button>} />
          <Breadcrumb />
          <div style={{ marginBottom: 16 }}>
            <button onClick={() => openArm(null)}
              style={{ background: 'var(--navy-800)', border: '1px solid var(--border)', borderRadius: 'var(--radius-md)', padding: '12px 18px', cursor: 'pointer', color: 'inherit', fontSize: 13, fontWeight: 500, display: 'flex', alignItems: 'center', gap: 8, width: '100%' }}>
              <Users size={15} style={{ color: 'var(--gold-400)' }} />
              View all {selectedClass.student_count} students in {selectedClass.class_name}
              <ChevronRight size={14} style={{ marginLeft: 'auto', color: 'var(--text-muted)' }} />
            </button>
          </div>
          <div className="student-card-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: 14 }}>
            {selectedClass.arms.map(arm => (
              <button key={arm.arm} onClick={() => openArm(arm.arm)}
                style={{ background: 'var(--navy-900)', border: '1px solid var(--border)', borderRadius: 'var(--radius-lg)', padding: 18, cursor: 'pointer', textAlign: 'left', color: 'inherit', transition: 'all 0.15s', width: '100%' }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
                  <div style={{ fontFamily: 'var(--font-display)', fontSize: 22, color: 'var(--gold-400)' }}>Arm {arm.arm}</div>
                  <div style={{ fontSize: 12, color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: 4 }}><Users size={12} /> {arm.student_count}</div>
                </div>
                <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 4 }}>{selectedClass.class_name} {arm.arm}</div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>Collection</span>
                  <span style={{ fontSize: 13, fontWeight: 700, color: arm.collection_rate >= 80 ? 'var(--success)' : arm.collection_rate >= 50 ? 'var(--warning)' : 'var(--danger)' }}>{arm.collection_rate}%</span>
                </div>
                <CollectionBar rate={arm.collection_rate} height={5} />
                <StatusDots paid={arm.paid_count} partial={arm.partial_count} unpaid={arm.unpaid_count} />
              </button>
            ))}
          </div>
        </>
      )}

      {/* ── VIEW: Student table ── */}
      {view === 'students' && (
        <>
          <PageHeader
            title={selectedClass ? (selectedArm ? `${selectedClass.class_name} — Arm ${selectedArm}` : selectedClass.class_name) : 'All Students'}
            subtitle={`${total} student${total !== 1 ? 's' : ''} • ${scopeSubtitle}`}
            action={<Button variant="secondary" onClick={goBack}><ArrowLeft size={15} />{selectedArm ? ` ${selectedClass.class_name} Arms` : ' All Classes'}</Button>}
          />
          <Breadcrumb />

          <div className="filter-toolbar" style={{ display: 'flex', gap: 12, marginBottom: 20, flexWrap: 'wrap', alignItems: 'center' }}>
            <div style={{ flex: 1, minWidth: 200, position: 'relative' }}>
              <Search size={15} style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)', pointerEvents: 'none' }} />
              <input placeholder="Search name, admission no, guardian…" value={searchInput}
                onChange={e => setSearchInput(e.target.value)}
                style={{ width: '100%', background: 'var(--navy-800)', border: '1px solid var(--border)', borderRadius: 'var(--radius-sm)', padding: '10px 14px 10px 36px', color: 'var(--text-primary)', outline: 'none', fontSize: 14 }} />
            </div>
            <Select value={paymentFilter} onChange={e => { setPaymentFilter(e.target.value); setPage(1) }} style={{ minWidth: 140 }}>
              <option value="">All statuses</option>
              <option value="paid">Paid</option>
              <option value="partial">Partial</option>
              <option value="unpaid">Unpaid</option>
            </Select>
          </div>

          <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
            {loading ? (
              <TableSkeleton columns={8} rows={8} />
            ) : students.length === 0 ? (
              <EmptyState icon="👨‍🎓" title="No students found"
                description={search ? 'Try a different search term.' : 'No students match the selected filters.'} />
            ) : (
              <div className="table-wrap">
                <table className="stacked-table">
                  <thead>
                    <tr>
                      <th>Student</th>
                      <th>Adm. No.</th>
                      {!selectedClass && <th>Class</th>}
                      {selectedClass && !selectedArm && selectedClass.arms?.length > 0 && <th>Arm</th>}
                      <th>Guardian</th>
                      <th>Phone</th>
                      <th>Fee Status</th>
                      <th>Balance</th>
                    </tr>
                  </thead>
                  <tbody>
                    {students.map(s => {
                      const balanceNum = parseFloat(s.balance || 0)
                      return (
                        <tr key={s.id}>
                          <td data-label="Student">
                            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                              <div style={{ width: 32, height: 32, borderRadius: '50%', background: `hsl(${(s.first_name?.charCodeAt(0) ?? 65) * 5 % 360}, 35%, 22%)`, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 12, fontWeight: 600, color: 'var(--gold-400)', flexShrink: 0 }}>
                                {s.first_name?.[0]}{s.last_name?.[0]}
                              </div>
                              <div>
                                <div style={{ fontWeight: 500, fontSize: 14 }}>{s.first_name} {s.last_name}</div>
                                <div style={{ fontSize: 11, color: s.status === 'active' ? 'var(--success)' : 'var(--text-muted)' }}>{s.status}</div>
                              </div>
                            </div>
                          </td>
                          <td data-label="Admission No." style={{ fontFamily: 'monospace', fontSize: 12, color: 'var(--text-secondary)' }}>{s.admission_number}</td>
                          {!selectedClass && <td data-label="Class" style={{ fontSize: 13 }}>{s.class_arm_name || '—'}</td>}
                          {selectedClass && !selectedArm && selectedClass.arms?.length > 0 && (
                            <td data-label="Arm">{s.arm
                              ? <span style={{ background: 'rgba(212,168,67,0.1)', color: 'var(--gold-400)', border: '1px solid rgba(212,168,67,0.2)', borderRadius: 12, padding: '2px 8px', fontSize: 11, fontWeight: 600 }}>Arm {s.arm}</span>
                              : <span style={{ color: 'var(--text-muted)', fontSize: 12 }}>—</span>}
                            </td>
                          )}
                          <td data-label="Guardian" style={{ fontSize: 13 }}>{s.guardian_name || '—'}</td>
                          <td data-label="Phone">
                            {s.guardian_phone
                              ? <a href={`tel:${s.guardian_phone}`} style={{ display: 'flex', alignItems: 'center', gap: 5, color: 'var(--text-secondary)', fontSize: 13 }}><Phone size={12} /> {s.guardian_phone}</a>
                              : <span style={{ color: 'var(--text-muted)', fontSize: 12 }}>—</span>}
                          </td>
                          <td data-label="Fee Status">
                            {s.payment_status
                              ? <span className={`badge badge-${s.payment_status === 'paid' ? 'paid' : s.payment_status === 'partial' ? 'partial' : 'unpaid'}`}>{s.payment_status}</span>
                              : <span style={{ color: 'var(--text-muted)', fontSize: 12 }}>No invoice</span>}
                          </td>
                          <td data-label="Balance" style={{ fontWeight: balanceNum > 0 ? 600 : 400, color: balanceNum > 0 ? 'var(--danger)' : 'var(--success)', fontSize: 13 }}>
                            {s.payment_status ? fmt(balanceNum) : '—'}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}

            {totalPages > 1 && (
              <div className="table-pagination" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '14px 20px', borderTop: '1px solid var(--border)' }}>
                <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>Page {page} of {totalPages} — {total} students</span>
                <div style={{ display: 'flex', gap: 8 }}>
                  <Button variant="secondary" size="sm" onClick={() => setPage(p => p - 1)} disabled={page === 1}>← Prev</Button>
                  <Button variant="secondary" size="sm" onClick={() => setPage(p => p + 1)} disabled={page === totalPages}>Next →</Button>
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  )
}
