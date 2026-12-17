import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Navigate } from 'react-router'
import { activityApi, events } from '../../api/photographer'
import type { ActivityCategory } from '../../api/types'
import {
  Alert,
  Badge,
  Button,
  Card,
  EmptyState,
  PageHeader,
  PageSpinner,
  SelectField,
} from '../../components/ui'
import { describeActivity } from '../../lib/activity'
import { cn, formatDateTime } from '../../lib/format'
import { useActiveWorkspace } from '../../lib/workspace'

const categories: { id: ActivityCategory | ''; label: string }[] = [
  { id: '', label: 'Everything' },
  { id: 'photos', label: 'Photos' },
  { id: 'events', label: 'Events & albums' },
  { id: 'sharing', label: 'Share links' },
  { id: 'guests', label: 'Guests' },
  { id: 'downloads', label: 'Downloads' },
  { id: 'people', label: 'People' },
  { id: 'team', label: 'Team' },
  { id: 'studio', label: 'Studio CRM' },
]

export default function Activity() {
  const { active, can } = useActiveWorkspace()
  const isOwner = can('activity.view')
  const [eventId, setEventId] = useState('')
  const [category, setCategory] = useState<ActivityCategory | ''>('')
  const list = useQuery({ queryKey: ['events'], queryFn: events.list })
  const log = useInfiniteQuery({
    queryKey: ['activity', 'log', eventId, category],
    initialPageParam: undefined as number | undefined,
    enabled: isOwner,
    queryFn: ({ pageParam }) =>
      activityApi.list({
        event_id: eventId || undefined,
        category: category || undefined,
        before: pageParam,
      }),
    getNextPageParam: (last) => last.next_before ?? undefined,
  })
  const deletions = useQuery({
    queryKey: ['activity', 'deletions'],
    queryFn: activityApi.deletions,
    enabled: isOwner,
  })

  if (active && !isOwner) return <Navigate to="/app" replace />
  const items = log.data?.pages.flatMap((p) => p.items) ?? []

  return (
    <div className="space-y-8">
      <PageHeader
        title="Activity"
        subtitle="What happened in your events, newest first. Only owners and admins can see this. It never includes selfies, face data, links or passwords."
      />

      <section aria-label="Activity log" className="space-y-4">
        <div className="flex flex-wrap items-end gap-4">
          <div className="w-64">
            <SelectField label="Event" value={eventId} onChange={(e) => setEventId(e.target.value)}>
              <option value="">All events</option>
              {list.data?.map((ev) => (
                <option key={ev.id} value={ev.id}>
                  {ev.name}
                </option>
              ))}
            </SelectField>
          </div>
          <div role="group" aria-label="Filter by kind" className="flex flex-wrap gap-2">
            {categories.map((c) => (
              <button
                key={c.id || 'all'}
                type="button"
                aria-pressed={category === c.id}
                onClick={() => setCategory(c.id)}
                className={cn(
                  'rounded-full border px-3.5 py-1.5 text-sm',
                  category === c.id
                    ? 'border-ink bg-ink text-white'
                    : 'border-line-strong bg-surface hover:bg-paper',
                )}
              >
                {c.label}
              </button>
            ))}
          </div>
        </div>

        {log.isPending && isOwner && <PageSpinner label="Loading activity" />}
        {log.error && <Alert>{log.error.message}</Alert>}
        {log.isSuccess && items.length === 0 && (
          <EmptyState title="Nothing here yet">Actions in your events will show up here.</EmptyState>
        )}
        {items.length > 0 && (
          <div
            className="overflow-x-auto rounded-2xl border border-line bg-surface"
            role="region"
            aria-label="Activity table"
            tabIndex={0}
          >
            <table className="w-full min-w-[40rem] text-left text-[15px]">
              <caption className="sr-only">Activity log</caption>
              <thead className="border-b border-line text-sm text-muted">
                <tr>
                  <th scope="col" className="px-4 py-3 font-medium">
                    When
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    What
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    Who
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    Event
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {items.map((a) => (
                  <tr key={a.id}>
                    <td className="whitespace-nowrap px-4 py-3 text-sm text-muted">
                      {formatDateTime(a.created_at)}
                    </td>
                    <td className="px-4 py-3">
                      {describeActivity(a)}
                      {a.decision === 'deny' && (
                        <Badge tone="warn" className="ml-2">
                          Refused
                        </Badge>
                      )}
                    </td>
                    <td className="px-4 py-3 text-sm">
                      {a.actor ?? (a.action.startsWith('guest.') ? 'A guest' : 'System')}
                    </td>
                    <td className="px-4 py-3 text-sm">
                      {a.event_name ?? (a.event_id ? 'Deleted event' : '')}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {log.hasNextPage && (
          <div className="flex justify-center">
            <Button
              variant="secondary"
              loading={log.isFetchingNextPage}
              onClick={() => void log.fetchNextPage()}
            >
              Show older
            </Button>
          </div>
        )}
      </section>

      <section aria-label="Deletion records">
        <h2 className="font-display text-xl font-semibold">Deletions</h2>
        <p className="mt-1 max-w-3xl text-[15px] text-muted">
          A record is kept for every photo or event you delete: what, by whom, when, and whether its stored
          files are really gone. If storage is unavailable, removal keeps retrying by itself.
        </p>
        <div className="mt-3">
          {deletions.error && <Alert>{deletions.error.message}</Alert>}
          {deletions.data?.length === 0 && (
            <Card className="text-sm text-muted">Nothing has been deleted.</Card>
          )}
          {deletions.data && deletions.data.length > 0 && (
            <div className="overflow-x-auto rounded-2xl border border-line bg-surface">
              <table className="w-full min-w-[40rem] text-left text-[15px]">
                <caption className="sr-only">Deletion records</caption>
                <thead className="border-b border-line text-sm text-muted">
                  <tr>
                    <th scope="col" className="px-4 py-3 font-medium">
                      When
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      What
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      By
                    </th>
                    <th scope="col" className="px-4 py-3 font-medium">
                      Stored files
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {deletions.data.map((d) => (
                    <tr key={d.id}>
                      <td className="whitespace-nowrap px-4 py-3 text-sm text-muted">
                        {formatDateTime(d.created_at)}
                      </td>
                      <td className="px-4 py-3">
                        {d.kind === 'event'
                          ? d.event_name
                            ? `Event “${d.event_name}”`
                            : 'An event (its name was removed with it)'
                          : 'A photo'}
                        <span className="block text-sm text-muted">
                          {d.asset_count} photo{d.asset_count === 1 ? '' : 's'}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-sm">{d.deleted_by ?? 'Unknown'}</td>
                      <td className="px-4 py-3">
                        {d.completed_at ? (
                          <Badge tone="good">Removed</Badge>
                        ) : (
                          <Badge tone="warn">
                            {d.files_remaining} waiting{d.attempts > 0 ? ` · retry ${d.attempts}` : ''}
                          </Badge>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>
    </div>
  )
}
