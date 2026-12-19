import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { EventItem, GuestSession, LeadConfig } from '../api/types'
import { GuestLayout } from '../components/layout/GuestLayout'
import { PhotoInterest } from '../features/analytics/PhotoInterest'
import EventLeads from '../pages/app/EventLeads'
import { mockFetch, renderApp } from './utils'

afterEach(() => {
  vi.unstubAllGlobals()
  document.head.querySelectorAll('link[rel=manifest]').forEach((n) => n.remove())
})

const EV = { id: 'e1', org_id: 'o1', name: 'Launch', state: 'active', access: ['event.view', 'leads.manage', 'analytics.view'] } as unknown as EventItem
const inEvent = (el: React.ReactElement) => (
  <Routes>
    <Route element={<Outlet context={{ event: EV }} />}>
      <Route index element={el} />
    </Route>
  </Routes>
)

describe('photos guests loved', () => {
  const page = (items: object[]) => ({ body: { total_photos: items.length, total_hearts: 5, total_downloads: 2, items } })
  const row = (id: string, hearts: number, downloads: number) => ({ asset_id: id, original_filename: `${id}.jpg`, thumb_url: `/api/assets/${id}/thumb`, hearts, downloads, hidden: false })

  it('lists photos with their counts, re-sorts on request, and offers the file', async () => {
    const seen: string[] = []
    mockFetch({
      'GET /api/events/e1/photo-interest': ({ url }: { url: string }) => {
        seen.push(url)
        return url.includes('sort=downloads') ? page([row('b', 1, 2)]) : page([row('a', 4, 0), row('b', 1, 2)])
      },
    })
    renderApp(<PhotoInterest eventId="e1" />)
    const list = await screen.findByRole('list', { name: 'Most loved photos' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(2)
    expect(within(list).getByLabelText('4 hearts')).toBeInTheDocument()
    expect(screen.getByText(/5 hearts and 2 downloads across 2 photos/)).toBeInTheDocument()
    expect(screen.getByText(/no guest is named or followed/i)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Export photo list/ })).toHaveAttribute('href', '/api/events/e1/photo-interest.csv?sort=hearts')
    await userEvent.click(screen.getByRole('button', { name: 'Most downloaded' }))
    await waitFor(() => expect(seen.some((u) => u.includes('sort=downloads'))).toBe(true))
    await waitFor(() => expect(within(screen.getByRole('list', { name: 'Most loved photos' })).getAllByRole('listitem')).toHaveLength(1))
    expect(screen.getByRole('link', { name: /Export photo list/ })).toHaveAttribute('href', '/api/events/e1/photo-interest.csv?sort=downloads')
  })

  it('says plainly when nothing has been counted', async () => {
    mockFetch({ 'GET /api/events/e1/photo-interest': { body: { total_photos: 0, total_hearts: 0, total_downloads: 0, items: [] } } })
    renderApp(<PhotoInterest eventId="e1" />)
    expect(await screen.findByText('Nothing counted yet')).toBeInTheDocument()
  })
})

describe('the gate setting and the registrations list', () => {
  const cfg = (over: Partial<LeadConfig> = {}): LeadConfig => ({
    enabled: true, headline: 'Stay in touch', purpose: '', recipient_label: '', share_with_sponsor_id: null, ask_name: true, ask_company: false, gate: false,
    notice_version: 1, notice: 'I agree that Studio may contact me.', gate_notice: 'I give my name and e-mail address to open this gallery.', recipient: 'Studio',
    mail_configured: false, sponsors: [], totals: { total: 2, confirmed: 0, pending: 0, unverified: 2 }, retention_days: 90, ...over,
  })

  it('saves the gate, and shows who may be contacted', async () => {
    const m = mockFetch({
      'GET /api/events/e1/leads/config': { body: cfg() },
      'PUT /api/events/e1/leads/config': { body: cfg({ gate: true, notice_version: 2 }) },
      'GET /api/events/e1/leads': {
        body: {
          total: 2, totals: { total: 2 },
          items: [
            { id: 'l1', name: 'A', email: 'a@example.com', company: null, state: 'unverified', notice_version: 1, source: 'gate', marketing_ok: false, created_at: '2026-12-19T10:00:00Z', confirmed_at: null },
            { id: 'l2', name: 'B', email: 'b@example.com', company: null, state: 'unverified', notice_version: 1, source: 'card', marketing_ok: true, created_at: '2026-12-19T10:00:00Z', confirmed_at: null },
          ],
        },
      },
      'GET /api/auth/me': { body: { id: 'u1', email: 'a@example.com', display_name: 'A', memberships: [{ org_id: 'o1', org_name: 'S', role: 'owner' }] } },
    })
    renderApp(inEvent(<EventLeads />))
    expect(await screen.findByText('No (gave details to open the gallery)')).toBeInTheDocument()
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Ask before the gallery opens' }))
    expect(screen.getByText('(to open the gallery)')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'PUT /api/events/e1/leads/config')).toBe(true))
    expect(JSON.parse(m.calls.find((c) => c.key === 'PUT /api/events/e1/leads/config')!.body as string)).toMatchObject({ gate: true, enabled: true })
  })
})

describe('the gate on the guest side', () => {
  const session = (over: Partial<GuestSession> = {}): GuestSession =>
    ({
      event: { id: 'e1', name: 'Launch', event_date: null, location: null, description: null, cover_url: null },
      studio: { name: 'Lumen Studio', logo_url: null, website: null, social_links: {}, brand_color: null },
      access: { kind: 'link', album_scoped: false, preview: false },
      albums_count: 1, highlights_count: 0, album_id: null, alerts_available: false, removal_available: true, can_download: false, download_quality: 'web',
      expires_at: '2030-01-01T00:00:00Z', face_search: { available: false, consent_given: false, searches_remaining: 0, photos_pending: 0 }, lead_gate: true, ...over,
    }) as GuestSession
  const card = { headline: 'Stay in touch', notice: 'I agree that Lumen may contact me.', notice_version: 3, ask_name: true, ask_company: false, recipient: 'Lumen', shared_with: null, gate: true, gate_notice: 'I give my name and e-mail address to open this gallery.', verification: 'none', preview: false }

  it('shows the form instead of the gallery, makes marketing a separate unticked box, and opens after sending', async () => {
    let open = false
    const m = mockFetch({
      'GET /api/guest/session': () => ({ body: session({ lead_gate: !open }) }),
      'GET /api/guest/corporate': { body: { sponsors: [], lead: card } },
      'POST /api/guest/lead': () => {
        open = true
        return { status: 201, body: { received: true, verification: 'none' } }
      },
    })
    renderApp(
      <Routes>
        <Route path="/guest" element={<GuestLayout />}>
          <Route index element={<p>HOME</p>} />
        </Route>
      </Routes>,
      '/guest',
    )
    expect(await screen.findByRole('heading', { name: 'Open the gallery' })).toBeInTheDocument()
    expect(screen.queryByText('HOME')).not.toBeInTheDocument()
    const send = screen.getByRole('button', { name: 'Open the gallery' })
    expect(send).toBeDisabled()
    await userEvent.type(screen.getByLabelText('Your e-mail address'), 'guest@example.com')
    expect(send).toBeDisabled() // the opening sentence has to be ticked
    await userEvent.click(screen.getByRole('checkbox', { name: /to open this gallery/ }))
    const marketing = screen.getByRole('checkbox', { name: /may contact me/ })
    expect(marketing).not.toBeChecked()
    expect(screen.getByText(/leave it empty and you still see all the photos/i)).toBeInTheDocument()
    await userEvent.click(send)
    await waitFor(() => expect(m.calls.some((c) => c.key === 'POST /api/guest/lead')).toBe(true))
    expect(JSON.parse(m.calls.find((c) => c.key === 'POST /api/guest/lead')!.body as string)).toMatchObject({ email: 'guest@example.com', consent: true, marketing: false, notice_version: 3 })
    expect(await screen.findByText('HOME')).toBeInTheDocument()
  })
})
