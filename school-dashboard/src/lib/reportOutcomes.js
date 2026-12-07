// src/lib/reportOutcomes.js
// Pure helpers for the per-student results returned by bulk workflow actions.
// Kept JS (not JSX) so node --test can exercise the rendering data directly.

export const NO_INVOICE_NOTICE = 'No invoice for this term, fee status unknown'

export function normaliseBulkOutcomes(data, students = []) {
  if (!Array.isArray(data)) return []
  const names = new Map(
    (Array.isArray(students) ? students : []).map(row => [String(row.student_id), row.full_name]),
  )
  return data.map((row, index) => {
    const studentId = String(row?.student_id ?? index)
    const notice = row?.notice || null
    const reason = row?.reason || notice || null
    const outcome = row?.outcome || (row?.status === 'released' ? 'released' : 'error')
    return {
      student_id: studentId,
      full_name: names.get(studentId) || null,
      outcome,
      reason,
      notice,
    }
  })
}

export function outcomeCounts(outcomes) {
  const counts = { released: 0, held: 0, error: 0, done: 0 }
  for (const outcome of Array.isArray(outcomes) ? outcomes : []) {
    const key = Object.hasOwn(counts, outcome.outcome) ? outcome.outcome : 'error'
    counts[key] += 1
  }
  return counts
}
