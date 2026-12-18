/** Phase 23: a studio's own domain (the portfolio is the whole site) and the Address card's honest states. */
import { screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { AppRoutes } from '../App'
import { ownDomainSlug } from '../features/portfolio/ownDomain'
import { mockFetch, renderApp } from './utils'

afterEach(() => {
  document.head.querySelectorAll('meta[name="afm-portfolio"]').forEach((n) => n.remove())
})

function mark(slug: string) {
  const m = document.createElement('meta')
  m.name = 'afm-portfolio'
  m.content = slug
  document.head.appendChild(m)
}

describe('own domain', () => {
  it('reads the marker the server writes, and nothing else', () => {
    expect(ownDomainSlug()).toBeNull()
    mark('  asha-light ')
    expect(ownDomainSlug()).toBe('asha-light')
  })

  it('shows the portfolio at the root of the host, without the dashboard or a sign-in', async () => {
    mark('asha-light')
    const { calls } = mockFetch({
      'GET /api/portfolio/asha-light': { status: 404, body: { detail: 'Portfolio not found' } },
    })
    renderApp(<AppRoutes />, '/')
    expect(await screen.findByText('This page is not available')).toBeInTheDocument()
    expect(calls.some((c) => c.key.includes('/api/portfolio/asha-light'))).toBe(true)
    expect(calls.some((c) => c.key.includes('/api/auth') || c.key.includes('/api/me'))).toBe(false)
  })

  it('also answers on other paths of that host with the same page', async () => {
    mark('asha-light')
    mockFetch({ 'GET /api/portfolio/asha-light': { status: 404, body: { detail: 'Portfolio not found' } } })
    renderApp(<AppRoutes />, '/login')
    expect(await screen.findByText('This page is not available')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /sign in/i })).toBeNull()
  })
})
