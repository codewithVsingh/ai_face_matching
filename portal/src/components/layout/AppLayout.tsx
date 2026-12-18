import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { auth, events } from '../../api/photographer'
import { APP_NAME, SITE_URL } from '../../lib/brand'
import { cn, formatBytes } from '../../lib/format'
import { initials, useAccountUsage } from '../../lib/account'
import { forgetWorkspace, useActiveWorkspace } from '../../lib/workspace'
import { Button, Icon, Logo, Menu, SoonBadge } from '../ui'
import type { IconName } from '../ui'
import { DeletionBanner } from '../../features/account/DeletionBanner'
import { UnverifiedBanner } from '../../features/account/EmailConfirmation'
import { NotificationBell } from './NotificationBell'
import { WorkspaceSwitcher } from './WorkspaceSwitcher'

type NavItem = {
  to?: string
  label: string
  icon: IconName
  end?: boolean
  /** capability the role needs to see the item */
  needs?: string
  /** listed but not built yet: shown disabled, never as working */
  soon?: boolean
}
type NavSection = { caption: string; items: NavItem[] }

/** The navigation plan. Items marked `soon` belong to later phases and are not presented as working. */
export const NAV: NavSection[] = [
  {
    caption: 'Workspace',
    items: [
      { to: '/app', label: 'Home', icon: 'home', end: true },
      { to: '/app/events', label: 'Events', icon: 'grid' },
      { to: '/app/galleries', label: 'Galleries', icon: 'photo' },
      { to: '/app/crm', label: 'Studio CRM', icon: 'users', needs: 'crm.view' },
    ],
  },
  {
    caption: 'Management',
    items: [
      { to: '/app/team', label: 'Team', icon: 'users', needs: 'team.view' },
      { to: '/app/storage', label: 'Storage', icon: 'storage', needs: 'storage.view' },
      { to: '/app/brand', label: 'Brand', icon: 'brand' },
      { to: '/app/portfolio', label: 'Portfolio', icon: 'panel', needs: 'portfolio.manage' },
      { to: '/app/activity', label: 'Activity', icon: 'activity', needs: 'activity.view' },
    ],
  },
  {
    caption: 'Account',
    items: [
      { to: '/app/subscription', label: 'Subscription', icon: 'card' },
      { to: '/app/settings', label: 'Settings', icon: 'settings' },
      { to: '/app/help', label: 'Help & Support', icon: 'help' },
    ],
  },
]

const CRUMBS: Record<string, string> = {
  events: 'Events',
  galleries: 'Galleries',
  team: 'Team',
  storage: 'Storage',
  brand: 'Brand',
  portfolio: 'Portfolio',
  activity: 'Activity',
  subscription: 'Subscription',
  settings: 'Settings',
  help: 'Help & Support',
  notifications: 'Notifications',
  security: 'Security',
  workspaces: 'Workspaces',
  privacy: 'Privacy',
  crm: 'Studio CRM',
  leads: 'Leads',
  contacts: 'Contacts',
  jobs: 'Jobs',
  calendar: 'Calendar',
  quotes: 'Quotations',
  contracts: 'Contracts',
  invoices: 'Invoices',
  docs: 'Document',
  payments: 'Payments',
  expenses: 'Expenses',
  assets: 'Assets',
  templates: 'Templates',
  reports: 'Reports',
}

export function breadcrumbs(pathname: string, gallery = false): { label: string; to?: string }[] {
  const parts = pathname.replace(/^\/app\/?/, '').split('/').filter(Boolean)
  const out: { label: string; to?: string }[] = [{ label: 'Home', to: '/app' }]
  let path = '/app'
  parts.forEach((part, i) => {
    path += `/${part}`
    // a standalone gallery lives at /app/events/<id> too, but belongs under Galleries
    const known = gallery && part === 'events' ? CRUMBS.galleries : CRUMBS[part]
    // ids inside an event address are not shown; "Event" (or "Gallery") stands in for them
    const label = known ?? (parts[i - 1] === 'events' ? (gallery ? 'Gallery' : 'Event') : null)
    const to = gallery && part === 'events' ? '/app/galleries' : path
    if (label) out.push({ label, to: i === parts.length - 1 ? undefined : to })
  })
  return out
}

const COLLAPSE_KEY = 'afm.sidebar.collapsed'

/** Is the Events or the Galleries item the current one? A gallery's pages live under /app/events/<id>. */
function navCurrent(to: string, pathname: string, galleryOpen: boolean): boolean {
  const here = pathname === to || pathname.startsWith(`${to}/`)
  if (to === '/app/galleries') return here || (galleryOpen && pathname.startsWith('/app/events/'))
  return here && !galleryOpen
}

export function AppLayout() {
  const { me, memberships, active, can } = useActiveWorkspace()
  const usage = useAccountUsage()
  const location = useLocation()
  const qc = useQueryClient()
  const navigate = useNavigate()
  // is the open /app/events/<id> page a standalone gallery? (shares the event query, so no extra request)
  const openId = /^\/app\/events\/([^/]+)/.exec(location.pathname)?.[1] ?? ''
  const openEvent = useQuery({ queryKey: ['event', openId], queryFn: () => events.get(openId), enabled: !!openId && openId !== 'new' })
  const galleryOpen = openEvent.data?.kind === 'gallery'
  const [open, setOpen] = useState(false)
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem(COLLAPSE_KEY) === '1'
    } catch {
      return false
    }
  })
  const logout = useMutation({
    mutationFn: auth.logout,
    onSuccess: () => {
      forgetWorkspace()
      qc.clear()
      navigate('/login', { replace: true })
    },
  })
  useEffect(() => setOpen(false), [location.pathname])
  useEffect(() => {
    if (!open) return
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('keydown', esc)
    return () => document.removeEventListener('keydown', esc)
  }, [open])

  const toggleCollapsed = () => {
    setCollapsed((c) => {
      try {
        localStorage.setItem(COLLAPSE_KEY, c ? '0' : '1')
      } catch {
        /* ignore */
      }
      return !c
    })
  }

  // A new workspace owner/admin sees the short onboarding once; skipping or finishing ends it for good.
  if (active && active.onboarding_status === 'pending' && can('workspace.manage')) {
    return <Navigate to="/welcome" replace />
  }

  const name = me?.display_name ?? 'Your account'
  const crumbs = breadcrumbs(location.pathname, galleryOpen)
  const activeUsage = usage.data?.organizations.find((o) => o.org_id === active?.org_id) ?? usage.data?.organizations[0]
  const quota = activeUsage?.quota_bytes ?? usage.data?.organizations[0]?.quota_bytes
  const sideBarTotal = quota ?? (activeUsage ? activeUsage.original_bytes + activeUsage.preview_bytes + activeUsage.thumbnail_bytes + activeUsage.export_bytes : 0)
  const renderNav = () =>
    NAV.map((section) => {
      const items = section.items.filter((i) => !i.needs || can(i.needs))
      return (
        <div key={section.caption} className="shell-nav-section">
          <p className="nav-caption">{section.caption}</p>
          <ul role="list">
            {items.map((item) => (
              <li key={item.label}>
                {item.to === '/app/events' || item.to === '/app/galleries' ? (
                  // Events and Galleries share the /app/events/<id> address: the open record decides which is current
                  <Link
                    to={item.to}
                    title={collapsed ? item.label : undefined}
                    aria-current={navCurrent(item.to, location.pathname, galleryOpen) ? 'page' : undefined}
                    className={cn('shell-nav-link', navCurrent(item.to, location.pathname, galleryOpen) && 'is-active')}
                  >
                    <Icon name={item.icon} />
                    <span className="shell-nav-label">{item.label}</span>
                  </Link>
                ) : item.to ? (
                  <NavLink
                    to={item.to}
                    end={item.end}
                    title={collapsed ? item.label : undefined}
                    className={({ isActive }) => cn('shell-nav-link', isActive && 'is-active')}
                  >
                    <Icon name={item.icon} />
                    <span className="shell-nav-label">{item.label}</span>
                  </NavLink>
                ) : (
                  <span
                    className="shell-nav-link is-soon"
                    aria-disabled="true"
                    title={`${item.label} is planned and not available yet`}
                  >
                    <Icon name={item.icon} />
                    <span className="shell-nav-label">{item.label}</span>
                    <SoonBadge />
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )
    })

  return (
    <div className={cn('shell', collapsed && 'is-collapsed', open && 'is-open')}>
      <a href="#main" className="sr-only-focusable fixed left-3 top-3 z-50 rounded bg-ink px-3 py-2 text-white">
        Skip to content
      </a>
      <header className="shell-header">
        <div className="shell-header-left">
          <button
            type="button"
            className="icon-button shell-menu-button"
            aria-label="Open navigation"
            aria-expanded={open}
            aria-controls="shell-sidebar"
            onClick={() => setOpen(true)}
          >
            <Icon name="menu" />
          </button>
          <Link to="/app" className="workspace-brand shell-header-brand" aria-label={`${APP_NAME} home`}>
            <Logo />
            <span>{APP_NAME}</span>
          </Link>
          <span className="shell-header-divider" aria-hidden="true" />
          <nav aria-label="Breadcrumb" className="shell-crumbs">
            <ol>
              {crumbs.map((c, i) => (
                <li key={c.label + i}>
                  {c.to ? <Link to={c.to}>{c.label}</Link> : <span aria-current="page">{c.label}</span>}
                </li>
              ))}
            </ol>
          </nav>
        </div>
        <div className="shell-header-right">
          <NotificationBell />
          <Menu
            // WCAG 2.5.3: the spoken name starts with the words the button shows (the name and the role)
            label={`${name} ${active?.role_label ?? 'My account'}, account menu`}
            align="end"
            className="account-menu"
            triggerClassName="account-trigger"
            panelClassName="account-popover"
            trigger={
              <>
                <span className="profile-avatar initials-art" aria-hidden="true" data-initials={initials(name)} />
                <span className="profile-label">
                  <strong>{name}</strong>{' '}
                  <small>{active?.role_label ?? 'My account'}</small>
                </span>
                <Icon name="chevron" />
              </>
            }
          >
            {({ close }) => (
              <>
                <div className="account-popover-heading">
                  <strong>{name}</strong>
                  <span>{me?.email}</span>
                </div>
                <Link to="/app/settings" className="menu-item" onClick={close}>
                  <Icon name="user" />
                  Profile & settings
                </Link>
                {me?.is_platform_admin && (
                  <Link to="/admin" className="menu-item" onClick={close}>
                    <Icon name="panel" />
                    Platform administration
                  </Link>
                )}
                <Link to="/app/help" className="menu-item" onClick={close}>
                  <Icon name="help" />
                  Help & Support
                </Link>
                <Button variant="ghost" onClick={() => logout.mutate()} loading={logout.isPending}>
                  <Icon name="logout" />
                  Sign out
                </Button>
                {logout.error && (
                  <p role="alert" className="px-3 text-sm text-rose-700">
                    {logout.error.message}
                  </p>
                )}
              </>
            )}
          </Menu>
        </div>
      </header>
      <div className="shell-frame">
        <aside className="shell-sidebar" aria-label="Workspace sidebar" id="shell-sidebar">
          <button
            type="button"
            className="shell-edge-toggle"
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-pressed={collapsed}
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            onClick={toggleCollapsed}
          >
            <Icon name="chevronLeft" className={cn('transition-transform duration-150', collapsed && 'rotate-180')} />
          </button>
          <div className="shell-sidebar-top">
            <div className="shell-brand-row">
              <Link to="/app" className="workspace-brand" aria-label={`${APP_NAME} home`}>
                <Logo />
                <span>{APP_NAME}</span>
              </Link>
              <button type="button" className="icon-button shell-close" aria-label="Close navigation" onClick={() => setOpen(false)}>
                <Icon name="close" />
              </button>
            </div>
            <WorkspaceSwitcher memberships={memberships} active={active} collapsed={collapsed && !open} />
          </div>
          <div className="shell-sidebar-inner">
            <nav aria-label="Main" className="shell-nav">
              {renderNav()}
            </nav>
            <div className="sidebar-bottom">
              {can('storage.view') && (
                <Link to="/app/storage" className="sidebar-storage" title={collapsed ? 'Storage' : undefined}>
                  <Icon name="storage" />
                  <span className="shell-nav-label">
                    <small>Storage used{quota ? ` of ${formatBytes(quota)}` : ''}</small>
                    <strong>
                      {usage.data ? formatBytes(usage.data.total_bytes) : usage.error ? 'Unavailable' : 'Loading…'}
                    </strong>
                    {activeUsage && sideBarTotal > 0 && (
                      <span className="mt-2 flex h-1.5 w-full overflow-hidden rounded-full bg-[#e4e9f2]" aria-hidden="true">
                        {[
                          [activeUsage.original_bytes, '#263ee8'],
                          [activeUsage.preview_bytes, '#06b6d4'],
                          [activeUsage.thumbnail_bytes, '#f59e0b'],
                          [activeUsage.export_bytes, '#8b5cf6'],
                        ].map(([bytes, color], idx) =>
                          Number(bytes) > 0 ? (
                            <span
                              key={idx}
                              style={{ width: `${Math.min(100, (Number(bytes) / sideBarTotal) * 100)}%`, backgroundColor: String(color) }}
                              className="h-full min-w-[2px]"
                            />
                          ) : null,
                        )}
                      </span>
                    )}
                  </span>
                </Link>
              )}
              <a href={SITE_URL} className="sidebar-site">
                <span className="shell-nav-label">Visit website ↗</span>
              </a>
            </div>
          </div>
        </aside>
        {open && <div className="shell-scrim" onClick={() => setOpen(false)} aria-hidden="true" />}
        <div className="shell-body">
          <main id="main" className="workspace-main">
            <DeletionBanner />
            <UnverifiedBanner />
            <Outlet />
          </main>
          <footer className="workspace-footer">
            <span>{APP_NAME} workspace</span>
            <span>Made for the moments you capture.</span>
          </footer>
        </div>
      </div>
    </div>
  )
}
