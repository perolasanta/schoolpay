// src/lib/friendlyError.js
// One place to turn an API error into a plain sentence for users.
// Machine codes stay in the console only; never shown in a toast/banner.

const GENERIC = 'Something went wrong. Please try again.'

const MESSAGES = {
  remark_locked_after_submit: 'This report card has been submitted, so remarks can no longer be edited. Ask the school admin to return it to draft.',
  remark_edit_requires_reopen: 'This report card must be reopened before remarks can be edited. Ask the school admin to reopen it.',
  report_card_locked: 'Scores and remarks cannot be edited after a report card has been submitted. Ask the school admin to return it to draft.',
  module_locked: 'Report Cards is not available for your school yet. Contact SchoolPay to enable it.',
  module_read_only: 'Report Cards is read-only for your school. Contact SchoolPay to unlock it.',
  module_unknown: 'That module is not available. Refresh the page and try again.',
  invalid_transition: 'This report card has already moved to another stage. Refresh the page.',
  concurrent_transition: 'This report card has already moved to another stage. Refresh the page.',
  grade_bands_invalid: 'The grade bands are invalid. Make sure they cover 0 to 100 with no gaps or overlaps.',
  missing_scores: 'Some students still have missing scores. Enter every score before submitting the class.',
  report_card_not_available: 'This report card link is invalid or has been revoked.',
  released_card_required: 'Only a released report card can have a parent link.',
  reason_required: 'Please enter a reason before continuing.',
  school_admin_required: 'Only a school administrator can do this.',
  class_teacher_only: 'Only the class teacher of this class may edit these remarks.',
  principal_remark_admin_only: 'Only a school administrator can edit the principal remark.',
  teacher_not_assigned: 'You are not assigned to score this subject for this class, arm and session.',
  report_card_workflow_role_denied: 'You do not have permission to change report card stages.',
}

const STATUS_MESSAGES = {
  400: 'The information you entered could not be accepted. Check it and try again.',
  401: 'Your session has expired. Please sign in again.',
  403: 'You do not have permission to do this. Contact your school administrator if you think this is wrong.',
  404: 'We could not find what you were looking for. Refresh the page and try again.',
  409: 'This change conflicts with the current state. Refresh the page and try again.',
  429: 'Too many requests. Please wait a moment and try again.',
  500: 'Something went wrong on our side. Please try again shortly.',
  502: 'The service is temporarily unavailable. Please try again shortly.',
  503: 'The service is temporarily unavailable. Please try again shortly.',
}

const CODE_RE = /^[a-z][a-z0-9_]*$/
const SNAKE_RE = /\b[a-z]+(?:_[a-z0-9]+)+\b/

function isCode(text) {
  return CODE_RE.test((text || '').trim())
}

function safeSentence(text) {
  const value = (text || '').trim()
  // Never leak a machine code or a snake_case identifier to the UI.
  if (!value || isCode(value) || SNAKE_RE.test(value)) return null
  return value
}

function fromDetail(detail, status) {
  let text = ''
  if (typeof detail === 'string') text = detail.trim()
  else if (Array.isArray(detail)) text = 'The information you entered is invalid. Check it and try again.'

  if (text) {
    const sep = text.indexOf(': ')
    if (sep > 0) {
      const code = text.slice(0, sep)
      if (isCode(code)) {
        // Curated message wins; otherwise prefer the backend's own sentence.
        if (code in MESSAGES) return MESSAGES[code]
        const sentence = safeSentence(text.slice(sep + 2))
        if (sentence) return sentence
        console.error('friendlyError: unrecognised code', code, text)
        return STATUS_MESSAGES[status] || GENERIC
      }
    }
    const sentence = safeSentence(text)
    if (sentence) return sentence
    console.error('friendlyError: unsafe detail', text)
  }

  if (typeof status === 'number') return STATUS_MESSAGES[status] || GENERIC
  return GENERIC
}

/**
 * friendlyError(error) -> a plain, user-safe sentence.
 * Accepts an axios error, a plain string, or nothing.
 */
export function friendlyError(error) {
  if (typeof error === 'string') return fromDetail(error)
  const body = error?.response?.data
  const detail = body?.detail ?? body?.message ?? error?.detail
  const status = error?.response?.status ?? error?.status
  if (error?.response) {
    // Keep the real server response in the console for diagnosis; the UI only
    // ever shows the sanitised sentence returned below.
    console.log('friendlyError: API error response', { status, data: body })
  }
  const result = fromDetail(detail, status)
  if (result === GENERIC && !detail && status === undefined) {
    console.error('friendlyError: unknown error', error)
  }
  return result
}

export default friendlyError
