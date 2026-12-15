import type { ReactNode } from 'react'
import { cn } from '../../lib/format'
import { Button } from './Button'
import { Icon } from './Icon'
import type { IconName } from './Icon'

/** Grey placeholder block while data loads. */
export function Skeleton({ className, lines }: { className?: string; lines?: number }) {
  if (lines)
    return (
      <div aria-hidden="true" className="space-y-2.5">
        {Array.from({ length: lines }, (_, i) => (
          <span key={i} className={cn('ui-skeleton block h-4', i === lines - 1 && 'w-2/3', className)} />
        ))}
      </div>
    )
  return <span aria-hidden="true" className={cn('ui-skeleton block h-4 w-full', className)} />
}

export function SkeletonPage({ label = 'Loading' }: { label?: string }) {
  return (
    <div role="status" aria-label={label} className="space-y-6">
      <Skeleton className="h-8 w-64" />
      <Skeleton lines={3} />
      <Skeleton className="h-40 rounded-xl" />
    </div>
  )
}

/** A failed load, with a way to try again. */
export function ErrorState({ title = 'This could not be loaded', message, onRetry }: { title?: string; message?: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="state-panel state-error">
      <span className="state-icon">
        <Icon name="activity" />
      </span>
      <h2>{title}</h2>
      {message && <p>{message}</p>}
      {onRetry && (
        <Button variant="secondary" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}

/** The signed-in person's role does not allow this page. */
export function PermissionDenied({ title = 'Your role does not include this', children }: { title?: string; children?: ReactNode }) {
  return (
    <div role="status" className="state-panel">
      <span className="state-icon">
        <Icon name="lock" />
      </span>
      <h2>{title}</h2>
      <p>{children ?? 'Ask a workspace owner or admin if you need access.'}</p>
    </div>
  )
}

/** A small coloured dot + text, for statuses that must not rely on colour alone. */
export function StatusDot({ tone = 'neutral', children }: { tone?: 'good' | 'warn' | 'bad' | 'neutral'; children: ReactNode }) {
  return (
    <span className={cn('status-dot', `tone-${tone}`)}>
      <span aria-hidden="true" />
      {children}
    </span>
  )
}

/** "Planned" modules are listed but honestly marked as not available yet. */
export function SoonBadge({ phase }: { phase?: string }) {
  return <span className="soon-badge">{phase ? `Soon · ${phase}` : 'Soon'}</span>
}

export function SectionHeading({ icon, title, children }: { icon: IconName; title: string; children?: ReactNode }) {
  return (
    <div className="settings-section-heading">
      <Icon name={icon} />
      <div>
        <h2>{title}</h2>
        {children && <p>{children}</p>}
      </div>
    </div>
  )
}
