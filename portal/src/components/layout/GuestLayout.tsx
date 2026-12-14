import { useMutation, useQueryClient } from '@tanstack/react-query'
import { NavLink, Outlet, useNavigate } from 'react-router'
import { guest } from '../../api/guest'
import { APP_NAME } from '../../lib/brand'
import { cn, formatDate } from '../../lib/format'
import { useGuestSession } from '../../lib/session'
import { Button, Logo } from '../ui'

export function GuestLayout() {
  const session = useGuestSession()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const leave = useMutation({
    mutationFn: guest.exit,
    onSettled: () => {
      qc.removeQueries({ queryKey: ['guest'] })
      navigate('/guest/ended', { replace: true, state: { left: true } })
    },
  })
  const s = session.data
  const tab = ({ isActive }: { isActive: boolean }) =>
    cn('-mb-px whitespace-nowrap border-b-2 px-4 py-2.5 text-[15px]', isActive ? 'border-ember-600 font-semibold' : 'border-transparent text-muted hover:text-ink')
  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only-focusable fixed left-3 top-3 z-50 rounded bg-ink px-3 py-2 text-white">
        Skip to photos
      </a>
      <header className="border-b border-line bg-paper">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-3">
          <div className="min-w-0">
            <p className="flex items-center gap-1.5 text-xs text-muted">
              <Logo className="size-4" /> {APP_NAME}
            </p>
            <h1 className="truncate font-display text-xl font-semibold leading-tight sm:text-2xl">{s?.event.name}</h1>
            {s?.event.event_date && <p className="text-sm text-muted">{formatDate(s.event.event_date)}</p>}
          </div>
          <Button variant="secondary" size="sm" loading={leave.isPending} onClick={() => leave.mutate()}>
            Leave
          </Button>
        </div>
        <nav aria-label="Gallery sections" className="mx-auto flex max-w-6xl gap-1 overflow-x-auto overflow-y-hidden px-3">
          <NavLink to="/guest" end className={tab}>
            All photos
          </NavLink>
          {s?.face_search.available && (
            <NavLink to="/guest/find" className={tab}>
              Find my photos
            </NavLink>
          )}
          <NavLink to="/guest/favorites" className={tab}>
            Favourites
          </NavLink>
        </nav>
      </header>
      <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-6">
        <Outlet />
      </main>
      <footer className="border-t border-line py-5 text-center text-xs text-muted">
        <p className="mx-auto max-w-xl px-4">
          This gallery is private to people with the link. Face matching, if used, only searches this event and your selfie is never stored.
        </p>
      </footer>
    </div>
  )
}
