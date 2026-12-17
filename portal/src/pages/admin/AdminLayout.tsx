import { NavLink, Outlet } from 'react-router'
import { Link } from 'react-router'
import { Logo } from '../../components/ui'
import { APP_NAME } from '../../lib/brand'
import { cn } from '../../lib/format'
import { useMe } from '../../lib/session'

const LINKS = [
  { to: '/admin', label: 'Workspaces', end: true },
  { to: '/admin/plans', label: 'Plans and prices' },
  { to: '/admin/invoices', label: 'Invoices' },
  { to: '/admin/settings', label: 'Platform settings' },
  { to: '/admin/webhooks', label: 'Payment events' },
]

/** The platform operator's console. It is its own place (not the studio portal) and is only for accounts the
 *  server's command line has marked as administrators; everyone else sees the same "not found" page as for any
 *  other address that does not exist. It shows business facts and counts, never photos, faces or guests. */
export default function AdminLayout() {
  const me = useMe()
  if (me.isPending) return null
  if (!me.data?.is_platform_admin) {
    return (
      <div className="mx-auto max-w-md px-4 py-24 text-center">
        <h1 className="font-display text-3xl font-semibold">Page not found</h1>
        <p className="mt-2 text-muted">That address doesn’t exist.</p>
      </div>
    )
  }
  return (
    <div className="min-h-screen bg-paper">
      <header className="flex items-center gap-4 border-b border-line bg-surface px-5 py-3">
        <Link to="/admin" className="flex items-center gap-2 font-semibold" aria-label={`${APP_NAME} platform administration`}>
          <Logo />
          <span>{APP_NAME} · Platform administration</span>
        </Link>
        <span className="flex-1" />
        <Link to="/app" className="text-sm text-brand-700 underline">Back to the studio portal</Link>
      </header>
      <div className="mx-auto grid max-w-7xl gap-6 px-5 py-6 lg:grid-cols-[200px_minmax(0,1fr)]">
        <nav aria-label="Administration" className="lg:sticky lg:top-6 lg:self-start">
          <ul role="list" className="flex gap-1 overflow-x-auto lg:flex-col">
            {LINKS.map((l) => (
              <li key={l.to}>
                <NavLink to={l.to} end={l.end} className={({ isActive }) => cn('block rounded-lg px-3 py-2 text-sm font-medium', isActive ? 'bg-brand-50 text-brand-700' : 'hover:bg-ink/5')}>
                  {l.label}
                </NavLink>
              </li>
            ))}
          </ul>
          <p className="mt-6 hidden text-xs text-muted lg:block">Every change needs a reason, is recorded, and is shown to the workspace owner.</p>
        </nav>
        <main id="main" className="min-w-0">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
