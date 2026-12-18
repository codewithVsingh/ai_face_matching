import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { auth } from '../../api/photographer'
import { ReauthDialog } from '../../features/account/ReauthDialog'
import { Button, Icon, Logo } from '../../components/ui'
import type { IconName } from '../../components/ui'
import { initials } from '../../lib/account'
import { APP_NAME } from '../../lib/brand'
import { cn } from '../../lib/format'
import { useMe } from '../../lib/session'
import { forgetWorkspace } from '../../lib/workspace'

const NAV_SECTIONS: { caption: string; items: { to: string; label: string; icon: IconName; end?: boolean }[] }[] = [
  {
    caption: 'Directory',
    items: [
      { to: '/admin', label: 'Workspaces', icon: 'grid', end: true },
      { to: '/admin/users', label: 'Users & access', icon: 'users' },
    ],
  },
  {
    caption: 'Billing & Catalog',
    items: [
      { to: '/admin/plans', label: 'Plans and prices', icon: 'tag' },
      { to: '/admin/invoices', label: 'Invoices', icon: 'card' },
      { to: '/admin/webhooks', label: 'Payment events', icon: 'activity' },
    ],
  },
  {
    caption: 'System',
    items: [
      { to: '/admin/storage', label: 'Storage & caps', icon: 'folder' },
      { to: '/admin/operations', label: 'Operations', icon: 'storage' },
      { to: '/admin/settings', label: 'Platform settings', icon: 'settings' },
      { to: '/admin/security', label: 'My sign-in', icon: 'lock' },
    ],
  },
]

/** The platform operator's console. It is its own place (not the studio portal) and is only for accounts the
 *  server's command line has marked as administrators; everyone else sees the same "not found" page as for any
 *  other address that does not exist. It shows business facts and counts, never photos, faces or guests. */
export default function AdminLayout() {
  const me = useMe()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const location = useLocation()
  const [drawerOpen, setDrawerOpen] = useState(false)

  useEffect(() => {
    setDrawerOpen(false)
  }, [location.pathname])

  // label every table cell with its column's name, for the phone layout (admin.css)
  useEffect(() => {
    const label = () => {
      document.querySelectorAll<HTMLTableElement>('table.admin-table').forEach((table) => {
        const names = Array.from(table.querySelectorAll('thead th')).map((th) => (th.textContent ?? '').trim())
        table.querySelectorAll('tbody tr').forEach((tr) =>
          Array.from(tr.children).forEach((td, i) => {
            if (names[i] && td.getAttribute('data-label') !== names[i] && !td.hasAttribute('colspan')) td.setAttribute('data-label', names[i])
          }),
        )
      })
    }
    label()
    const watch = new MutationObserver(label)
    watch.observe(document.body, { childList: true, subtree: true })
    return () => watch.disconnect()
  }, [])

  const logout = useMutation({
    mutationFn: auth.logout,
    onSuccess: () => {
      forgetWorkspace()
      qc.clear()
      navigate('/login', { replace: true })
    },
  })
  if (me.isPending) return null
  if (!me.data?.is_platform_admin) {
    return (
      <div className="mx-auto max-w-md px-4 py-24 text-center">
        <h1 className="font-display text-3xl font-semibold">Page not found</h1>
        <p className="mt-2 text-muted">That address doesn’t exist.</p>
      </div>
    )
  }
  const name = me.data.display_name || 'Platform Admin'
  return (
    <div className={cn('admin-shell', drawerOpen && 'is-open')}>
      <header className="admin-header">
        <div className="admin-header-left">
          <button
            type="button"
            className="icon-button admin-menu-btn"
            aria-label="Open admin navigation"
            aria-expanded={drawerOpen}
            onClick={() => setDrawerOpen(true)}
          >
            <Icon name="menu" />
          </button>
          <Link to="/admin" className="admin-brand" aria-label={`${APP_NAME} platform administration`}>
            <Logo />
            <span>{APP_NAME}</span>
          </Link>
          <span className="admin-pill-tag">Platform admin</span>
        </div>
        <div className="admin-header-right">
          {me.data.memberships.length > 0 && (
            <Link to="/app" className="text-sm font-medium text-brand-700 hover:underline">
              Back to the studio portal
            </Link>
          )}
          <span className="admin-user-chip max-sm:hidden">
            <span className="profile-avatar">{initials(name)}</span>
            <span>{name}</span>
          </span>
          <Button size="sm" variant="secondary" loading={logout.isPending} onClick={() => logout.mutate()}>
            <Icon name="logout" />
            Sign out
          </Button>
        </div>
      </header>
      <div className="admin-frame">
        <aside className="admin-sidebar" aria-label="Administration">
          <div className="flex items-center justify-between px-2 lg:hidden">
            <span className="text-xs font-semibold uppercase tracking-wider text-muted">Navigation</span>
            <button type="button" className="icon-button" aria-label="Close navigation" onClick={() => setDrawerOpen(false)}>
              <Icon name="close" />
            </button>
          </div>
          <nav aria-label="Administration" className="flex flex-col gap-4">
            {NAV_SECTIONS.map((sec) => (
              <div key={sec.caption}>
                <p className="admin-nav-caption">{sec.caption}</p>
                <ul role="list" className="m-0 list-none p-0">
                  {sec.items.map((l) => (
                    <li key={l.to}>
                      <NavLink
                        to={l.to}
                        end={l.end}
                        className={({ isActive }) => cn('admin-nav-link', isActive && 'is-active')}
                      >
                        <Icon name={l.icon} />
                        <span>{l.label}</span>
                      </NavLink>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </nav>
          <div className="admin-sidebar-note">
            <strong>Privacy & audit guard</strong>
            Counts and business metadata only. Every change requires a written reason and notifies workspace owners.
          </div>
        </aside>
        {drawerOpen && <div className="admin-scrim" onClick={() => setDrawerOpen(false)} aria-hidden="true" />}
        <main id="main" className="admin-main">
          <Outlet />
        </main>
        <ReauthDialog />
      </div>
    </div>
  )
}
