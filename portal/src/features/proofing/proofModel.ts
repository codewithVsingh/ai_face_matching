import type { ProofDisplayState, ProofLock } from '../../api/types'

export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

export const STATE_LABEL: Record<ProofDisplayState, string> = {
  not_opened: 'Not opened',
  in_progress: 'In progress',
  reopened: 'Reopened',
  submitted: 'Submitted',
  approved: 'Approved',
}
export const STATE_TONE: Record<ProofDisplayState, 'neutral' | 'good' | 'warn' | 'bad' | 'accent'> = {
  not_opened: 'neutral',
  in_progress: 'accent',
  reopened: 'warn',
  submitted: 'good',
  approved: 'good',
}

/** What a client may not do right now, in one plain sentence (the server's own wording for the same cases). */
export function lockText(lock: ProofLock): string | null {
  if (lock === 'submitted') return 'You have submitted your selection. The studio can reopen it if you need changes.'
  if (lock === 'approved') return 'Your selection has been approved by the studio.'
  if (lock === 'deadline_passed') return 'The selection deadline has passed. Ask the studio if you need more time.'
  return null
}

/**
 * "186 / 250 selected" with what is still needed, from the studio's minimum and maximum.
 * The figure counts towards the minimum until it is met, then towards the maximum ("4 / 5"), never "5 / 3".
 */
export function selectionLine(selected: number, min: number | null, max: number | null): { main: string; sub: string; done: boolean } {
  const target = min && selected < min ? min : (max ?? min)
  const main = target ? `${selected} / ${target} selected` : `${selected} selected`
  if (min) {
    const left = Math.max(min - selected, 0)
    if (left > 0) return { main, sub: `${left} more ${left === 1 ? 'selection' : 'selections'} required`, done: false }
    if (max && selected >= max) return { main, sub: `Maximum reached (${max})`, done: true }
    return { main, sub: max ? `Ready to submit (up to ${max})` : 'Ready to submit', done: true }
  }
  if (max) return { main, sub: selected >= max ? `Maximum reached (${max})` : `Up to ${max} can be selected`, done: selected > 0 }
  return { main, sub: selected > 0 ? 'Ready to submit' : 'Select the photos you want', done: selected > 0 }
}

/** `datetime-local` wants local "YYYY-MM-DDTHH:mm"; the API wants an ISO time with a zone. */
export function toLocalInput(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}
export const fromLocalInput = (v: string): string | null => (v ? new Date(v).toISOString() : null)

/** "3 days left", "5 hours left", "closed" */
export function timeLeft(iso: string | null | undefined, now = Date.now()): string | null {
  if (!iso) return null
  const ms = new Date(iso).getTime() - now
  if (ms <= 0) return 'closed'
  const h = Math.floor(ms / 3_600_000)
  if (h >= 48) return `${Math.floor(h / 24)} days left`
  if (h >= 1) return `${h} ${h === 1 ? 'hour' : 'hours'} left`
  const m = Math.max(1, Math.floor(ms / 60_000))
  return `${m} ${m === 1 ? 'minute' : 'minutes'} left`
}
