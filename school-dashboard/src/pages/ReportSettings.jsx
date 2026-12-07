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

export default function ReportSettings() {
  const [form, setForm] = useState(DEFAULT_FORM)
  const [classes, setClasses] = useState([])
  const [schoolDefault, setSchoolDefault] = useState(true)
  const [selected, setSelected] = useState(new Set())
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [savingClasses, setSavingClasses] = useState(false)

  const load = async () => {
    try {
      const [settings, classSettings] = await Promise.all([
        api.get('/report-cards/settings'),
        api.get('/report-cards/settings/classes'),
      ])
      setForm(f => ({ ...f, ...(settings.data?.data || {}) }))
      setClasses(classSettings.data?.data?.classes || [])
      setSchoolDefault(classSettings.data?.data?.school_default ?? true)
    } catch (err) {
      toast.error(friendlyError(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  const set = (key, value) => setForm(f => ({ ...f, [key]: value }))

  const save = async e => {
    e.preventDefault()
    setSaving(true)
    try {
      await api.put('/report-cards/settings', { ...form, decimals: Number(form.decimals) })
      toast.success('Report settings saved.')
      await load()
    } catch (err) {
      toast.error(friendlyError(err))
    } finally {
      setSaving(false)
    }
  }

  const toggleSelected = classId => setSelected(prev => {
    const nextSet = new Set(prev)
    if (nextSet.has(classId)) nextSet.delete(classId)
    else nextSet.add(classId)
    return nextSet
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
      await load()
    } catch (err) {
      toast.error(friendlyError(err))
    } finally {
      setSavingClasses(false)
    }
  }

  const allSelected = classes.length > 0 && classes.every(row => selected.has(row.class_id))

  return (
    <div style={{ minWidth: 0, width: '100%' }}>
      <PageHeader title="Report Settings" subtitle="Choose how report cards look and where positions are shown." />
      {loading ? <Spinner /> : (
        <div style={{ display: 'grid', gap: 16, width: '100%', minWidth: 0, gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 420px), 1fr))', alignItems: 'start' }}>
          <form className="card" onSubmit={save} style={{ display: 'grid', gap: 16, minWidth: 0 }}>
            <h2 style={{ fontSize: 17, fontFamily: 'var(--font-display)', margin: 0 }}>School defaults</h2>
            <Select label="Template" value={form.template_key} onChange={e => set('template_key', e.target.value)}>
              <option value="classic">Classic — full termly card with grading key</option>
              <option value="compact">Compact — single-page smaller layout</option>
            </Select>
            <Input label="School motto" value={form.school_motto || ''} onChange={e => set('school_motto', e.target.value)} placeholder="Learning for excellence" />
            <Input label="Headteacher name" value={form.headteacher_name || ''} onChange={e => set('headteacher_name', e.target.value)} />
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(min(100%,180px),1fr))', gap: 12 }}>
              <Select label="Display decimals" value={form.decimals} onChange={e => set('decimals', e.target.value)}>
                <option value="0">0</option><option value="1">1</option><option value="2">2</option>
              </Select>
              <div>
                <label style={{ display: 'block', fontSize: 12, color: 'var(--text-secondary)', marginBottom: 6 }}>Accent colour</label>
                <input type="color" value={form.accent_color || '#D4A843'} onChange={e => set('accent_color', e.target.value)} style={{ ...box, height: 42, padding: 4 }} />
              </div>
            </div>
            <Input label="Next term begins" type="date" value={form.next_term_begins || ''} onChange={e => set('next_term_begins', e.target.value || null)} />
            <label style={{ fontSize: 13, display: 'flex', gap: 8, alignItems: 'center' }}>
              <input type="checkbox" checked={!!form.show_position} onChange={e => set('show_position', e.target.checked)} /> Show positions by default
            </label>
            <label style={{ fontSize: 13, display: 'flex', gap: 8, alignItems: 'center' }}>
              <input type="checkbox" checked={!!form.show_class_average} onChange={e => set('show_class_average', e.target.checked)} /> Show class average
            </label>
            <label style={{ fontSize: 13, display: 'flex', gap: 8, alignItems: 'center' }}>
              <input type="checkbox" checked={!!form.hold_until_fees_cleared} onChange={e => set('hold_until_fees_cleared', e.target.checked)} /> Hold report cards until fees are cleared
            </label>
            <small style={{ color: 'var(--text-secondary)' }}>This only affects release; it never changes scores or results.</small>
            <div><Button loading={saving} type="submit">Save settings</Button></div>
          </form>

          <section className="card" style={{ minWidth: 0 }}>
            <h2 style={{ fontSize: 17, fontFamily: 'var(--font-display)', margin: '0 0 6px' }}>Positions by class</h2>
            <p style={{ fontSize: 12.5, color: 'var(--text-muted)', margin: '0 0 12px' }}>
              Classes set to “Use default” follow the school switch ({schoolDefault ? 'on' : 'off'}).
            </p>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginBottom: 10 }}>
              <label style={{ fontSize: 12, display: 'flex', gap: 6, alignItems: 'center', whiteSpace: 'nowrap' }}>
                <input type="checkbox" checked={allSelected} onChange={() => {
                  if (allSelected) setSelected(new Set())
                  else setSelected(new Set(classes.map(row => row.class_id)))
                }} /> All
              </label>
              <span style={{ fontSize: 12, color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>Set selected:</span>
              <Button size="sm" variant="secondary" loading={savingClasses} onClick={() => applyToSelected(null)} disabled={!selected.size}>Use default</Button>
              <Button size="sm" variant="secondary" loading={savingClasses} onClick={() => applyToSelected(true)} disabled={!selected.size}>Show</Button>
              <Button size="sm" variant="secondary" loading={savingClasses} onClick={() => applyToSelected(false)} disabled={!selected.size}>Hide</Button>
            </div>
            <div className="table-wrap"><table className="report-card-table" style={{ minWidth: 420 }}>
              <thead><tr>
                <th style={{ ...th, width: 44, minWidth: 44 }}>Select</th>
                <th style={{ ...th, minWidth: 150 }}>Class</th>
                <th style={{ ...th, minWidth: 150 }}>Positions</th>
                <th style={{ ...th, minWidth: 110 }}>Effective</th>
              </tr></thead>
              <tbody>{classes.map(row => (
                <tr key={row.class_id}>
                  <td style={td}>
                    <input type="checkbox" checked={selected.has(row.class_id)} onChange={() => toggleSelected(row.class_id)} aria-label={`Select ${row.class_name}`} />
                  </td>
                  <td style={td}>{row.class_name}</td>
                  <td style={td}>
                    <select
                      value={row.show_position === null || row.show_position === undefined ? 'default' : (row.show_position ? 'show' : 'hide')}
                      onChange={async e => {
                        const value = e.target.value === 'default' ? null : e.target.value === 'show'
                        try {
                          await api.put('/report-cards/settings/classes', {
                            updates: [{ class_id: row.class_id, show_position: value }],
                          })
                          toast.success('Class positions updated.')
                          await load()
                        } catch (err) { toast.error(friendlyError(err)) }
                      }}
                      style={{ ...box, padding: '6px 8px' }}
                    >
                      <option value="default">Use default</option>
                      <option value="show">Show</option>
                      <option value="hide">Hide</option>
                    </select>
                  </td>
                  <td style={{ ...td, ...{ whiteSpace: 'nowrap' } }}>{row.effective ? 'On' : 'Off'}</td>
                </tr>
              ))}</tbody>
            </table></div>
            {!classes.length && <p style={{ fontSize: 13, color: 'var(--text-muted)' }}>No classes have been set up yet.</p>}
            <small style={{ display: 'block', marginTop: 10, color: 'var(--text-muted)' }}>
              Changing a class setting does not alter cards already approved; approved cards are frozen.
            </small>
          </section>
        </div>
      )}
    </div>
  )
}
