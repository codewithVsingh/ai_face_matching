import { useEffect, useRef, useState } from 'react'
import type { GuestProofMark, GuestProofMarkInput, ProofChoice } from '../../api/types'
import { cn } from '../../lib/format'
import { toggledChoice } from './guestHooks'

export type ProofApi = {
  markOf: (assetId: string) => GuestProofMark | undefined
  /** true once submitted / approved / past the deadline: the controls stay visible but cannot change anything */
  locked: boolean
  onMark: (assetId: string, patch: GuestProofMarkInput) => void
}

const CHOICES: { id: ProofChoice; label: string; short: string; glyph: string; key: string }[] = [
  { id: 'selected', label: 'Select', short: 'Select', glyph: '✓', key: 'S' },
  { id: 'maybe', label: 'Maybe', short: 'Maybe', glyph: '?', key: 'M' },
  { id: 'rejected', label: 'Reject', short: 'Reject', glyph: '✕', key: 'X' },
]

/** The four buttons under a photo (tile or viewer). A pressed button says what the photo currently is. */
export function ProofButtons({ assetId, label, proof, className, withText, heart = 'inline' }: { assetId: string; label: string; proof: ProofApi; className?: string; withText?: boolean; heart?: 'inline' | 'none' }) {
  const mark = proof.markOf(assetId)
  return (
    <div role="group" aria-label={`Your choice for ${label}`} className={cn('proof-actions', className)} data-cols={heart === 'none' ? 3 : 4}>
      {CHOICES.map((c) => (
        <button
          key={c.id}
          type="button"
          data-choice={c.id}
          aria-pressed={mark?.choice === c.id}
          aria-label={`${c.label} ${label}`}
          disabled={proof.locked}
          onClick={() => proof.onMark(assetId, { choice: toggledChoice(mark, c.id) })}
        >
          <span aria-hidden="true">{c.glyph}</span>
          {withText && <span className="proof-btn-text">{c.short}</span>}
        </button>
      ))}
      {heart === 'inline' && <ProofHeart assetId={assetId} label={label} proof={proof} withText={withText} />}
    </div>
  )
}

/** The favourite heart. On a tile it sits on the photo (so the three choices keep room for a 44px thumb target). */
export function ProofHeart({ assetId, label, proof, withText, overlay }: { assetId: string; label: string; proof: ProofApi; withText?: boolean; overlay?: boolean }) {
  const mark = proof.markOf(assetId)
  return (
    <button
      type="button"
      data-choice="favorite"
      className={overlay ? 'proof-heart' : undefined}
      aria-pressed={!!mark?.favorite}
      aria-label={`${mark?.favorite ? 'Remove from favourites:' : 'Favourite'} ${label}`}
      disabled={proof.locked}
      onClick={() => proof.onMark(assetId, { favorite: !mark?.favorite })}
    >
      <span aria-hidden="true">{mark?.favorite ? '♥' : '♡'}</span>
      {withText && <span className="proof-btn-text">Favourite</span>}
    </button>
  )
}

/** A note for the photographer about one photo: plain text, saved when the box loses focus. */
export function ProofNote({ assetId, proof }: { assetId: string; proof: ProofApi }) {
  const saved = proof.markOf(assetId)?.note ?? ''
  // what is being typed (null = nothing yet: show what is saved). The parent keys this box by photo.
  const [draft, setDraft] = useState<string | null>(null)
  const text = draft ?? saved
  const latest = useRef({ draft, saved, onMark: proof.onMark })
  useEffect(() => {
    latest.current = { draft, saved, onMark: proof.onMark }
  })
  const commit = () => {
    if (draft !== null && draft.trim() !== saved.trim()) proof.onMark(assetId, { note: draft.trim() })
    setDraft(null)
  }
  // closing the viewer while the box has focus must not lose what was typed
  useEffect(
    () => () => {
      const { draft: d, saved: s, onMark } = latest.current
      if (d !== null && d.trim() !== s.trim()) onMark(assetId, { note: d.trim() })
    },
    [assetId],
  )
  return (
    <label className="proof-note">
      <span className="text-sm text-white/80">Note for the photographer (optional)</span>
      <textarea
        value={text}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        maxLength={500}
        rows={2}
        readOnly={proof.locked}
        placeholder={proof.locked ? 'No note' : 'For example: please brighten, remove the pole'}
      />
    </label>
  )
}

/** Everything the viewer adds for a proofing: the choice buttons, the note, and the shortcuts. */
export function ProofViewerBar({ assetId, proof }: { assetId: string; proof: ProofApi }) {
  return (
    <div className="proof-viewer-bar">
      <ProofButtons assetId={assetId} label="this photo" proof={proof} withText />
      <ProofNote key={assetId} assetId={assetId} proof={proof} />
      {!proof.locked && (
        <p className="text-xs text-white/70">
          Keys: <kbd>S</kbd> select · <kbd>M</kbd> maybe · <kbd>X</kbd> reject · <kbd>F</kbd> favourite · arrows to move
        </p>
      )}
    </div>
  )
}
