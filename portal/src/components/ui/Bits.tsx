import type { ReactNode } from 'react'
import { cn } from '../../lib/format'
import { Icon } from './Icon'

export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return (
    <div
      className={cn(
        'ui-card rounded-2xl border border-line bg-surface p-5 shadow-[0_1px_0_rgb(0_0_0/0.02)]',
        className,
      )}
    >
      {children}
    </div>
  )
}

type Tone = 'neutral' | 'good' | 'warn' | 'bad' | 'accent'
const tones: Record<Tone, string> = {
  neutral: 'bg-ink/5 text-ink',
  good: 'bg-sage-50 text-sage-700',
  warn: 'bg-amber-50 text-amber-800',
  bad: 'bg-rose-50 text-rose-700',
  accent: 'bg-brand-50 text-brand-700',
}
export function Badge({
  tone = 'neutral',
  children,
  className,
}: {
  tone?: Tone
  children: ReactNode
  className?: string
}) {
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium',
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  )
}

const alertTones = {
  bad: 'border-rose-700/25 bg-rose-50 text-rose-700',
  warn: 'border-amber-800/25 bg-amber-50 text-amber-800',
  good: 'border-sage-700/25 bg-sage-50 text-sage-700',
  neutral: 'border-line bg-paper text-muted',
}

export function Alert({
  tone = 'bad',
  children,
  className,
}: {
  tone?: keyof typeof alertTones
  children: ReactNode
  className?: string
}) {
  return (
    <div
      role={tone === 'bad' ? 'alert' : 'status'}
      className={cn('rounded-lg border px-4 py-3 text-sm', alertTones[tone], className)}
    >
      {children}
    </div>
  )
}

export function EmptyState({
  title,
  children,
  action,
}: {
  title: string
  children?: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="empty-state rounded-2xl border border-dashed border-line-strong px-6 py-12 text-center">
      <span className="empty-state-icon">
        <Icon name="folder" />
      </span>
      <h2 className="font-display text-lg font-semibold">{title}</h2>
      {children && <p className="mx-auto mt-1.5 max-w-md text-[15px] text-muted">{children}</p>}
      {action && <div className="mt-5 flex justify-center">{action}</div>}
    </div>
  )
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string
  subtitle?: ReactNode
  actions?: ReactNode
}) {
  return (
    <div className="page-header mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="font-display text-3xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-[15px] text-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  )
}

export function Logo({ className }: { className?: string }) {
  return (
    <svg className={cn('size-7', className)} viewBox="0 0 48 48" aria-hidden="true">
      <rect width="48" height="48" rx="13" fill="#253dea" />
      <g fill="none" stroke="white" strokeWidth="3" strokeLinecap="round">
        <path d="M12 20v-5a3 3 0 0 1 3-3h5m8 0h5a3 3 0 0 1 3 3v5m0 8v5a3 3 0 0 1-3 3h-5m-8 0h-5a3 3 0 0 1-3-3v-5" />
        <circle cx="24" cy="24" r="7" />
      </g>
    </svg>
  )
}
