import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'
import { SITE_URL } from '../lib/brand'
import { mockFetch, renderApp } from './utils'

afterEach(() => vi.unstubAllGlobals())

const me = { id: 'u', email: 'a@b.co', display_name: 'Asha', memberships: [] }
const unauth = { status: 401, body: { detail: 'Not authenticated' } }

/** The portal is the product only: the marketing pages live in the separate website project. */
describe('portal entry points', () => {
  it('sends a signed-out visitor from the bare address to the sign-in form', async () => {
    mockFetch({ 'GET /api/auth/me': unauth })
    renderApp(<AppRoutes />, '/')
    expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeInTheDocument()
  })

  it('sends a signed-in photographer from the bare address to the dashboard', async () => {
    mockFetch({ 'GET /api/auth/me': { body: me }, 'GET /api/events': { body: [] } })
    renderApp(<AppRoutes />, '/')
    expect(await screen.findByRole('heading', { name: 'Welcome to your studio' })).toBeInTheDocument()
  })

  it('carries no marketing content on the sign-in and sign-up pages', async () => {
    mockFetch({ 'GET /api/auth/me': unauth })
    renderApp(<AppRoutes />, '/register')
    expect(await screen.findByRole('heading', { name: 'Create your account' })).toBeInTheDocument()
    expect(screen.queryByText(/how it works/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/every guest finds their photos/i)).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /get started/i })).not.toBeInTheDocument()
  })

  it('links back to the website from the auth pages and from "not found"', async () => {
    mockFetch({ 'GET /api/auth/me': unauth })
    renderApp(<AppRoutes />, '/login')
    expect(await screen.findByRole('link', { name: /back to website/i })).toHaveAttribute('href', SITE_URL)
  })

  it('shows "not found" for an unknown address, still inside the bare frame', async () => {
    mockFetch({ 'GET /api/auth/me': unauth })
    renderApp(<AppRoutes />, '/pricing')
    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /back to website/i })).toHaveAttribute('href', SITE_URL)
  })

  it('signing out lands on the sign-in form, not on a marketing page', async () => {
    let signedIn = true
    mockFetch({
      'GET /api/auth/me': () => (signedIn ? { body: me } : unauth),
      'GET /api/events': { body: [] },
      'POST /api/auth/logout': () => {
        signedIn = false
        return { status: 204 }
      },
    })
    renderApp(<AppRoutes />, '/app')
    await userEvent.click(await screen.findByRole('button', { name: /Account menu/ }))
    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
    expect(await screen.findByRole('heading', { name: 'Welcome back' })).toBeInTheDocument()
  })

  it('leaves the guest entry address alone', async () => {
    mockFetch({ 'GET /api/auth/me': unauth, 'GET /api/guest/consent-notice': { body: {} }, 'POST /api/guest/enter': { status: 404, body: { detail: 'x' } } })
    renderApp(<AppRoutes />, '/g/some-secret')
    expect(await screen.findByRole('heading', { name: /this link isn.t working/i })).toBeInTheDocument()
  })
})
