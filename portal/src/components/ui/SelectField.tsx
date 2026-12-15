import {
  Children,
  Fragment,
  isValidElement,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from 'react'
import type { ReactNode, SelectHTMLAttributes } from 'react'
import { cn } from '../../lib/format'
import { Icon } from './Icon'

type Props = Omit<SelectHTMLAttributes<HTMLSelectElement>, 'multiple' | 'size'> & {
  label: string
  /** keep the label for screen readers only (e.g. inside a table row) */
  hideLabel?: boolean
  hint?: ReactNode
  error?: string | null
}
type Option = { value: string; text: string; disabled: boolean; hidden: boolean; group?: string }

function textOf(node: ReactNode): string {
  return Children.toArray(node)
    .map((child) =>
      isValidElement<{ children?: ReactNode }>(child) ? textOf(child.props.children) : String(child),
    )
    .join('')
}
function readOptions(children: ReactNode, group?: string, groupDisabled = false): Option[] {
  return Children.toArray(children).flatMap((child) => {
    if (
      !isValidElement<{
        children?: ReactNode
        value?: string | number
        label?: string
        disabled?: boolean
        hidden?: boolean
      }>(child)
    )
      return []
    if (child.type === Fragment) return readOptions(child.props.children, group, groupDisabled)
    if (child.type === 'optgroup')
      return readOptions(child.props.children, child.props.label, !!child.props.disabled)
    if (child.type !== 'option') return []
    const text = child.props.label ?? textOf(child.props.children)
    return [
      {
        value: String(child.props.value ?? text),
        text,
        disabled: groupDisabled || !!child.props.disabled,
        hidden: !!child.props.hidden,
        group,
      },
    ]
  })
}

/** Select-only ARIA combobox. The native select is hidden and used only for form/change semantics.
 * Popover's top layer prevents clipping inside scroll panels and native modal dialogs.
 */
export function SelectField({
  label,
  hideLabel,
  hint,
  error,
  className,
  children,
  id: providedId,
  value: suppliedValue,
  defaultValue,
  onChange,
  disabled,
  required,
  ...rest
}: Props) {
  const generatedId = useId()
  const id = providedId ?? generatedId
  const options = readOptions(children)
  const [internalValue, setInternalValue] = useState(
    String(defaultValue ?? options.find((o) => !o.disabled)?.value ?? ''),
  )
  const value = String(suppliedValue ?? internalValue)
  const selected = options.find((o) => o.value === value)
  const enabled = options.flatMap((o, i) => (!o.disabled && !o.hidden ? [i] : []))
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)
  const [invalid, setInvalid] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const native = useRef<HTMLSelectElement>(null)
  const popup = useRef<HTMLDivElement>(null)
  const search = useRef({ text: '', at: 0 })
  const [placement, setPlacement] = useState({ left: 0, top: 0, width: 200, maxHeight: 300, above: false })
  const describedBy =
    [hint ? `${id}-hint` : '', error || invalid ? `${id}-err` : ''].filter(Boolean).join(' ') || undefined
  const show = () => {
    if (disabled || !enabled.length) return
    const index = options.findIndex((o) => o.value === value && !o.disabled && !o.hidden)
    setActive(index >= 0 ? index : enabled[0])
    search.current = { text: '', at: 0 }
    setOpen(true)
  }
  const choose = (index: number) => {
    const option = options[index]
    if (!option || option.disabled || option.hidden || disabled) return
    if (native.current) {
      native.current.value = option.value
      native.current.dispatchEvent(new Event('change', { bubbles: true }))
    }
    setInvalid(false)
    setOpen(false)
    trigger.current?.focus()
  }

  useLayoutEffect(() => {
    if (!open) return
    const element = popup.current
    const position = (event?: Event) => {
      if (event?.target instanceof Node && popup.current?.contains(event.target)) return
      const rect = trigger.current?.getBoundingClientRect()
      if (!rect) return
      const below = window.innerHeight - rect.bottom - 16
      const above = rect.top - 16
      const up = below < 180 && above > below
      const width = Math.min(Math.max(rect.width, 180), window.innerWidth - 24)
      setPlacement({
        left: Math.max(12, Math.min(rect.left, window.innerWidth - width - 12)),
        top: up ? rect.top - 7 : rect.bottom + 7,
        width,
        maxHeight: Math.max(80, Math.min(320, up ? above : below)),
        above: up,
      })
    }
    position()
    element?.showPopover?.()
    window.addEventListener('resize', position)
    window.addEventListener('scroll', position, true)
    const dismiss = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', dismiss)
    return () => {
      window.removeEventListener('resize', position)
      window.removeEventListener('scroll', position, true)
      document.removeEventListener('pointerdown', dismiss)
      try {
        element?.hidePopover?.()
      } catch {
        /* element may already be disconnected */
      }
    }
  }, [open])
  useLayoutEffect(() => {
    if (open && active >= 0)
      document.getElementById(`${id}-option-${active}`)?.scrollIntoView?.({ block: 'nearest' })
  }, [open, active, id])
  if (disabled && open) setOpen(false)

  return (
    <div ref={root} className={cn('modern-select', className)}>
      <label id={`${id}-label`} htmlFor={id} className={cn('text-sm font-medium', hideLabel ? 'sr-only' : 'mb-1.5 block')}>
        {label}
      </label>
      <select
        {...rest}
        hidden
        aria-hidden="true"
        tabIndex={-1}
        ref={native}
        value={value}
        disabled={disabled}
        required={required}
        onChange={(e) => {
          if (suppliedValue === undefined) setInternalValue(e.target.value)
          onChange?.(e)
        }}
        onInvalid={(e) => {
          e.preventDefault()
          setInvalid(true)
          trigger.current?.focus()
          show()
        }}
      >
        {children}
      </select>
      <button
        ref={trigger}
        id={id}
        type="button"
        role="combobox"
        disabled={disabled}
        className="form-control modern-select-trigger"
        aria-labelledby={`${id}-label`}
        aria-describedby={describedBy}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? `${id}-listbox` : undefined}
        aria-activedescendant={open && active >= 0 ? `${id}-option-${active}` : undefined}
        aria-invalid={!!error || invalid || undefined}
        aria-required={required || undefined}
        data-value={value}
        onClick={() => (open ? setOpen(false) : show())}
        onBlur={(e) => {
          if (!root.current?.contains(e.relatedTarget as Node)) setOpen(false)
        }}
        onKeyDown={(e) => {
          if (e.key === 'Escape' && open) {
            e.preventDefault()
            e.stopPropagation()
            setOpen(false)
            return
          }
          if (e.key === 'Tab') {
            setOpen(false)
            return
          }
          if (['Enter', ' '].includes(e.key)) {
            e.preventDefault()
            if (open) choose(active)
            else show()
            return
          }
          if (['ArrowDown', 'ArrowUp', 'Home', 'End', 'PageDown', 'PageUp'].includes(e.key)) {
            e.preventDefault()
            if (!open) {
              show()
              if (e.key === 'Home') setActive(enabled[0] ?? -1)
              if (e.key === 'End') setActive(enabled.at(-1) ?? -1)
              return
            }
            const current = Math.max(0, enabled.indexOf(active))
            const step = e.key.includes('Up') ? -1 : 1
            const index =
              e.key === 'Home'
                ? 0
                : e.key === 'End'
                  ? enabled.length - 1
                  : Math.max(
                      0,
                      Math.min(enabled.length - 1, current + step * (e.key.startsWith('Page') ? 5 : 1)),
                    )
            setActive(enabled[index] ?? -1)
            return
          }
          if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
            e.preventDefault()
            if (!open) show()
            const now = Date.now(),
              typed = now - search.current.at > 700 ? e.key : search.current.text + e.key
            search.current = { text: typed, at: now }
            const prefix = [...typed].every((c) => c.toLowerCase() === typed[0].toLowerCase())
              ? typed[0]
              : typed
            const after = enabled.filter((i) => i > active).concat(enabled.filter((i) => i <= active))
            const match = after.find((i) =>
              options[i].text.trim().toLocaleLowerCase().startsWith(prefix.toLocaleLowerCase()),
            )
            if (match !== undefined) setActive(match)
          }
        }}
      >
        <span className="modern-select-value">{selected?.text ?? 'Select an option'}</span>
        <Icon name="chevron" />
      </button>
      {open && (
        <div
          ref={popup}
          popover={
            typeof HTMLElement !== 'undefined' && 'showPopover' in HTMLElement.prototype
              ? 'manual'
              : undefined
          }
          id={`${id}-listbox`}
          role="listbox"
          aria-labelledby={`${id}-label`}
          className="modern-select-popover"
          style={{
            left: placement.left,
            top: placement.top,
            width: placement.width,
            maxHeight: placement.maxHeight,
            transform: placement.above ? 'translateY(-100%)' : undefined,
          }}
        >
          {options.map((option, index) =>
            option.hidden ? null : (
              <div key={`${option.value}-${index}`}>
                {option.group && option.group !== options[index - 1]?.group && (
                  <div className="modern-select-group" role="presentation">
                    {option.group}
                  </div>
                )}
                <div
                  id={`${id}-option-${index}`}
                  role="option"
                  aria-selected={option.value === value}
                  aria-disabled={option.disabled || undefined}
                  className={cn(
                    'modern-select-option',
                    active === index && 'is-highlighted',
                    option.value === value && 'is-selected',
                  )}
                  onPointerMove={() => {
                    if (!option.disabled) setActive(index)
                  }}
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => choose(index)}
                >
                  <span>{option.text}</span>
                  {option.value === value && <Icon name="check" />}
                </div>
              </div>
            ),
          )}
        </div>
      )}
      {hint && (
        <p id={`${id}-hint`} className="mt-1.5 text-sm text-muted">
          {hint}
        </p>
      )}
      {(error || invalid) && (
        <p id={`${id}-err`} role="alert" className="mt-1.5 text-sm text-rose-700">
          {error || 'Choose an option.'}
        </p>
      )}
    </div>
  )
}
