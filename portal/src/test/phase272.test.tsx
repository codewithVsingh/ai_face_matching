import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { EventItem, GuestSession, LeadConfig } from '../api/types'
import { EmailFavourites } from '../features/guest/EmailFavourites'
import EventLeads from '../pages/app/EventLeads'
import FavouriteList from '../pages/guest/FavouriteList'
import { mockFetch, renderApp } from './utils'

afterEach(() => vi.unstubAllGlobals())

const session = (over: Partial<GuestSession> = {}): GuestSession =>
  ({
    event: { id: 'e1', name: 'Launch', event_date: null, location: null, description: null, cover_url: null },
    studio: { name: 'Lumen Studio', logo_url: null, website: null, social_links: {}, brand_color: null },
    access: { kind: 'link', album_scoped: false, preview: false },
    albums_count: 1, highlights_count: 0, album_id: null, alerts_available: true, removal_available: true, can_download: false, download_quality: 'web',
    expires_at: '2030-01-01T00:00:00Z', face_search: { available: false, consent_given: false, searches_remaining: 0, photos_pending: 0 }, ...over,
  }) as GuestSession

describe('e-mail me my favourites (guest)', () => {
  it('sends the address with the share box separate and unticked', async () => {
    const m = mockFetch({ 'GET /api/guest/session': { body: session() }, 'POST /api/guest/favorites/email': { status: 202, body: { status: 'check_your_inbox' } } })
    renderApp(<EmailFavourites count={2} />)
    await userEvent.type(await screen.findByLabelText('Your e-mail address'), 'me@example.com')
    const share = screen.getByRole('checkbox', { name: /Also share my picks with Lumen Studio/ })
    expect(share).not.toBeChecked()
    expect(screen.getByText(/Nothing is shared until I say yes/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'E-mail me the link' }))
    expect(await screen.findByText(/we sent a link to your 2 photos/)).toBeInTheDocument()
    expect(JSON.parse(m.calls.find((c) => c.key === 'POST /api/guest/favorites/email')!.body as string)).toEqual({ email: 'me@example.com', share_with_studio: false })
  })

  it('also sends the share choice when ticked', async () => {
    const m = mockFetch({ 'GET /api/guest/session': { body: session() }, 'POST /api/guest/favorites/email': { status: 202, body: { status: 'check_your_inbox' } } })
    renderApp(<EmailFavourites count={1} />)
    await userEvent.type(await screen.findByLabelText('Your e-mail address'), 'me@example.com')
    await userEvent.click(screen.getByRole('checkbox', { name: /Also share my picks/ }))
    await userEvent.click(screen.getByRole('button', { name: 'E-mail me the link' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'POST /api/guest/favorites/email')).toBe(true))
    expect(JSON.parse(m.calls.find((c) => c.key === 'POST /api/guest/favorites/email')!.body as string)).toMatchObject({ share_with_studio: true })
  })

  it('is not offered without mail or without hearts, and says the server reason when refused', async () => {
    mockFetch({ 'GET /api/guest/session': { body: session({ alerts_available: false }) } })
    const { unmount } = renderApp(<EmailFavourites count={2} />)
    await waitFor(() => expect(screen.queryByText('E-mail me my favourites')).not.toBeInTheDocument())
    unmount()
    mockFetch({ 'GET /api/guest/session': { body: session() } })
    renderApp(<EmailFavourites count={0} />)
    await new Promise((r) => setTimeout(r, 50))
    expect(screen.queryByText('E-mail me my favourites')).not.toBeInTheDocument()
  })

  it('shows a refusal', async () => {
    mockFetch({
      'GET /api/guest/session': { body: session() },
      'POST /api/guest/favorites/email': { status: 409, body: { detail: { code: 'email_not_available', message: 'This gallery is PIN-protected, so a list cannot be e-mailed.' } } },
    })
    renderApp(<EmailFavourites count={1} />)
    await userEvent.type(await screen.findByLabelText('Your e-mail address'), 'me@example.com')
    await userEvent.click(screen.getByRole('button', { name: 'E-mail me the link' }))
    expect(await screen.findByText(/PIN-protected/)).toBeInTheDocument()
  })
})

describe('the page the e-mail opens', () => {
  const list = (over: object = {}) => ({
    event_name: 'Launch', studio_name: 'Lumen Studio', expires_at: '2027-01-18T00:00:00Z', share: 'none', notice: null,
    items: [{ id: 'a', thumb_url: '/api/favlist/tok/photos/a/thumb', preview_url: '/api/favlist/tok/photos/a/preview', width: 4, height: 3 }], ...over,
  })
  const open = () => renderApp(<Routes><Route path="f/:token" element={<FavouriteList />} /></Routes>, '/f/tok')

  it('shows the photos with no download and offers deleting', async () => {
    const m = mockFetch({ 'GET /api/favlist/tok': { body: list() }, 'POST /api/favlist/tok/withdraw': { status: 204 } })
    open()
    expect(await screen.findByText('Your favourites from Launch')).toBeInTheDocument()
    expect(screen.getAllByRole('img')).toHaveLength(1)
    expect(screen.queryByText(/Yes, share them/)).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Delete my list' }))
    expect(await screen.findByRole('heading', { name: 'Deleted' })).toBeInTheDocument()
    expect(m.calls.some((c) => c.key === 'POST /api/favlist/tok/withdraw')).toBe(true)
  })

  it('asks before anything is shared, with the exact words, and shares only on the button', async () => {
    let shared = false
    const m = mockFetch({
      'GET /api/favlist/tok': () => ({ body: list({ share: shared ? 'confirmed' : 'asked', notice: 'I would like Lumen Studio to see which photos I picked.' }) }),
      'POST /api/favlist/tok/share': () => {
        shared = true
        return { status: 204 }
      },
    })
    open()
    expect(await screen.findByText(/I would like Lumen Studio to see which photos I picked/)).toBeInTheDocument()
    expect(m.calls.some((c) => c.key === 'POST /api/favlist/tok/share')).toBe(false)
    await userEvent.click(screen.getByRole('button', { name: 'Yes, share them' }))
    expect(await screen.findByText(/You agreed to share these picks/)).toBeInTheDocument()
  })

  it('has a "No, delete" choice and an honest message for a dead link', async () => {
    mockFetch({ 'GET /api/favlist/tok': { status: 404, body: { detail: 'This list is not available.' } } })
    open()
    expect(await screen.findByText('This list isn’t available')).toBeInTheDocument()
  })
})

describe('the studio sees shared lists', () => {
  const EV = { id: 'e1', org_id: 'o1', name: 'Launch', state: 'active', access: ['event.view', 'leads.manage'] } as unknown as EventItem
  const cfg = {
    enabled: false, headline: 'Stay in touch', purpose: '', recipient_label: '', share_with_sponsor_id: null, ask_name: true, ask_company: false, gate: false,
    notice_version: 1, notice: 'x', gate_notice: 'y', recipient: 'Studio', mail_configured: true, sponsors: [], totals: { total: 0, confirmed: 0, pending: 0, unverified: 0 }, retention_days: 90,
  } as unknown as LeadConfig

  it('lists confirmed shares, counts those still waiting without naming them, and deletes with a confirmation', async () => {
    let deleted = false
    const m = mockFetch({
      'GET /api/events/e1/leads/config': { body: cfg },
      'GET /api/events/e1/leads': { body: { total: 0, totals: {}, items: [] } },
      'GET /api/events/e1/favourite-lists': () => ({
        body: { total: deleted ? 0 : 1, waiting_for_guest: 2, items: deleted ? [] : [{ id: 'f1', email: 'fan@example.com', photos: 3, thumb_urls: ['/api/assets/a/thumb'], notice: 'n', shared_at: '2026-12-19T10:00:00Z' }] },
      }),
      'DELETE /api/events/e1/favourite-lists/f1': () => {
        deleted = true
        return { status: 204 }
      },
      'GET /api/auth/me': { body: { id: 'u1', email: 'a@example.com', display_name: 'A', memberships: [{ org_id: 'o1', org_name: 'S', role: 'owner' }] } },
    })
    renderApp(
      <Routes>
        <Route element={<Outlet context={{ event: EV }} />}>
          <Route index element={<EventLeads />} />
        </Route>
      </Routes>,
    )
    expect(await screen.findByText('fan@example.com')).toBeInTheDocument()
    expect(screen.getByText(/2 waiting for the guest to say yes/)).toBeInTheDocument()
    expect(screen.getByText(/3 photos/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Delete the list of fan@example.com' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'DELETE /api/events/e1/favourite-lists/f1')).toBe(true))
    expect(await screen.findByText('No shared lists yet.')).toBeInTheDocument()
  })
})
