// Static checks for the viewport/scrolling layout contract.
// React render tests need a DOM testing library which is not a dependency of
// this app, so these assertions guard the source-level layout guarantees.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, resolve } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '..')
const read = (p) => readFileSync(resolve(root, p), 'utf8')

test('root is a flex column so a staging banner cannot clip the shell', () => {
  const css = read('src/index.css')
  assert.match(css, /#root\s*\{[^}]*display:\s*flex[^}]*flex-direction:\s*column/)
  assert.match(css, /#root\s*\{[^}]*min-height:\s*100dvh/)
  assert.match(css, /\.app-shell\s*\{[^}]*flex:\s*1 1 auto[^}]*min-height:\s*0/)
  assert.doesNotMatch(css, /\.app-shell\s*\{[^}]*height:\s*100vh\s*!important[^}]*\}/)
})

test('main area is the only scrolling region', () => {
  const jsx = read('src/components/layout/AppLayout.jsx')
  assert.ok(jsx.includes('app-main-content'))
  assert.ok(jsx.includes("overflowY: 'auto'"))
  assert.ok(jsx.includes('minHeight: 0'))
  const css = read('src/index.css')
  assert.match(css, /\.app-main-column\s*\{\s*min-height:\s*0/)
  assert.match(css, /\.app-main-content\s*\{\s*min-height:\s*0/)
})

test('sidebar auto-expands the current group and Report Cards for teachers', () => {
  const jsx = read('src/components/layout/AppLayout.jsx')
  assert.ok(jsx.includes('ITEM_REGISTRY[id]?.to === location.pathname'))
  assert.ok(jsx.includes("user?.role === 'teacher' ? 'Report Cards' : null"))
  assert.ok(jsx.includes('setOpenGroups(prev =>'))
})

test('shared Modal keeps header and footer visible and scrolls only the body', () => {
  const ui = read('src/components/ui/index.jsx')
  assert.match(ui, /export function Modal\(\{[^}]*footer[^}]*dismissible/)
  assert.match(ui, /maxHeight:\s*'90vh'/)
  assert.match(ui, /responsive-modal-body[^}]*overflowY:\s*'auto'[^}]*minHeight:\s*0/)
  assert.ok(ui.includes('responsive-modal-footer'))
})
