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

const reportPages = [
  'ReportCardsSetup', 'GradeScale', 'ReportSettings', 'ReportRemarks',
  'ClassResults', 'ScoreEntry', 'Modules',
]

test('report-card grids use auto-fit 480px cards and safe narrow-screen minimums', () => {
  const setup = read('src/pages/ReportCardsSetup.jsx')
  assert.ok(setup.includes('repeat(auto-fit, minmax(min(100%, 480px), 1fr))'))
  assert.ok((setup.match(/<SectionCard wide /g) || []).length >= 3,
    'tables with five or more columns must span the full row')
  for (const page of reportPages) {
    const source = read(`src/pages/${page}.jsx`)
    assert.doesNotMatch(source, /minmax\(1\d\dpx,1fr\)/, `${page} has a grid that can overflow`)
  }
})

test('cards are not clipping containers and tables wrap at word boundaries', () => {
  const css = read('src/index.css')
  assert.match(css, /\.card\s*\{[^}]*overflow:\s*visible/)
  assert.match(css, /\.report-card-table :where\(th, td, span, strong\)\s*\{\s*overflow-wrap:\s*normal;\s*word-break:\s*normal/)
  assert.match(css, /\.report-card-table \.nowrap-cell\s*\{\s*white-space:\s*nowrap/)
  assert.match(css, /\.table-wrap\s*\{[^}]*overflow-x:\s*auto/)
  const setup = read('src/pages/ReportCardsSetup.jsx')
  assert.ok(!setup.includes("overflow: 'hidden'"))
  assert.ok(setup.includes('wordBreak: \'normal\''))
  assert.ok(setup.includes('whiteSpace: \'nowrap\''))
  for (const page of ['ReportCardsSetup', 'GradeScale', 'ReportRemarks', 'ClassResults', 'ScoreEntry']) {
    const source = read(`src/pages/${page}.jsx`)
    assert.ok(source.includes('report-card-table'), `${page} table lacks the shared class`)
  }
})

test('row actions are one fixed-width, never-wrapping cell on every report table', () => {
  const css = read('src/index.css')
  assert.match(css, /\.report-card-table \.row-actions\s*\{[^}]*flex-wrap:\s*nowrap;[^}]*white-space:\s*nowrap;[^}]*122px/)
  assert.match(css, /\.report-card-table \.actions-cell\s*\{\s*width:\s*130px/)
  const ui = read('src/components/ui/index.jsx')
  assert.ok(ui.includes("whiteSpace: 'nowrap', flexShrink: 0"))
  const setup = read('src/pages/ReportCardsSetup.jsx')
  assert.equal((setup.match(/className="row-actions"/g) || []).length, 1,
    'one shared action renderer for all setup tables')
  assert.ok((setup.match(/\{actions\('/g) || []).length >= 5)
  const results = read('src/pages/ClassResults.jsx')
  assert.ok(results.includes('className="card-actions-row"'))
  assert.ok(!results.includes("position: 'absolute'"))
})

test('Report Settings exposes per-class positions with a bulk action and frozen-card note', () => {
  const page = read('src/pages/ReportSettings.jsx')
  assert.ok(page.includes('Show positions by default'))
  assert.ok(page.includes('Positions by class'))
  assert.ok(page.includes('Use default'))
  assert.ok(page.includes('Set selected:'))
  assert.ok(page.includes('Cards already approved are frozen'))
  assert.ok(page.includes("'/report-cards/settings/classes'"))
})

test('Report Settings keeps unsaved values live and refreshes summaries after updates', () => {
  const page = read('src/pages/ReportSettings.jsx')
  assert.ok(page.includes('const [summaryRevision, setSummaryRevision] = useState(0)'))
  assert.ok(page.includes('}, [summaryClassId, summaryRevision])'))
  assert.ok((page.match(/setSummaryRevision\(current => current \+ 1\)/g) || []).length >= 3,
    'saving defaults, bulk overrides and row overrides should refresh the summary')
  assert.ok(page.includes('template_key: form.template_key'))
  assert.ok(page.includes('school_motto: form.school_motto'))
  assert.ok(page.includes('effective: row.show_position === null || row.show_position === undefined'))
  assert.ok(page.includes("responseType: 'blob'"))
  assert.ok(page.includes('/report-cards/preview/sample?class_id='))
  assert.ok(page.includes('The PDF uses saved settings, with the selected template applied.'))
})

test('Class Results shows server-effective settings, admin navigation and frozen-card note', () => {
  const page = read('src/pages/ClassResults.jsx')
  assert.ok(page.includes('statusInfo?.settings_in_effect'))
  assert.ok(page.includes('Settings in effect:'))
  assert.ok(page.includes('settingsInEffect.show_position ? \'on\' : \'off\''))
  assert.ok(page.includes('settingsInEffect.grade_scale_name'))
  assert.ok(page.includes('Change settings'))
  assert.ok(page.includes('Cards are frozen when approved; later setting changes do not affect approved cards.'))
})

test('phone widths compress report tables rather than clipping buttons', () => {
  const css = read('src/index.css')
  const phoneRules = css.slice(css.indexOf('@media (max-width: 639px)'))
  assert.ok(phoneRules.includes('.table-wrap:has(.report-card-table:not(.report-card-table-wide)) { overflow-x: visible; }'))
  assert.ok(phoneRules.includes('.table-wrap:has(.report-card-table-wide) { overflow-x: auto; }'))
  assert.ok(phoneRules.includes('.report-card-table:not(.report-card-table-wide) { min-width: 0 !important; table-layout: fixed; }'))
  assert.ok(phoneRules.includes('max-width: 100px !important; flex-wrap: wrap; }'))
})

test('wide report-card tables use internal scrolling instead of forcing cramped phone columns', () => {
  for (const page of ['ReportCardsSetup', 'GradeScale', 'ReportRemarks', 'ClassResults', 'ScoreEntry', 'ReportSettings']) {
    const source = read(`src/pages/${page}.jsx`)
    assert.ok(source.includes('report-card-table-wide'), `${page} needs the wide-table fallback where columns are not compressible`)
  }
})
