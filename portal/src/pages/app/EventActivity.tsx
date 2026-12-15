import { useInfiniteQuery } from '@tanstack/react-query'
import { useOutletContext } from 'react-router'
import { activityApi } from '../../api/photographer'
import type { EventItem } from '../../api/types'
import { Alert, Button, Card, EmptyState, PageSpinner, PermissionDenied } from '../../components/ui'
import { describeActivity } from '../../lib/activity'
import { can } from '../../lib/events'
import { formatDateTime } from '../../lib/format'

export default function EventActivity() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const allowed = can(event, 'activity.view')
  const log = useInfiniteQuery({
    queryKey: ['activity', 'event', event.id],
    initialPageParam: undefined as number | undefined,
    enabled: allowed,
    queryFn: ({ pageParam }) => activityApi.list({ event_id: event.id, before: pageParam }),
    getNextPageParam: (last) => last.next_before ?? undefined,
  })
  if (!allowed) return <PermissionDenied title="The activity log is for owners and admins" />
  const items = log.data?.pages.flatMap((p) => p.items) ?? []
  return (
    <Card>
      <h2 className="font-display text-xl font-semibold">Activity on this event</h2>
      {log.isPending && <PageSpinner />}
      {log.error && <Alert className="mt-3">{log.error.message}</Alert>}
      {log.data && items.length === 0 && <EmptyState title="Nothing has happened yet">Actions on this event appear here.</EmptyState>}
      <ul className="mt-3 divide-y divide-line">
        {items.map((a) => (
          <li key={a.id} className="flex flex-wrap items-baseline justify-between gap-2 py-3 text-[15px]">
            <span>
              {describeActivity(a)}
              {a.actor && <span className="text-muted"> · {a.actor}</span>}
            </span>
            <span className="text-sm text-muted">{formatDateTime(a.created_at)}</span>
          </li>
        ))}
      </ul>
      {log.hasNextPage && (
        <div className="mt-4">
          <Button variant="secondary" loading={log.isFetchingNextPage} onClick={() => log.fetchNextPage()}>
            Load more
          </Button>
        </div>
      )}
    </Card>
  )
}
