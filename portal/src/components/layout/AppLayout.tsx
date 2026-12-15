import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { auth } from '../../api/photographer'
import { APP_NAME, SITE_URL } from '../../lib/brand'
import { formatBytes, cn } from '../../lib/format'
import { initials, useAccountUsage } from '../../lib/account'
import { useMe } from '../../lib/session'
import { Button, Icon, Logo } from '../ui'
import type { IconName } from '../ui'

export function AppLayout() {
  const me = useMe()
  const usage = useAccountUsage()
  const location = useLocation()
  const isOwner = me.data?.memberships.some((m) => m.role === 'owner') ?? false
  const qc = useQueryClient()
  const navigate = useNavigate()
  const menu = useRef<HTMLDetailsElement>(null)
  const mobile = useRef<HTMLDetailsElement>(null)
  const logout = useMutation({
    mutationFn: auth.logout,
    onSuccess: () => {
      qc.clear()
      navigate('/login', { replace: true })
    },
  })
  const name = me.data?.display_name ?? 'Your account'
  const workspace = me.data?.memberships[0]?.org_name ?? 'Your workspace'
  useEffect(() => {
    if (menu.current) menu.current.open = false
    if (mobile.current) mobile.current.open = false
  }, [location.pathname])
  useEffect(() => {
    const close = (event: PointerEvent) => {
      for (const ref of [menu, mobile])
        if (ref.current && !ref.current.contains(event.target as Node)) ref.current.open = false
    }
    document.addEventListener('pointerdown', close)
    return () => document.removeEventListener('pointerdown', close)
  }, [])
  const items: { to: string; label: string; icon: IconName; end?: boolean }[] = [
    { to: '/app', label: 'Events', icon: 'grid', end: true },
    ...(isOwner ? [{ to: '/app/activity', label: 'Activity', icon: 'activity' as const }] : []),
    { to: '/app/account', label: 'Profile & settings', icon: 'user' },
    { to: '/app/storage', label: 'Storage usage', icon: 'storage' },
  ]
  const links = () =>
    items.map((item) => (
      <NavLink
        key={item.to}
        to={item.to}
        end={item.end}
        className={({ isActive }) =>
          cn(
            'workspace-nav-link',
            (isActive || (item.to === '/app' && location.pathname.startsWith('/app/events/'))) && 'is-active',
          )
        }
      >
        <Icon name={item.icon} />
        {item.label}
      </NavLink>
    ))
  const section = location.pathname.includes('/events/')
    ? 'Event workspace'
    : (items.find((i) => i.to === location.pathname)?.label ?? 'Workspace')
  const escapeMenu = (e: React.KeyboardEvent<HTMLDetailsElement>) => {
    if (e.key === 'Escape') {
      e.currentTarget.open = false
      e.currentTarget.querySelector('summary')?.focus()
    }
  }
  return (
    <div className="workspace-shell">
      <a
        href="#main"
        className="sr-only-focusable fixed left-3 top-3 z-50 rounded bg-ink px-3 py-2 text-white"
      >
        Skip to content
      </a>
      <aside className="workspace-sidebar" aria-label="Workspace sidebar">
        <Link to="/app" className="workspace-brand">
          <Logo />
          {APP_NAME}
        </Link>
        <div className="workspace-name">
          <span className="workspace-avatar">{initials(workspace)}</span>
          <div>
            <strong>{workspace}</strong>
            <span>Photography workspace</span>
          </div>
        </div>
        <p className="nav-caption">WORKSPACE</p>
        <nav aria-label="Dashboard">{links()}</nav>
        <div className="sidebar-bottom">
          <Link to="/app/storage" className="sidebar-storage">
            <Icon name="storage" />
            <span>
              <small>Storage used</small>
              <strong>
                {usage.data ? formatBytes(usage.data.total_bytes) : usage.error ? 'Unavailable' : 'Loading…'}
              </strong>
            </span>
            <Icon name="arrow" />
          </Link>
          <a href={SITE_URL} className="sidebar-site">
            Visit website <span aria-hidden="true">↗</span>
          </a>
        </div>
      </aside>
      <div className="workspace-body">
        <header className="workspace-topbar">
          <div className="workspace-topbar-left">
            <Link to="/app" className="mobile-brand" aria-label={`${APP_NAME} events`}>
              <Logo />
            </Link>
            <details ref={mobile} className="workspace-mobile-menu" onKeyDown={escapeMenu}>
              <summary aria-label="Workspace navigation">
                <Icon name="menu" />
              </summary>
              <nav aria-label="Mobile dashboard">{links()}</nav>
            </details>
            <div className="workspace-crumb">
              <span>Workspace</span>
              <span aria-hidden="true">/</span>
              <strong>{section}</strong>
            </div>
          </div>
          <details ref={menu} className="account-menu" onKeyDown={escapeMenu}>
            <summary>
              <span className="profile-avatar">{initials(name)}</span>
              <span className="profile-label">
                <strong>{name}</strong>
                <small>My account</small>
              </span>
              <Icon name="chevron" />
            </summary>
            <div className="account-popover">
              <div className="account-popover-heading">
                <strong>{name}</strong>
                <span>{me.data?.email}</span>
              </div>
              <Link to="/app/account">
                <Icon name="user" />
                Profile & settings
              </Link>
              <Link to="/app/storage">
                <Icon name="storage" />
                Storage usage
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
            </div>
          </details>
        </header>
        <main id="main" className="workspace-main">
          <Outlet />
        </main>
        <footer className="workspace-footer">
          <span>{APP_NAME} workspace</span>
          <span>Made for the moments you capture.</span>
        </footer>
      </div>
    </div>
  )
}
