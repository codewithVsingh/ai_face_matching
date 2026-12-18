import { useState } from 'react'
import { Link, useNavigate, useOutletContext } from 'react-router'
import type { EventItem, Proofing } from '../../api/types'
import { Badge, Button, Card, EmptyState, ErrorState, PageSpinner } from '../../components/ui'
import { ProofBar } from '../../features/proofing/ProofBits'
import { ProofingDialog } from '../../features/proofing/ProofingDialog'
import { plural } from '../../features/proofing/proofModel'
import { can } from '../../lib/events'
import { formatDateTime } from '../../lib/format'
import { useProofings } from './queries'
import { FeatureNotice } from '../../features/billing/FeatureNotice'

const scopeText = (p: Proofing) => (p.album_title ? `Album: ${p.album_title}` : p.collection_title ? `Collection: ${p.collection_title}` : 'Whole event')

/** Client proofing: each client chooses the photos they want from a private link; the studio reviews, approves and exports. */
export default function EventProofing() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const navigate = useNavigate()
  const list = useProofings(event.id)
  const manage = can(event, 'proofing.manage')
  const [creating, setCreating] = useState(false)

  if (list.isPending) return <PageSpinner label="Loading proofings" />
  if (list.error || !list.data) return <ErrorState message={list.error?.message} onRetry={() => list.refetch()} />
  const rows = list.data

  return (
    <div className="space-y-5">
      <FeatureNotice feature="proofing" />
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-2xl text-[15px] text-muted">
          A proofing lets each client choose their photos from a private link: select, mark “Maybe”, reject, favourite and leave notes. You set how many they may pick and by when, then review, approve or reopen what they submit and export the file names.
        </p>
        <Button onClick={() => setCreating(true)} disabled={!manage || event.state !== 'active'}>
          New proofing
        </Button>
      </div>

      {rows.length === 0 ? (
        <EmptyState title="No proofings yet">{manage ? 'Create one, then invite your clients. Each gets a private link; nothing is sent from here, you share it yourself.' : 'The studio has not set one up for this event.'}</EmptyState>
      ) : (
        <ul className="space-y-3">
          {rows.map((p) => {
            const submitted = p.clients.filter((c) => c.state === 'submitted' || c.state === 'approved').length
            return (
              <li key={p.id}>
                <Card className="space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h2 className="font-display text-lg font-semibold">
                          <Link to={p.id} className="hover:underline">
                            {p.title}
                          </Link>
                        </h2>
                        <Badge tone="neutral">{scopeText(p)}</Badge>
                        {p.deadline_passed && <Badge tone="warn">Deadline passed</Badge>}
                      </div>
                      <p className="mt-1 text-sm text-muted">
                        {plural(p.total_photos, 'photo')} to choose from
                        {p.min_select || p.max_select ? ` · choose ${p.min_select && p.max_select ? `${p.min_select}–${p.max_select}` : p.min_select ? `at least ${p.min_select}` : `up to ${p.max_select}`}` : ''}
                        {p.deadline_at ? ` · by ${formatDateTime(p.deadline_at)}` : ''}
                      </p>
                    </div>
                    <Link to={p.id} className="ui-button inline-flex h-9 items-center rounded-lg border border-line-strong px-3 text-sm font-medium hover:bg-paper">
                      Open
                    </Link>
                  </div>
                  {p.clients.length === 0 ? (
                    <p className="text-sm text-muted">No clients invited yet.</p>
                  ) : (
                    <div>
                      <p className="text-sm">
                        <strong>{submitted}</strong> of {plural(p.clients.length, 'client')} submitted
                        {p.completion_percent !== null && <span className="text-muted"> · {p.completion_percent}% complete</span>}
                      </p>
                      <ProofBar percent={p.completion_percent} label={`${p.title}: ${p.completion_percent ?? 0}% of clients have submitted`} className="mt-2" />
                    </div>
                  )}
                </Card>
              </li>
            )
          })}
        </ul>
      )}

      <ProofingDialog event={event} open={creating} editing={null} onClose={() => setCreating(false)} onSaved={(p) => (setCreating(false), navigate(p.id))} />
    </div>
  )
}
