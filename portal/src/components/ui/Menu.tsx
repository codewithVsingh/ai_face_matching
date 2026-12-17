import { useEffect, useId, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { cn } from '../../lib/format'

type Props = {
  /** accessible name of the trigger button */
  label: string
  trigger: ReactNode
  children: (api: { close: () => void }) => ReactNode
  align?: 'start' | 'end'
  className?: string
  triggerClassName?: string
  panelClassName?: string
  /** called when the panel opens (e.g. to refresh a list) */
  onOpen?: () => void
  disabled?: boolean
}

/** A small popover menu: button + panel. Closes on outside click, Escape and when an item is chosen. */
export function Menu({ label, trigger, children, align = 'start', className, triggerClassName, panelClassName, onOpen, disabled }: Props) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const id = useId()
  useEffect(() => {
    if (!open) return
    const outside = (e: PointerEvent) => {
      if (root.current && !root.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', outside)
    return () => document.removeEventListener('pointerdown', outside)
  }, [open])
  return (
    <div
      ref={root}
      className={cn('ui-menu', className)}
      onKeyDown={(e) => {
        if (e.key === 'Escape' && open) {
          setOpen(false)
          root.current?.querySelector<HTMLElement>('[data-menu-trigger]')?.focus()
        }
      }}
    >
      <button
        type="button"
        data-menu-trigger
        disabled={disabled}
        className={cn('ui-menu-trigger', triggerClassName)}
        aria-label={label}
        aria-haspopup="true"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => {
          if (!open) onOpen?.()
          setOpen(!open)
        }}
      >
        {trigger}
      </button>
      {open && (
        <div id={id} className={cn('ui-menu-panel', align === 'end' && 'is-end', panelClassName)}>
          {children({ close: () => setOpen(false) })}
        </div>
      )}
    </div>
  )
}
