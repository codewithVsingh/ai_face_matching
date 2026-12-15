import { useEffect, useId, useRef } from 'react'
import type { ReactNode } from 'react'
import { cn } from '../../lib/format'
import { Icon } from './Icon'

type Props = {
  open: boolean
  onClose: () => void
  title: string
  children: ReactNode
  footer?: ReactNode
  size?: 'sm' | 'md' | 'lg' | 'xl'
  /** hide the visible title (still read by screen readers) */
  hideTitle?: boolean
}

/** Native <dialog>: the browser traps focus, handles Esc, and restores focus on close. */
export function Dialog({ open, onClose, title, children, footer, size = 'md', hideTitle }: Props) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()

  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) d.showModal()
    if (!open && d.open) d.close()
  }, [open])

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onClose={onClose}
      onClick={(e) => {
        if (e.target === ref.current) onClose() // click on the backdrop
      }}
      className={cn(
        'm-auto w-[calc(100%-2rem)] rounded-2xl bg-surface p-0 text-ink shadow-2xl backdrop:backdrop-blur-[2px]',
        size === 'sm' && 'max-w-sm',
        size === 'md' && 'max-w-lg',
        size === 'lg' && 'max-w-2xl',
        size === 'xl' && 'max-w-5xl',
      )}
    >
      {open && (
        <div className="flex max-h-[85dvh] flex-col">
          <div className={cn('dialog-heading px-6 pt-5', hideTitle && 'sr-only')}>
            <h2 id={titleId} className="font-display text-xl font-semibold">
              {title}
            </h2>
            {!hideTitle && (
              <button type="button" aria-label="Close dialog" className="dialog-close" onClick={onClose}>
                <Icon name="close" />
              </button>
            )}
          </div>
          <div className="overflow-y-auto px-6 py-4">{children}</div>
          {footer && (
            <div className="flex flex-wrap justify-end gap-2 border-t border-line px-6 py-4">{footer}</div>
          )}
        </div>
      )}
    </dialog>
  )
}
