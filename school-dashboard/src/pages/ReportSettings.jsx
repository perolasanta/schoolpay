// src/pages/ReportSettings.jsx
// School-wide defaults plus per-class positions overrides. Admin only.
import { useEffect, useState } from 'react'
import toast from 'react-hot-toast'
import api from '../lib/api'
import friendlyError from '../lib/friendlyError'
import { PageHeader, Button, Input, Select, Spinner } from '../components/ui'

const DEFAULT_FORM = {
  template_key: 'classic', school_motto: '', headteacher_name: '', decimals: 1,
  next_term_begins: '', accent_color: '#D4A843', show_position: true,
  show_class_average: true, hold_until_fees_cleared: false,
}
const box = {
  background: 'var(--navy-800)', border: '1px solid rgba(255,255,255,0.1)',
  borderRadius: 'var(--radius-sm)', padding: '10px 12px',
  color: 'var(--text-primary)', width: '100%', fontSize: 13, boxSizing: 'border-box',
}
const th = { textAlign: 'left', fontSize: 11, textTransform: 'uppercase', color: 'var(--text-muted)', padding: '8px 10px', overflowWrap: 'normal', wordBreak: 'normal' }
const td = { padding: '8px 10px', fontSize: 13, borderTop: '1px solid var(--border)', overflowWrap: 'normal', wordBreak: 'normal' }

function asForm(data) {
  const next = { ...DEFAULT_FORM, ...(data || {}) }
  next.school_motto = next.school_motto || ''
  next.headteacher_name = next.headteacher_name || ''
  next.next_term_begins = next.next_term_begins || ''
  next.decimals = Number(next.decimals)
  return next
}

export default function ReportSettings() {
  const [form, setForm] = useState(DEFAULT_FORM)
  const [savedForm, setSavedForm] = useState(null)
  const [classes, setClasses] = useState([])
  const [summaryClassId, setSummaryClassId] = useState('')
  const [summary, setSummary] = useState(null)
  const [summaryRevision, setSummaryRevision] = useState(0)
  const [selected, setSelected] = useState(new Set())
  const [loading, setLoading] = useState(true)
  const [loadingSummary, setLoadingSummary] = useState(false)
  const [saving, setSaving] = useState(false)
  const [savingClasses, setSavingClasses] = useState(false)
  const [previewing, setPreviewing] = useState(false)

  const loadClassSettings = async () => {
    const response = await api.get('/report-cards/settings/classes')
    const data = response.data?.data || {}
    const rows = data.classes || []
    setClasses(rows)
    setSummaryClassId(current => current || rows[0]?.class_id || '')
  }

  const load = async () => {
    try {
      const [settings] = await Promise.all([
        api.get('/report-cards/settings'),
        loadClassSettings(),
      ])
      const next = asForm(settings.data?.data)
      setForm(next)
      setSavedForm(next)
    } catch (err) {
      toast.error(friendlyError(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  useEffect(() => {
    if (!summaryClassId) {
      setSummary(null)
      return
    }
    let active = true
    setLoadingSummary(true)
    api.get(`/report-cards/settings/summary?class_id=${encodeURIComponent(summaryClassId)}`)
      .then(response => { if (active) setSummary(response.data?.data || null) })
      .catch(err => {
        if (active) {
          setSummary(null)
          toast.error(friendlyError(err))
        }
      })
      .finally(() => { if (active) setLoadingSummary(false) })
    return () => { active = false }
  }, [summaryClassId, summaryRevision])

  const set = (key, value) => setForm(current => ({ ...current, [key]: value }))
  const hasUnsavedChanges = Boolean(savedForm) && Object.keys(DEFAULT_FORM).some(
    key => String(form[key] ?? '') !== String(savedForm[key] ?? ''),
  )

  const save = async event => {
    event.preventDefault()
    setSaving(true)
    try {
      await api.put('/report-cards/settings', { ...form, decimals: Number(form.decimals) })
      toast.success('Report settings saved.')
      await load()
      setSummaryRevision(current => current + 1)
    } catch (err) {
      toast.error(friendlyError(err))
    } finally {
      setSaving(false)
    }
  }

  const toggleSelected = classId => setSelected(previous => {
    const next = new Set(previous)
    if (next.has(classId)) next.delete(classId)
    else next.add(classId)
    return next
  })

  const applyToSelected = async showPosition => {
    if (!selected.size) {
      toast.error('Select at least one class first.')
      return
    }
    setSavingClasses(true)
    try {
      await api.put('/report-cards/settings/classes', {
        updates: [...selected].map(classId => ({ class_id: classId, show_position: showPosition })),
      })
      toast.success('Class positions updated.')
      setSelected(new Set())
      await loadClassSettings()
      setSummaryRevision(current => current + 1)
    } catch (err) {
      toast.error(friendlyError(err))
    } finally {
      setSavingClasses(false)
    }
  }

  const setClassOverride = async (classId, showPosition) => {
    setSavingClasses(true)
    try {
      await api.put('/report-cards/settings/classes', {
        updates: [{ class_id: classId, show_position: showPosition }],
      })
      toast.success('Class positions updated.')
      await loadClassSettings()
      setSummaryRevision(current => current + 1)
    } catch (err) {
      toast.error(friendlyError(err))
    } finally {
      setSavingClasses(false)
    }
  }

  const openSamplePreview = async () => {
    if (!summaryClassId) return
    const previewWindow = window.open('about:blank', '_blank')
    setPreviewing(true)
    try {
      const response = await api.get(
        `/report-cards/preview/sample?class_id=${encodeURIComponent(summaryClassId)}&template_key=${encodeURIComponent(form.template_key)}`,
        { responseType: 'blob' },
      )
      const url = URL.createObjectURL(new Blob([response.data], { type: 'application/pdf' }))
      if (previewWindow) previewWindow.location.href = url
      else {
        const anchor = document.createElement('a')
        anchor.href = url
        anchor.target = '_blank'
        anchor.rel = 'noopener noreferrer'
        anchor.click()
      }
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (err) {
      previewWindow?.close()
      toast.error(friendlyError(err))
    } finally {
      setPreviewing(false)
    }
  }

  const classesWithEffectiveValues = classes.map(row => ({
    ...row,
    effective: row.show_position === null || row.show_position === undefined
      ? Boolean(form.show_position)
      : Boolean(row.show_position),
  }))
  const allSelected = classesWithEffectiveValues.length > 0
    && classesWithEffectiveValues.every(row => selected.has(row.class_id))
  const previewSummary = summary ? {
    ...summary,
    template_key: form.template_key,
    school_motto: form.school_motto,
    headteacher_name: form.headteacher_name,
    decimals: Number(form.decimals),
    next_term_begins: form.next_term_begins,
    accent_color: form.accent_color,
    show_class_average: Boolean(form.show_class_average),
    positions_on: summary.positions_override === null || summary.positions_override === undefined
      ? Boolean(form.show_position)
      : Boolean(summary.positions_on),
    hold_until_fees_cleared: Boolean(form.hold_until_fees_cleared),
  } : null

  return (
    <div style={{ minWidth: 0, width: '100%' }}>
      <PageHeader title="Report Settings" subtitle="Choose how report cards look and where positions are shown." />
      {loading ? <Spinner /> : (
        <>
          <div style={{ display: 'grid', gap: 16, width: '100%', minWidth: 0, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 420px), 1fr))', alignItems: 'start' }}>
            <form className="card" onSubmit={save} style={{ display: 'grid', gap: 16, minWidth: 0 }}>
              <h2 style={{ fontSize: 17, fontFamily: 'var(--font-display)', margin: 0 }}>School defaults</h2>
              <Select label="Template" value={form.template_key} onChange={event => set('template_key', event.target.value)}>
                <option value="classic">Classic — full termly card with grading key</option>
                <option value="compact">Compact — single-page smaller layout</option>
              </Select>
              <Input label="School motto" value={form.school_motto} onChange={event => set('school_motto', event.target.value)} placeholder="Learning for excellence" />
              <Input label="Headteacher name" value={form.headteacher_name} onChange={event => set('headteacher_name', event.target.value)} />
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(min(100%,180px),1fr))', gap: 12 }}>
                <Select label="Display decimals" value={form.decimals} onChange={event => set('decimals', event.target.value)}>
                  <option value="0">0</option><option value="1">1</option><option value="2">2</option>
                </Select>
                <div>
                  <label style={{ display: 'block', fontSize: 12, color: 'var(--text-secondary)', marginBottom: 6 }}>Accent colour</label>
                  <input type="color" value={form.accent_color || '#D4A843'} onChange={event => set('accent_color', event.target.value)} style={{ ...box, height: 42, padding: 4 }} />
                </div>
              </div>
              <Input label="Next term begins" type="date" value={form.next_term_begins || ''} onChange={event => set('next_term_begins', event.target.value || null)} />
              <label style={{ fontSize: 13, display: 'flex', gap: 8, alignItems: 'center' }}>
                <input type="checkbox" checked={!!form.show_position} onChange={event => set('show_position', event.target.checked)} /> Show positions by default
              </label>
              <label style={{ fontSize: 13, display: 'flex', gap: 8, alignItems: 'center' }}>
                <input type="checkbox" checked={!!form.show_class_average} onChange={event => set('show_class_average', event.target.checked)} /> Show class average
              </label>
              <label style={{ fontSize: 13, display: 'flex', gap: 8, alignItems: 'center' }}>
                <input type="checkbox" checked={!!form.hold_until_fees_cleared} onChange={event => set('hold_until_fees_cleared', event.target.checked)} /> Hold report cards until fees are cleared
              </label>
              <small style={{ color: 'var(--text-secondary)' }}>This only affects release; it never changes scores or results.</small>
              <div><Button loading={saving} type="submit">Save settings</Button></div>
            </form>

            <section className="card" style={{ minWidth: 0 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                <h2 style={{ fontSize: 17, fontFamily: 'var(--font-display)', margin: 0 }}>Settings summary</h2>
                {hasUnsavedChanges && <strong style={{ color: '#fbbf24', fontSize: 12 }}>Unsaved changes</strong>}
              </div>
              <div style={{ marginTop: 12 }}>
                <Select label="Class for summary and preview" value={summaryClassId} onChange={event => setSummaryClassId(event.target.value)}>
                  <option value="">Select class…</option>
                  {classesWithEffectiveValues.map(row => <option key={row.class_id} value={row.class_id}>{row.class_name}</option>)}
                </Select>
              </div>
              {loadingSummary ? <Spinner /> : previewSummary ? (
                <div style={{ display: 'grid', gap: 8, marginTop: 12, fontSize: 12.5, color: 'var(--text-secondary)' }}>
                  <div><strong>Class:</strong> {previewSummary.class_name}</div>
                  <div><strong>Template:</strong> {previewSummary.template_key === 'compact' ? 'Compact' : 'Classic'}</div>
                  <div><strong>Motto / headteacher:</strong> {previewSummary.school_motto || '—'} / {previewSummary.headteacher_name || '—'}</div>
                  <div><strong>Decimals:</strong> {previewSummary.decimals} · <strong>Next term:</strong> {previewSummary.next_term_begins || '—'}</div>
                  <div><strong>Accent:</strong> <span style={{ display: 'inline-block', width: 11, height: 11, borderRadius: 3, background: previewSummary.accent_color, verticalAlign: 'middle' }} /> {previewSummary.accent_color}</div>
                  <div><strong>Class average:</strong> {previewSummary.show_class_average ? 'On' : 'Off'} · <strong>Positions:</strong> {previewSummary.positions_on ? 'On' : 'Off'} · <strong>Fee hold:</strong> {previewSummary.hold_until_fees_cleared ? 'On' : 'Off'}</div>
                  <div><strong>Default grade scale:</strong> {previewSummary.grade_scale?.name || '—'}</div>
                  <div><strong>Grade bands:</strong> {(previewSummary.grade_scale?.bands || []).map(band => `${band.grade} ${band.min_percent}–${band.max_percent}`).join(' · ') || '—'}</div>
                  <div><strong>Assessment components:</strong> {(previewSummary.assessment_components || []).map(component => `${component.name} (max ${component.max_score})`).join(' · ') || 'None'} · Total max {previewSummary.assessment_total_maximum}</div>
                  <div><strong>Subjects offered:</strong> {previewSummary.subjects_offered} · {(previewSummary.subjects || []).map(subject => subject.name).join(', ') || 'None'}</div>
                  <div><strong>Module:</strong> {previewSummary.module?.state || 'unknown'}{previewSummary.module?.watermark ? ' — sample PDFs are watermarked' : ''}</div>
                  <div style={{ color: 'var(--text-muted)' }}>The PDF preview uses fictional scores for “Sample Student”; it does not read real student data.</div>
                  <div><Button variant="secondary" onClick={openSamplePreview} loading={previewing} disabled={!summaryClassId || previewing}>Preview sample report card</Button></div>
                  <small style={{ color: 'var(--text-muted)' }}>The PDF uses saved settings, with the selected template applied. Save other edits before previewing them.</small>
                </div>
              ) : !loadingSummary ? <p style={{ color: 'var(--text-muted)', fontSize: 13 }}>Select a class to load its effective settings.</p> : null}
            </section>
          </div>

          <section className="card" style={{ minWidth: 0, marginTop: 16 }}>
            <h2 style={{ fontSize: 17, fontFamily: 'var(--font-display)', margin: '0 0 6px' }}>Positions by class</h2>
            <p style={{ fontSize: 12.5, color: 'var(--text-muted)', margin: '0 0 12px' }}>
              Classes set to “Use default” follow the current school setting unless a class override is set.
            </p>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginBottom: 10 }}>
              <label style={{ fontSize: 12, display: 'flex', gap: 6, alignItems: 'center', whiteSpace: 'nowrap' }}>
                <input type="checkbox" checked={allSelected} onChange={() => {
                  if (allSelected) setSelected(new Set())
                  else setSelected(new Set(classesWithEffectiveValues.map(row => row.class_id)))
                }} /> All
              </label>
              <span style={{ fontSize: 12, color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>Set selected:</span>
              <Button size="sm" variant="secondary" loading={savingClasses} onClick={() => applyToSelected(null)} disabled={!selected.size}>Use default</Button>
              <Button size="sm" variant="secondary" loading={savingClasses} onClick={() => applyToSelected(true)} disabled={!selected.size}>Show</Button>
              <Button size="sm" variant="secondary" loading={savingClasses} onClick={() => applyToSelected(false)} disabled={!selected.size}>Hide</Button>
            </div>
            <div className="table-wrap"><table className="report-card-table report-card-table-wide" style={{ minWidth: 420 }}>
              <thead><tr>
                <th style={{ ...th, width: 44, minWidth: 44 }}>Select</th>
                <th style={{ ...th, minWidth: 150 }}>Class</th>
                <th style={{ ...th, minWidth: 150 }}>Positions</th>
                <th style={{ ...th, minWidth: 110 }}>Effective</th>
              </tr></thead>
              <tbody>{classesWithEffectiveValues.map(row => (
                <tr key={row.class_id}>
                  <td style={td}><input type="checkbox" checked={selected.has(row.class_id)} onChange={() => toggleSelected(row.class_id)} aria-label={`Select ${row.class_name}`} /></td>
                  <td style={td}>{row.class_name}</td>
                  <td style={td}>
                    <select
                      value={row.show_position === null || row.show_position === undefined ? 'default' : (row.show_position ? 'show' : 'hide')}
                      onChange={event => setClassOverride(row.class_id, event.target.value === 'default' ? null : event.target.value === 'show')}
                      style={{ ...box, padding: '6px 8px' }}
                      aria-label={`Positions for ${row.class_name}`}
                    >
                      <option value="default">Use default</option>
                      <option value="show">Show</option>
                      <option value="hide">Hide</option>
                    </select>
                  </td>
                  <td style={{ ...td, whiteSpace: 'nowrap' }}>{row.effective ? 'On' : 'Off'}</td>
                </tr>
              ))}</tbody>
            </table></div>
            {!classes.length && <p style={{ fontSize: 13, color: 'var(--text-muted)' }}>No classes have been set up yet.</p>}
            <small style={{ display: 'block', marginTop: 10, color: 'var(--text-muted)' }}>
              Cards already approved are frozen and do not change when settings are updated.
            </small>
          </section>
        </>
      )}
    </div>
  )
}
