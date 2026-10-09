// src/pages/FeeStructure.jsx
// Build fee templates per class per term.
// school_admin only. Each class gets one fee structure per term.
// Line items: Tuition, PTA, Development Levy, etc.

import { useState, useEffect, useCallback } from 'react'
import { Plus, Pencil, Trash2, DollarSign, ChevronDown, ChevronRight } from 'lucide-react'
import { PageHeader, Button, Modal, Spinner, EmptyState, TableSkeleton } from '../components/ui'
import api from '../lib/api'
import toast from 'react-hot-toast'

const fmt = n => n != null ? `₦${Number(n).toLocaleString('en-NG')}` : '—'

const iStyle = {
  width: '100%', background: 'var(--navy-800)', border: '1px solid var(--border)',
  borderRadius: 'var(--radius-sm)', padding: '9px 12px', color: 'var(--text-primary)',
  outline: 'none', fontSize: 14, boxSizing: 'border-box',
}
const lStyle = { fontSize: 12, color: 'var(--text-muted)', marginBottom: 5, display: 'block', fontWeight: 500 }

const FEE_CATEGORIES = ['tuition', 'pta', 'development', 'sport', 'exam', 'uniform', 'books', 'transport', 'feeding', 'lesson', 'other']
const EMPTY_LINE = { name: '', category: 'tuition', amount: '', is_mandatory: true, is_one_time: false, sort_order: 0 }
const getStructureLines = (structure) => structure?.line_items || structure?.fee_line_items || []

export default function FeeStructure() {
  const [terms, setTerms]         = useState([])
  const [classes, setClasses]     = useState([])
  const [structures, setStructures] = useState([])
  const [loading, setLoading]     = useState(true)

  const [selectedTerm, setSelectedTerm] = useState('')
  const [showModal, setShowModal] = useState(false)
  const [editStructure, setEditStructure] = useState(null)
  const [form, setForm] = useState({ class_id: '', term_id: '', name: '', due_date: '', lines: [{ ...EMPTY_LINE }] })

  const [saving, setSaving]       = useState(false)
  const [expandedId, setExpandedId] = useState(null)

  // ── Load data ─────────────────────────────────────────────

useEffect(() => {
  const init = async () => {
    setLoading(true)
    try {
      const [termsRes, classesRes] = await Promise.all([
        api.get('/academic/terms'),
        api.get('/academic/classes'),
      ])
      const fetchedTerms   = termsRes.data.data   || []
      const fetchedClasses = classesRes.data.data || []
      setTerms(fetchedTerms)
      setClasses(fetchedClasses)

      const activeTerm = fetchedTerms.find(t => t.is_active)
      const termId = activeTerm?.id || fetchedTerms[0]?.id || ''
      if (termId) {
        setSelectedTerm(termId)
        const structRes = await api.get(`/fees/fee-structures?term_id=${termId}`)
        setStructures(structRes.data.data || [])
      }
    } catch { toast.error('Failed to load data') }
    finally { setLoading(false) }
  }
  init()
}, [])

  const loadStructures = async (termId) => {
    try {
      const res = await api.get(`/fees/fee-structures?term_id=${termId}`)
      setStructures(res.data.data || [])
    } catch { setStructures([]) }
  }

  const handleTermChange = (termId) => {
    setSelectedTerm(termId)
    loadStructures(termId)
  }

  // ── Modal helpers ─────────────────────────────────────────
  const openAdd = () => {
    setEditStructure(null)
    setForm({ class_id: '', term_id: selectedTerm, name: '', due_date: '', lines: [{ ...EMPTY_LINE }] })
    setShowModal(true)
  }

  const openEdit = (s) => {
    const lines = getStructureLines(s)
    setEditStructure(s)
    setForm({
      class_id: s.class_id,
      term_id:  s.term_id,
      name: s.name || '',
      due_date: s.due_date || '',
      lines: lines.map(l => ({
        id:           l.id,
        name:         l.name,
        category:     l.category,
        amount:       String(l.amount),
        is_mandatory: l.is_mandatory,
        is_one_time:  l.is_one_time || false,
        sort_order:   l.sort_order || 0,
      })),
    })
    setShowModal(true)
  }

  const addLine = () => setForm(f => ({ ...f, lines: [...f.lines, { ...EMPTY_LINE }] }))
  const removeLine = (i) => setForm(f => ({ ...f, lines: f.lines.filter((_, idx) => idx !== i) }))
  const updateLine = (i, field, value) => setForm(f => ({
    ...f,
    lines: f.lines.map((l, idx) => idx === i ? { ...l, [field]: value } : l),
  }))

  const totalAmount = form.lines.reduce((sum, l) => sum + (parseFloat(l.amount) || 0), 0)

  const save = async () => {
    if (!form.class_id) return toast.error('Please select a class')
    if (!form.term_id)  return toast.error('Please select a term')
    if (form.lines.length === 0) return toast.error('Add at least one fee item')
    const invalid = form.lines.find(l => !l.name.trim() || !l.amount || isNaN(parseFloat(l.amount)))
    if (invalid) return toast.error('All fee items must have a name and amount')
    if (!form.due_date) return toast.error('Payment due date is required')

    setSaving(true)
    try {
      const payload = {
  class_id: form.class_id,
  term_id:  form.term_id,
  name:     form.name || `${classes.find(c => c.id === form.class_id)?.name} Fee Structure`,
  due_date: form.due_date,
  line_items: form.lines.map((l, i) => ({
    name:         l.name.trim(),
    category:     l.category,
    amount:       parseFloat(l.amount),
    is_mandatory: l.is_mandatory,
    is_one_time:  l.is_one_time || false,
    sort_order:   i,
  })),
}

if (editStructure) {
        await api.patch(`/fees/fee-structures/${editStructure.id}`, payload)
        toast.success('Fee structure updated')
      } else {
        await api.post('/fees/fee-structures', payload)
        toast.success('Fee structure created')
      }
      setShowModal(false)
      setExpandedId(null)
      loadStructures(form.term_id || selectedTerm)

    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to save fee structure')
    } finally { setSaving(false) }
  }

  const selectedTermObj = terms.find(t => t.id === selectedTerm)

  // Classes that don't have a structure yet (for the add form)
  const usedClassIds = structures.map(s => s.class_id)
  const availableClasses = editStructure
    ? classes
    : classes.filter(c => !usedClassIds.includes(c.id))

  return (
    <div className="animate-in">
      <PageHeader
        title="Fee Structure"
        subtitle="Set fees per class per term. These become invoice line items."
        action={
          <Button variant="primary" onClick={openAdd} disabled={!selectedTerm || availableClasses.length === 0}>
            <Plus size={14} /> Add Fee Structure
          </Button>
        }
      />

      {/* Term selector */}
      <div style={{ display: 'flex', gap: 12, marginBottom: 20, alignItems: 'center' }}>
        <label style={{ fontSize: 13, color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>Viewing term:</label>
        <select
          value={selectedTerm}
          onChange={e => handleTermChange(e.target.value)}
          style={{ background: 'var(--navy-800)', border: '1px solid var(--border)', borderRadius: 'var(--radius-sm)', padding: '8px 14px', color: 'var(--text-primary)', outline: 'none', cursor: 'pointer', fontSize: 14 }}
        >
          <option value="">Select term…</option>
          {terms.map(t => <option key={t.id} value={t.id}>{t.name}{t.is_active ? ' (active)' : ''}</option>)}
        </select>
        {selectedTermObj && (
          <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>
            {availableClasses.length === 0 && structures.length > 0
              ? '✅ All classes have fee structures'
              : `${structures.length} of ${classes.length} classes configured`}
          </span>
        )}
      </div>

      {/* Structures list */}
      <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
        {loading ? (
          <TableSkeleton columns={6} rows={6} />
        ) : !selectedTerm ? (
          <EmptyState icon="📋" title="Select a term" description="Choose a term above to view or create fee structures." />
        ) : structures.length === 0 ? (
          <EmptyState icon="💰" title="No fee structures yet" description="Click 'Add Fee Structure' to configure fees for each class." />
        ) : (
          <div>
            {structures.map(s => {
              const cls = classes.find(c => c.id === s.class_id)
              const lines = getStructureLines(s)
              const total = lines.reduce((sum, l) => sum + parseFloat(l.amount || 0), 0)
              const isExpanded = expandedId === s.id
              return (
                <div key={s.id} style={{ borderBottom: '1px solid var(--border)' }}>
                  <div
                    onClick={() => setExpandedId(isExpanded ? null : s.id)}
                    style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '14px 20px', cursor: 'pointer' }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                      {isExpanded ? <ChevronDown size={15} style={{ color: 'var(--text-muted)' }} /> : <ChevronRight size={15} style={{ color: 'var(--text-muted)' }} />}
                      <div>
                        <span style={{ fontWeight: 600 }}>{cls?.name || s.class_id}</span>
                        <span style={{ fontSize: 12, color: 'var(--text-muted)', marginLeft: 10 }}>{lines.length} items</span>
                      </div>
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                      <span style={{ fontWeight: 700, color: 'var(--gold-400)', fontSize: 15 }}>{fmt(total)}</span>
                      <Button size="sm" variant="ghost" onClick={e => { e.stopPropagation(); openEdit(s) }}>
                        <Pencil size={12} /> Edit
                      </Button>
                    </div>
                  </div>
                  {isExpanded && (
                    <div style={{ padding: '0 20px 16px 44px' }}>
                      <div className="table-wrap">
                        <table style={{ width: '100%', fontSize: 13, borderCollapse: 'collapse' }}>
                        <thead>
                          <tr>
                            {['Item', 'Category', 'Amount', 'Mandatory'].map(h => (
                              <th key={h} style={{ textAlign: 'left', padding: '6px 10px', fontSize: 11, color: 'var(--text-muted)', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.05em', borderBottom: '1px solid var(--border)' }}>{h}</th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {lines.map((l, i) => (
                            <tr key={i}>
                              <td style={{ padding: '8px 10px', fontWeight: 500 }}>{l.name}</td>
                              <td style={{ padding: '8px 10px', color: 'var(--text-muted)', textTransform: 'capitalize' }}>{l.category?.replace('_', ' ')}</td>
                              <td style={{ padding: '8px 10px', color: 'var(--gold-400)', fontWeight: 600 }}>{fmt(l.amount)}</td>
                              <td style={{ padding: '8px 10px', color: l.is_mandatory ? '#4ade80' : 'var(--text-muted)' }}>{l.is_mandatory ? 'Yes' : 'No'}</td>
                            </tr>
                          ))}
                        </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* ── Modal ── */}
      {showModal && (
        <Modal title={editStructure ? 'Edit Fee Structure' : 'New Fee Structure'} onClose={() => setShowModal(false)} width={580}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div className="responsive-form-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              <div>
                <label style={lStyle}>Class *</label>
                <select style={iStyle} value={form.class_id} onChange={e => setForm(f => ({ ...f, class_id: e.target.value }))} disabled={!!editStructure}>
                  <option value="">Select class…</option>
                  {(editStructure ? classes : availableClasses).map(c => (
                    <option key={c.id} value={c.id}>{c.name}{c.arm ? ` (${c.arm})` : ''}</option>
                  ))}
                </select>
                {!editStructure && availableClasses.length === 0 && (
                  <div style={{ fontSize: 11, color: '#f87171', marginTop: 4 }}>All classes already have fee structures for this term.</div>
                )}
              </div>
              <div>
                <label style={lStyle}>Term *</label>
                <select style={iStyle} value={form.term_id} onChange={e => setForm(f => ({ ...f, term_id: e.target.value }))}>
                  <option value="">Select term…</option>
                  {terms.map(t => <option key={t.id} value={t.id}>{t.name}{t.is_active ? ' (active)' : ''}</option>)}
                </select>
              </div>
            </div>
<div>
  <label style={lStyle}>Structure Name <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>(auto-filled if blank)</span></label>
  <input style={iStyle} value={form.name} onChange={e => setForm(f => ({ ...f, name: e.target.value }))} placeholder="e.g. JSS 1 First Term Fees" />
</div>
<div>
  <label style={lStyle}>Payment Due Date *</label>
  <input style={iStyle} type="date" value={form.due_date} onChange={e => setForm(f => ({ ...f, due_date: e.target.value }))} />
</div>
            {/* Fee line items */}
            <div>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 10 }}>
                <label style={{ ...lStyle, marginBottom: 0 }}>Fee Items *</label>
                <Button size="sm" variant="ghost" onClick={addLine}><Plus size={12} /> Add Item</Button>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {form.lines.map((line, i) => (
                  <div key={i} className="fee-line-item-grid" style={{ display: 'grid', gridTemplateColumns: '2fr 1.2fr 1fr 80px 32px', gap: 8, alignItems: 'center' }}>
                    <input
                      style={iStyle}
                      placeholder="e.g. Tuition, PTA Levy, Dev. Fee"
                      value={line.name}
                      onChange={e => updateLine(i, 'name', e.target.value)}
                    />
                    <select style={iStyle} value={line.category} onChange={e => updateLine(i, 'category', e.target.value)}>
                      {FEE_CATEGORIES.map(c => <option key={c} value={c}>{c.replace('_', ' ')}</option>)}
                    </select>
                    <input
                      style={iStyle}
                      type="number"
                      placeholder="Amount ₦"
                      value={line.amount}
                      onChange={e => updateLine(i, 'amount', e.target.value)}
                    />
                    <select style={{ ...iStyle, padding: '9px 6px' }} value={String(line.is_mandatory)} onChange={e => updateLine(i, 'is_mandatory', e.target.value === 'true')}>
                      <option value="true">Mandatory</option>
                      <option value="false">Optional</option>
                    </select>
                    <button onClick={() => removeLine(i)} disabled={form.lines.length === 1} style={{ background: 'none', border: 'none', cursor: 'pointer', color: form.lines.length === 1 ? 'var(--border)' : '#f87171', padding: 0, display: 'flex' }}>
                      <Trash2 size={14} />
                    </button>
                  </div>
                ))}
              </div>

              {/* Total */}
              <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 12, paddingTop: 12, borderTop: '1px solid var(--border)' }}>
                <span style={{ fontSize: 13, color: 'var(--text-muted)', marginRight: 12 }}>Total per student:</span>
                <span style={{ fontSize: 16, fontWeight: 700, color: 'var(--gold-400)' }}>{fmt(totalAmount)}</span>
              </div>
            </div>

            <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
              <Button variant="ghost" onClick={() => setShowModal(false)}>Cancel</Button>
              <Button variant="primary" loading={saving} onClick={save}>
                {editStructure ? 'Save Changes' : 'Create Structure'}
              </Button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  )
}
