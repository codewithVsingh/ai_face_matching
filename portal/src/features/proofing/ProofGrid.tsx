import { useEffect, useRef, useState } from 'react'
import type { GuestAsset } from '../../api/types'
import { GuestViewer } from '../guest/GuestViewer'
import { LAYOUT_CLASS } from '../gallery/layouts'
import { cn } from '../../lib/format'
import { ProofButtons, ProofHeart } from './ProofControls'
import type { ProofApi } from './ProofControls'

const FLAG = { selected: '✓ Selected', maybe: '? Maybe', rejected: '✕ Rejected' } as const

/** The candidate photos, each with its own choice buttons, and the full-screen viewer with the same controls. */
export function ProofGrid({
  items,
  label,
  proof,
  onNearEnd,
  title,
  slideshowSeconds,
  allowSharing,
}: {
  items: GuestAsset[]
  label: string
  proof: ProofApi
  onNearEnd?: () => void
  title: string
  slideshowSeconds?: number | null
  allowSharing?: boolean
}) {
  const [open, setOpen] = useState<number | null>(null)
  const sentinel = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const el = sentinel.current
    if (!el || !onNearEnd || typeof IntersectionObserver === 'undefined') return
    const io = new IntersectionObserver((e) => e[0]?.isIntersecting && onNearEnd(), { rootMargin: '800px' })
    io.observe(el)
    return () => io.disconnect()
  }, [onNearEnd, items.length])

  return (
    <>
      <div role="list" aria-label={label} className={cn(LAYOUT_CLASS.grid, 'proof-grid')}>
        {items.map((a, i) => {
          const mark = proof.markOf(a.id)
          const name = `photo ${i + 1}`
          return (
            <div key={a.id} role="listitem" className="proof-item" data-choice={mark?.choice ?? 'none'}>
              <div className="guest-tile">
                <button type="button" className="guest-open" onClick={() => setOpen(i)} aria-label={`Open ${name}${mark?.choice ? `, ${mark.choice}` : ''}${mark?.note ? ', has a note' : ''}`}>
                  <img src={a.thumb_url} alt="" loading="lazy" decoding="async" width={a.width ?? undefined} height={a.height ?? undefined} />
                </button>
                {mark?.choice && (
                  <span className="proof-flag" data-choice={mark.choice} aria-hidden="true">
                    {FLAG[mark.choice]}
                  </span>
                )}
                {mark?.note && (
                  <span className="proof-noted" aria-hidden="true" title="You left a note">
                    ✎
                  </span>
                )}
                <ProofHeart assetId={a.id} label={name} proof={proof} overlay />
              </div>
              <ProofButtons assetId={a.id} label={name} proof={proof} heart="none" />
            </div>
          )
        })}
      </div>
      <div ref={sentinel} aria-hidden="true" />
      <GuestViewer
        items={items}
        index={open}
        onIndexChange={setOpen}
        onClose={() => setOpen(null)}
        onNearEnd={onNearEnd}
        onFavorite={() => undefined}
        title={title}
        slideshowSeconds={slideshowSeconds}
        allowSharing={allowSharing}
        proof={proof}
      />
    </>
  )
}
