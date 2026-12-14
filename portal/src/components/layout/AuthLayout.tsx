import { Outlet } from 'react-router'
import { APP_NAME, SITE_URL } from '../../lib/brand'
import { Logo } from '../ui'

/**
 * The frame around sign-in, sign-up and "page not found". Deliberately bare: the marketing pages
 * live in the separate website project, so the only way out of here is a plain link back to it.
 */
export function AuthLayout() {
  return (
    <div className="flex min-h-dvh flex-col">
      <a href="#main" className="sr-only-focusable fixed left-3 top-3 z-50 rounded bg-ink px-3 py-2 text-white">
        Skip to content
      </a>
      <header className="border-b border-line/70">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4">
          <span className="flex items-center gap-2.5 font-display text-xl font-semibold">
            <Logo />
            {APP_NAME}
          </span>
          <a href={SITE_URL} className="rounded-lg px-3 py-2 text-[15px] hover:bg-ink/5">
            <span aria-hidden="true">← </span>Back to website
          </a>
        </div>
      </header>
      <main id="main" className="flex-1">
        <Outlet />
      </main>
      <footer className="border-t border-line/70 py-6 text-sm text-muted">
        <p className="mx-auto max-w-6xl px-4">Guests don’t need an account: open the link or QR code your photographer shared.</p>
      </footer>
    </div>
  )
}
