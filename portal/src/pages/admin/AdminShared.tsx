import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { Alert, Button, Dialog, Icon, TextField } from '../../components/ui'
import type { IconName } from '../../components/ui'
import { initials } from '../../lib/account'
import { cn } from '../../lib/format'

export const ACCOUNT_TYPE_LABELS: Record<string, string> = {
  photographer: 'Photographer',
  studio: 'Photography studio',
  organizer: 'Event organiser',
  invited: 'Invited member',
}

export function accountTypeLabel(accountType: string | null | undefined, isPlatformAdmin = false): string {
  if (!accountType && isPlatformAdmin) return 'Platform admin'
  return ACCOUNT_TYPE_LABELS[accountType ?? 'invited'] ?? accountType ?? 'Invited member'
}

export function AvatarChip({ name, size = 'sm' }: { name: string; size?: 'sm' | 'lg' }) {
  return <span className={cn('admin-avatar', size === 'lg' && 'is-lg')}>{initials(name)}</span>
}

export function AdminKpiCard({
  label,
  value,
  hint,
  icon,
  tone = 'neutral',
}: {
  label: string
  value: ReactNode
  hint?: ReactNode
  icon: IconName
  tone?: 'neutral' | 'good' | 'warn' | 'bad'
}) {
  return (
    <div className="admin-kpi-card">
      <div className="admin-kpi-head">
        <span>{label}</span>
        <span className={cn('admin-kpi-icon', tone !== 'neutral' && `tone-${tone}`)}>
          <Icon name={icon} />
        </span>
      </div>
      <strong className="admin-kpi-value">{value}</strong>
      {hint && <span className="admin-kpi-hint">{hint}</span>}
    </div>
  )
}

export function UsageMeter({
  used,
  limit,
  format = (n) => n.toLocaleString('en-IN'),
  limitLabel,
}: {
  used: number
  limit: number | null | undefined
  format?: (n: number) => string
  limitLabel?: string
}) {
  const hasLimit = limit != null && limit > 0
  const pct = hasLimit ? Math.min(100, (used / limit) * 100) : 0
  const tone = pct >= 90 ? 'tone-bad' : pct >= 75 ? 'tone-warn' : ''
  return (
    <div className="min-w-28 space-y-1">
      <div className="flex items-baseline justify-between gap-2 text-xs tabular-nums">
        <span className="font-medium text-ink">{format(used)}</span>
        <span className="text-muted">/ {limitLabel ?? (hasLimit ? format(limit) : '∞')}</span>
      </div>
      {hasLimit && (
        <div className="admin-meter" aria-hidden="true">
          <div className={cn('admin-meter-fill', tone)} style={{ width: `${Math.max(used > 0 ? 3 : 0, pct)}%` }} />
        </div>
      )}
    </div>
  )
}

export function SearchInput({
  label,
  placeholder,
  value,
  onChange,
  onClear,
}: {
  label: string
  placeholder: string
  value: string
  onChange: (value: string) => void
  onClear?: () => void
}) {
  return (
    <div className="admin-search">
      <Icon name="search" />
      <input
        type="search"
        aria-label={label}
        placeholder={placeholder}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
      {value && (
        <button
          type="button"
          className="admin-search-clear"
          aria-label="Clear search"
          onClick={() => {
            onChange('')
            onClear?.()
          }}
        >
          <Icon name="close" />
        </button>
      )}
    </div>
  )
}

export function SegmentedTabs<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string
  value: T
  options: { value: T; label: string }[]
  onChange: (value: T) => void
}) {
  return (
    <div className="admin-segmented" role="group" aria-label={label}>
      {options.map((opt) => (
        <button
          key={opt.value}
          type="button"
          aria-pressed={value === opt.value}
          className={cn(value === opt.value && 'is-active')}
          onClick={() => onChange(opt.value)}
        >
          {opt.label}
        </button>
      ))}
    </div>
  )
}

export function AdminTableCard({
  toolbar,
  footer,
  children,
  className,
}: {
  toolbar?: ReactNode
  footer?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <div className={cn('admin-table-card', className)}>
      {toolbar && <div className="admin-toolbar">{toolbar}</div>}
      <div className="overflow-x-auto">{children}</div>
      {footer}
    </div>
  )
}

/** Asks for the written reason every platform change needs, then runs it. */
export function ReasonDialog({
  open,
  title,
  children,
  confirm,
  busy,
  error,
  onClose,
  onSubmit,
  platformWide = false,
}: {
  open: boolean
  title: string
  children?: React.ReactNode
  confirm: string
  busy: boolean
  error?: string
  onClose: () => void
  onSubmit: (reason: string) => void
  /** A change that belongs to no workspace, so no workspace owner is shown it. */
  platformWide?: boolean
}) {
  const [reason, setReason] = useState('')
  useEffect(() => {
    if (open) setReason('')
  }, [open])
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} disabled={reason.trim().length < 3} onClick={() => onSubmit(reason.trim())}>
            {confirm}
          </Button>
        </>
      }
    >
      <div className="space-y-3">
        {children}
        <TextField
          label={platformWide ? 'Reason (recorded in the admin audit log)' : 'Reason (recorded, and shown to the workspace owner)'}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          maxLength={300}
        />
        {error && <Alert>{error}</Alert>}
      </div>
    </Dialog>
  )
}

/** Simple offset pagination bar for admin tables. */
export { Pager, useClientPagination } from '../../components/ui'
