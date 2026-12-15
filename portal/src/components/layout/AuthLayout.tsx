import { Outlet } from 'react-router'
import { APP_NAME, SITE_URL } from '../../lib/brand'
import { Icon, Logo } from '../ui'

export function AuthLayout() {
  return (
    <div className="auth-layout">
      <a
        href="#main"
        className="sr-only-focusable fixed left-3 top-3 z-50 rounded bg-ink px-3 py-2 text-white"
      >
        Skip to content
      </a>
      <header className="auth-header">
        <a href={SITE_URL} className="workspace-brand">
          <Logo />
          {APP_NAME}
        </a>
        <a href={SITE_URL} className="auth-back">
          Back to website <span aria-hidden="true">↗</span>
        </a>
      </header>
      <main id="main" className="auth-main">
        <aside className="auth-story">
          <span className="auth-eyebrow">YOUR PHOTOGRAPHY. BEAUTIFULLY CONNECTED.</span>
          <h2>
            Behind every
            <br />
            great gallery,
            <br />
            <span>there’s you.</span>
          </h2>
          <p>A considered workspace for everything that happens after the shutter.</p>
          <div className="auth-art" aria-hidden="true">
            <div className="auth-art-card art-card-back">
              <Icon name="photo" />
            </div>
            <div className="auth-art-card art-card-front">
              <div className="art-image">
                <Icon name="photo" />
              </div>
              <div className="art-lines">
                <i />
                <i />
              </div>
              <span className="art-share">
                <Icon name="share" />
              </span>
            </div>
            <span className="art-dot art-dot-one" />
            <span className="art-dot art-dot-two" />
          </div>
          <ol className="auth-workflow">
            <li>
              <Icon name="upload" />
              Upload
            </li>
            <li>
              <Icon name="folder" />
              Organise
            </li>
            <li>
              <Icon name="share" />
              Share
            </li>
          </ol>
        </aside>
        <div className="auth-form-region">
          <Outlet />
        </div>
      </main>
      <footer className="auth-footer">
        <Icon name="lock" />
        <p>
          Here for your photos? Open the link or QR code your photographer shared. Guests don’t need an
          account.
        </p>
      </footer>
    </div>
  )
}
