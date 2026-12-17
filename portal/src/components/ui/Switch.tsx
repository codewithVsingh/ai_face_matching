import { cn } from '../../lib/format'

/** Crisp, accessible capsule toggle switch with smooth thumb slide animation. */
export function Switch({
  checked,
  onChange,
  label,
  statusText,
  disabled,
  className,
}: {
  checked: boolean
  onChange: (next: boolean) => void
  label: string
  statusText?: string
  disabled?: boolean
  className?: string
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        'group inline-flex shrink-0 cursor-pointer items-center gap-2.5 rounded-lg py-0.5 text-xs font-semibold transition-opacity focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-600 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-55',
        className,
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          'relative inline-flex h-6 w-11 shrink-0 items-center rounded-full p-0.5 transition-colors duration-200 ease-out',
          checked ? 'bg-brand-600 group-hover:bg-brand-700' : 'bg-[#cbd5e1] group-hover:bg-[#94a3b8]',
        )}
      >
        <span
          className={cn(
            'inline-block size-5 rounded-full bg-white shadow-sm ring-1 ring-black/5 transition-transform duration-200 ease-out',
            checked ? 'translate-x-5' : 'translate-x-0',
          )}
        />
      </span>
      {statusText !== undefined && (
        <span className={cn('min-w-6 text-left tabular-nums', checked ? 'text-brand-700' : 'text-muted')}>
          {statusText}
        </span>
      )}
    </button>
  )
}
