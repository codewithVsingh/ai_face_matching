import { Link, Outlet } from 'react-router'
import { APP_NAME } from '../../lib/brand'
import { useMe } from '../../lib/session'
import { buttonClass } from '../ui'
import { Logo } from '../ui'

export function MarketingLayout() {
  const me = useMe()
  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only-focusable fixed left-3 top-3 z-50 rounded bg-ink px-3 py-2 text-white">
        Skip to content
      </a>
      <header className="border-b border-line/70">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4">
          <Link to="/" className="flex items-center gap-2.5 font-display text-xl font-semibold">
            <Logo />
            {APP_NAME}
          </Link>
          <nav aria-label="Main" className="flex items-center gap-1 text-[15px]">
            <a href="/#how" className="hidden rounded-lg px-3 py-2 hover:bg-ink/5 sm:block">
              How it works
            </a>
            <a href="/#privacy" className="hidden rounded-lg px-3 py-2 hover:bg-ink/5 sm:block">
              Privacy
            </a>
            {me.data ? (
              <Link to="/app" className={buttonClass('primary', 'sm')}>
                Open dashboard
              </Link>
            ) : (
              <>
                <Link to="/login" className={buttonClass('ghost', 'sm')}>
                  Sign in
                </Link>
                <Link to="/register" className={buttonClass('primary', 'sm')}>
                  Get started
                </Link>
              </>
            )}
          </nav>
        </div>
      </header>
      <main id="main" className="flex-1">
        <Outlet />
      </main>
      <footer className="border-t border-line/70 py-8 text-sm text-muted">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4">
          <p>
            {APP_NAME} is a learning/portfolio project. Face matching is optional, consent-based and limited to a single event.
          </p>
          <p>Guests: open the link or QR code your photographer shared.</p>
        </div>
      </footer>
    </div>
  )
}
