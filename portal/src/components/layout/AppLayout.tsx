import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Link, NavLink, Outlet, useNavigate } from 'react-router'
import { auth } from '../../api/photographer'
import { APP_NAME } from '../../lib/brand'
import { cn } from '../../lib/format'
import { useMe } from '../../lib/session'
import { Button, Logo } from '../ui'

const navLink = ({ isActive }: { isActive: boolean }) =>
  cn('rounded-lg px-3 py-1.5 text-[15px]', isActive ? 'bg-ink/8 font-medium' : 'text-muted hover:text-ink')

export function AppLayout() {
  const me = useMe()
  const isOwner = me.data?.memberships.some((m) => m.role === 'owner') ?? false
  const qc = useQueryClient()
  const navigate = useNavigate()
  const logout = useMutation({
    mutationFn: auth.logout,
    onSuccess: () => {
      qc.clear()
      navigate('/login', { replace: true })
    },
  })
  return (
    <div className="min-h-dvh">
      <a href="#main" className="sr-only-focusable fixed left-3 top-3 z-50 rounded bg-ink px-3 py-2 text-white">
        Skip to content
      </a>
      <header className="sticky top-0 z-30 border-b border-line bg-paper/90 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between gap-3 px-4">
          <div className="flex items-center gap-3 sm:gap-6">
            <Link to="/app" className="flex items-center gap-2 font-display text-lg font-semibold">
              <Logo className="size-6" />
              {/* phones: logo only (the name stays for screen readers) so the header fits in 320px */}
              <span className="max-sm:sr-only">{APP_NAME}</span>
            </Link>
            <nav aria-label="Dashboard" className="flex gap-1">
              <NavLink to="/app" end className={navLink}>
                Events
              </NavLink>
              {isOwner && (
                <NavLink to="/app/activity" className={navLink}>
                  Activity
                </NavLink>
              )}
            </nav>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden text-sm text-muted sm:block">{me.data?.display_name}</span>
            <Button variant="secondary" size="sm" loading={logout.isPending} onClick={() => logout.mutate()}>
              Sign out
            </Button>
          </div>
        </div>
      </header>
      <main id="main" className="mx-auto max-w-7xl px-4 py-8">
        <Outlet />
      </main>
    </div>
  )
}
