import { useEffect, useRef } from 'react'
import { cn } from '../../lib/format'

export type MenuEntry = { label: string; onSelect: () => void; danger?: boolean; disabled?: boolean; separatorBefore?: boolean }

/** A right-click (or Shift+F10 / menu-key) menu at a point. Arrow keys move, Enter picks, Esc and outside clicks close. */
export function ContextMenu({ at, items, label, onClose }: { at: { x: number; y: number }; items: MenuEntry[]; label: string; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    ref.current?.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus()
    const outside = (e: PointerEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onClose()
    }
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', key)
    window.addEventListener('scroll', onClose, true)
    window.addEventListener('resize', onClose)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('keydown', key)
      window.removeEventListener('scroll', onClose, true)
      window.removeEventListener('resize', onClose)
    }
  }, [onClose])
  const move = (dir: 1 | -1) => {
    const btns = [...(ref.current?.querySelectorAll<HTMLButtonElement>('button:not(:disabled)') ?? [])]
    const i = btns.indexOf(document.activeElement as HTMLButtonElement)
    btns[(i + dir + btns.length) % btns.length]?.focus()
  }
  // keep it on screen
  const left = Math.min(at.x, window.innerWidth - 220)
  const top = Math.min(at.y, window.innerHeight - 40 - items.length * 38)
  return (
    <div
      ref={ref}
      role="menu"
      aria-label={label}
      style={{ left: Math.max(8, left), top: Math.max(8, top) }}
      className="fixed z-50 min-w-52 rounded-xl border border-line-strong bg-surface p-1 shadow-xl"
      onKeyDown={(e) => {
        if (e.key === 'ArrowDown') (e.preventDefault(), move(1))
        if (e.key === 'ArrowUp') (e.preventDefault(), move(-1))
      }}
    >
      {items.map((it) => (
        <div key={it.label}>
          {it.separatorBefore && <hr className="my-1 border-line" />}
          <button
            type="button"
            role="menuitem"
            disabled={it.disabled}
            onClick={() => {
              onClose()
              it.onSelect()
            }}
            className={cn(
              'block w-full rounded-lg px-3 py-2 text-left text-sm hover:bg-ink/5 focus-visible:bg-ink/5 disabled:text-muted',
              it.danger && 'text-rose-700',
            )}
          >
            {it.label}
          </button>
        </div>
      ))}
    </div>
  )
}
