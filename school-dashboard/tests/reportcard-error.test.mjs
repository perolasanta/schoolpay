// Static guards for the Class Results crash found on staging:
// ReferenceError: handleKey is not defined (Modal cleanup on unmount),
// plus defensive rendering of the workflow status response.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '..')
const read = (p) => readFileSync(resolve(root, p), 'utf8')

test('Modal cleanup does not reference an out-of-scope handleKey', () => {
  const ui = read('src/components/ui/index.jsx')
  // handleKey belongs to the Escape effect only; the scroll-lock cleanup
  // must not reference it (that was the staging ReferenceError).
  assert.equal((ui.match(/handleKey/g) || []).length, 3)
  assert.ok(!ui.includes("removeEventListener('keydown', handleKey)\n      body.style.overflow"))
})

test('report-card routes are wrapped in a friendly error boundary', () => {
  const app = read('src/App.jsx')
  const boundary = read('src/components/ReportCardErrorBoundary.jsx')
  assert.ok(boundary.includes('componentDidCatch'))
  assert.ok(boundary.includes('console.error'))
  assert.ok(boundary.includes('Reload page'))
  const wrapped = (app.match(/ReportCardErrorBoundary>/g) || []).length
  assert.ok(wrapped >= 12, `expected 6 wrapped routes, got ${wrapped / 2}`)
})

test('Class Results tolerates missing workflow status fields', () => {
  const page = read('src/pages/ClassResults.jsx')
  assert.ok(page.includes("statusInfo?.next_action || null"))
  assert.ok(page.includes("Array.isArray(statusInfo.flow)"))
  assert.ok(page.includes("statusInfo.counts?.held"))
  assert.ok(page.includes("next.student_ids || []"))
  assert.ok(page.includes("Array.isArray(next.skipped)"))
})
