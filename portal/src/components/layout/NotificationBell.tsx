import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router'
import { notificationsApi } from '../../api/photographer'
import { formatDateTime } from '../../lib/format'
import { Icon, Menu } from '../ui'

export const NOTIFICATIONS_KEY = ['notifications'] as const

export function useNotifications() {
  return useQuery({
    queryKey: NOTIFICATIONS_KEY,
    queryFn: () => notificationsApi.list(),
    refetchInterval: 60_000,
    refetchIntervalInBackground: false, // a hidden tab does not poll; it refreshes when you come back
    refetchOnWindowFocus: true,
    staleTime: 20_000,
  })
}

export function useMarkRead() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => notificationsApi.read(id),
    onSettled: () => qc.invalidateQueries({ queryKey: NOTIFICATIONS_KEY }),
  })
}

export function useMarkAllRead() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: notificationsApi.readAll,
    onSettled: () => qc.invalidateQueries({ queryKey: NOTIFICATIONS_KEY }),
  })
}

export function NotificationBell() {
  const q = useNotifications()
  const markRead = useMarkRead()
  const markAll = useMarkAllRead()
  const navigate = useNavigate()
  const unread = q.data?.unread ?? 0
  return (
    <Menu
      label={unread ? `Notifications, ${unread} unread` : 'Notifications'}
      align="end"
      className="notification-bell"
      triggerClassName="icon-button"
      panelClassName="notification-panel"
      onOpen={() => void q.refetch()}
      trigger={
        <>
          <Icon name="bell" />
          {unread > 0 && (
            <span className="bell-count" aria-hidden="true">
              {unread > 9 ? '9+' : unread}
            </span>
          )}
        </>
      }
    >
      {({ close }) => (
        <>
          <div className="notification-panel-head">
            <strong>Notifications</strong>
            <button type="button" className="link-button" disabled={!unread} onClick={() => markAll.mutate()}>
              Mark all as read
            </button>
          </div>
          {q.isError && <p className="menu-note">Notifications could not be loaded.</p>}
          {q.data && q.data.items.length === 0 && (
            <p className="menu-note">Nothing new. Team and upload updates for this workspace appear here.</p>
          )}
          <ul role="list" className="menu-list">
            {q.data?.items.slice(0, 8).map((n) => (
              <li key={n.id}>
                <button
                  type="button"
                  className="menu-item notification-item"
                  data-unread={!n.read || undefined}
                  onClick={() => {
                    if (!n.read) markRead.mutate(n.id)
                    close()
                    if (n.link) navigate(n.link)
                  }}
                >
                  <span className="notification-dot" aria-hidden="true" />
                  <span className="menu-item-text">
                    <strong>{n.title}</strong>
                    {n.body && <small>{n.body}</small>}
                    <small>{formatDateTime(n.created_at)}</small>
                  </span>
                  {!n.read && <span className="sr-only">Unread</span>}
                </button>
              </li>
            ))}
          </ul>
          <Link to="/app/notifications" className="menu-item menu-item-action" onClick={close}>
            View all notifications
          </Link>
        </>
      )}
    </Menu>
  )
}
