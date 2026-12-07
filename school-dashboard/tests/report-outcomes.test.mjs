// Per-student bulk workflow results: all three outcomes render with real names
// and the no-invoice notice survives the API round-trip.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'
import { normaliseBulkOutcomes, outcomeCounts } from '../src/lib/reportOutcomes.js'

const here = dirname(fileURLToPath(import.meta.url))
const page = readFileSync(resolve(here, '..', 'src/pages/ClassResults.jsx'), 'utf8')
const helper = readFileSync(resolve(here, '..', 'src/lib/friendlyError.js'), 'utf8')

const apiOutcomes = [
  { student_id: 's1', outcome: 'released', reason: 'No invoice for this term, fee status unknown', notice: 'No invoice for this term, fee status unknown', status: 'released' },
  { student_id: 's2', outcome: 'held', reason: 'Your outstanding fee balance is ₦50,000.00. This report card will stay Approved until the balance is cleared.', notice: null, status: 'approved' },
  { student_id: 's3', outcome: 'released', reason: null, notice: null, status: 'released' },
]
const students = [
  { student_id: 's1', full_name: 'Amaka Okafor' },
  { student_id: 's2', full_name: 'Bola Adeyemi' },
  { student_id: 's3', full_name: 'Chidi Nwosu' },
]

test('all three release outcomes are preserved for rendering', () => {
  const outcomes = normaliseBulkOutcomes(apiOutcomes, students)
  assert.deepEqual(outcomeCounts(outcomes), { released: 2, held: 1, error: 0, done: 0 })
  assert.equal(outcomes[0].full_name, 'Amaka Okafor')
  assert.equal(outcomes[0].reason, 'No invoice for this term, fee status unknown')
  assert.equal(outcomes[1].outcome, 'held')
  assert.ok(outcomes[1].reason.includes('50,000.00'))
  assert.equal(outcomes[2].full_name, 'Chidi Nwosu')
  assert.ok(outcomes.every(row => row.student_id))
})

test('non-array API data produces no outcomes', () => {
  assert.deepEqual(normaliseBulkOutcomes(undefined, students), [])
  assert.deepEqual(normaliseBulkOutcomes({ data: apiOutcomes }, students), [])
})

test('Class Results renders outcomes and logs the API error body', () => {
  assert.ok(page.includes('normaliseBulkOutcomes'))
  assert.ok(page.includes('outcomeCounts'))
  assert.ok(page.includes('Released:'))
  assert.ok(page.includes('Held:'))
  assert.ok(page.includes('friendlyError(o.reason)'))
  assert.ok(page.includes('console.log('))
  assert.ok(helper.includes('body?.detail ?? body?.message'))
  assert.ok(helper.includes("console.log('friendlyError: API error response'"))
})
