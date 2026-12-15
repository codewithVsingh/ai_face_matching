import { useNavigate } from 'react-router'
import { useState } from 'react'
import { Badge, Button, EmptyState, ErrorState, PageHeader, Skeleton } from '../../components/ui'
import { useMarkAllRead, useMarkRead, useNotifications } from '../../components/layout/NotificationBell'
import { formatDateTime } from '../../lib/format'
import { useActiveWorkspace } from '../../lib/workspace'

export default function Notifications() {
  const { active } = useActiveWorkspace()
  const q = useNotifications()
  const markRead = useMarkRead()
  const markAll = useMarkAllRead()
  const navigate = useNavigate()
  const [unreadOnly, setUnreadOnly] = useState(false)
  const items = (q.data?.items ?? []).filter((n) => !unreadOnly || !n.read)
  return (
    <>
      <PageHeader
        title="Notifications"
        subtitle={`Updates for ${active?.org_name ?? 'this workspace'}. E-mail copies are optional and set under Settings > Notifications; there is no WhatsApp or push delivery.`}
        actions={
          <>
            <Button variant="secondary" aria-pressed={unreadOnly} onClick={() => setUnreadOnly(!unreadOnly)}>
              {unreadOnly ? 'Show all' : 'Unread only'}
            </Button>
            <Button variant="secondary" disabled={!q.data?.unread} loading={markAll.isPending} onClick={() => markAll.mutate()}>
              Mark all as read
            </Button>
          </>
        }
      />
      {q.isPending && <Skeleton lines={4} />}
      {q.error && <ErrorState message={q.error.message} onRetry={() => q.refetch()} />}
      {q.data && items.length === 0 && (
        <EmptyState title={unreadOnly ? 'No unread notifications' : 'You are all caught up'}>
          Team changes, upload problems and guest requests in this workspace will appear here.
        </EmptyState>
      )}
      <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
        {items.map((n) => (
          <li key={n.id} className="flex flex-wrap items-start justify-between gap-3 px-4 py-3.5">
            <div className="min-w-0">
              <p className="text-[15px]">
                <strong className={n.read ? 'font-medium' : 'font-bold'}>{n.title}</strong>{' '}
                {!n.read && <Badge tone="accent">New</Badge>}
              </p>
              {n.body && <p className="text-sm text-muted">{n.body}</p>}
              <p className="text-xs text-muted">{formatDateTime(n.created_at)}</p>
            </div>
            <div className="flex gap-2">
              {n.link && (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => {
                    if (!n.read) markRead.mutate(n.id)
                    navigate(n.link!)
                  }}
                >
                  Open
                </Button>
              )}
              {!n.read && (
                <Button variant="ghost" size="sm" onClick={() => markRead.mutate(n.id)}>
                  Mark as read<span className="sr-only">: {n.title}</span>
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </>
  )
}
