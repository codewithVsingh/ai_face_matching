import { useCallback, useEffect, useRef } from 'react'
import type { ReactNode } from 'react'

export type LightboxItem = { id: string; src: string; alt: string }

type Props = {
  items: LightboxItem[]
  index: number | null
  onIndexChange: (i: number) => void
  onClose: () => void
  /** extra controls for the current photo (favourite, download, hide, ...) */
  actions?: (item: LightboxItem, index: number) => ReactNode
}

/** Full-screen photo viewer on a native <dialog> (focus trap + Esc for free). Arrow keys and swipe navigate. */
export function Lightbox({ items, index, onIndexChange, onClose, actions }: Props) {
  const ref = useRef<HTMLDialogElement>(null)
  const touchX = useRef<number | null>(null)
  const open = index !== null && items[index] !== undefined

  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) d.showModal()
    if (!open && d.open) d.close()
  }, [open])

  const go = useCallback(
    (delta: number) => {
      if (index === null) return
      const next = index + delta
      if (next >= 0 && next < items.length) onIndexChange(next)
    },
    [index, items.length, onIndexChange],
  )

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'ArrowRight') go(1)
      if (e.key === 'ArrowLeft') go(-1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, go])

  // warm the cache for the neighbours so paging feels instant
  useEffect(() => {
    if (index === null) return
    for (const j of [index - 1, index + 1]) {
      const it = items[j]
      if (it) new Image().src = it.src
    }
  }, [index, items])

  const item = index !== null ? items[index] : undefined
  return (
    <dialog
      ref={ref}
      aria-label="Photo viewer"
      data-lightbox
      onClose={onClose}
      className="m-0 h-dvh max-h-none w-screen max-w-none bg-black/95 p-0 text-white backdrop:bg-black"
      onTouchStart={(e) => (touchX.current = e.touches[0]?.clientX ?? null)}
      onTouchEnd={(e) => {
        const start = touchX.current
        touchX.current = null
        const end = e.changedTouches[0]?.clientX
        if (start === null || end === undefined) return
        if (end - start > 60) go(-1)
        if (start - end > 60) go(1)
      }}
    >
      {item && index !== null && (
        <div className="flex h-full flex-col">
          {/* wraps on a phone: the counter stays on one line and the buttons drop to a second row instead of being clipped */}
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 px-3 py-3 sm:px-4">
            <p className="shrink-0 whitespace-nowrap text-sm text-white/80" aria-live="polite">
              {index + 1} / {items.length}
            </p>
            <div className="ml-auto flex min-w-0 flex-wrap items-center justify-end gap-2">
              {actions?.(item, index)}
              <button
                type="button"
                onClick={onClose}
                className="h-10 rounded-lg bg-white/10 px-4 text-sm font-medium hover:bg-white/20"
              >
                Close
              </button>
            </div>
          </div>
          <div className="relative flex min-h-0 flex-1 items-center justify-center px-2 pb-4">
            <img
              key={item.id}
              src={item.src}
              alt={item.alt}
              className="max-h-full max-w-full rounded object-contain"
              decoding="async"
            />
            {index > 0 && (
              <button
                type="button"
                aria-label="Previous photo"
                onClick={() => go(-1)}
                className="absolute left-2 top-1/2 hidden size-12 -translate-y-1/2 rounded-full bg-white/10 text-2xl hover:bg-white/25 sm:block"
              >
                ‹
              </button>
            )}
            {index < items.length - 1 && (
              <button
                type="button"
                aria-label="Next photo"
                onClick={() => go(1)}
                className="absolute right-2 top-1/2 hidden size-12 -translate-y-1/2 rounded-full bg-white/10 text-2xl hover:bg-white/25 sm:block"
              >
                ›
              </button>
            )}
          </div>
        </div>
      )}
    </dialog>
  )
}
