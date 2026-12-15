import type { ProofDisplayState } from '../../api/types'
import { Badge } from '../../components/ui'
import { cn } from '../../lib/format'
import { STATE_LABEL, STATE_TONE } from './proofModel'

export function ProofStateChip({ state }: { state: ProofDisplayState }) {
  return <Badge tone={STATE_TONE[state]}>{STATE_LABEL[state]}</Badge>
}

/** A thin bar for "x of the minimum": the text beside it is what carries the meaning. */
export function ProofBar({ percent, className, label }: { percent: number | null; className?: string; label: string }) {
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent ?? 0}
      className={cn('proof-bar-track', className)}
    >
      <span className="proof-bar-fill" style={{ width: `${percent ?? 0}%` }} />
    </div>
  )
}
