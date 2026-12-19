import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { EventItem, GrantCreated, GuestSession } from '../api/types'
import { guestNav } from '../components/layout/GuestLayout'
import EventSharing from '../pages/app/EventSharing'
import EventReview from '../pages/app/EventReview'
import GuestUpload from '../pages/guest/GuestUpload'
import { mockFetch, renderApp } from './utils'

afterEach(() => vi.unstubAllGlobals())

const event = { id: 'e1', org_id: 'o1', name: 'Wedding', event_date: null, state: 'active', face_search_enabled: true, watermark_text: null, created_at: '2026-12-01T00:00:00Z', asset_count: 3 } as EventItem
const link = (over: Partial<GrantCreated> = {}): GrantCreated => ({
  id: 'g1', event_id: 'e1', kind: 'invite', label: 'Family', album_id: null, can_download: false, download_quality: 'web', expires_at: null, revoked_at: null,
  created_at: '2026-12-01T00:00:00Z', active_sessions: 0, visits: 0, searches: 0, last_visit_at: null, token: 'tok', path: '/g/tok', url: 'http://localhost/g/tok', ...over,
})
const Shell = ({ children }: { children: React.ReactNode }) => (
  <Routes>
    <Route element={<Outlet context={{ event }} />}>
      <Route index element={children} />
    </Route>
  </Routes>
)
const sharingRoutes = {
  'GET /api/events/e1/albums': { body: [] },
  'GET /api/events/e1/guest-activity': { body: { guest_sessions: 0, active_guest_sessions: 0, searches: 0, consents_active: 0, consents_withdrawn: 0 } },
}

describe('the link switch for guest photos', () => {
  it('starts off in a new link and is sent when ticked', async () => {
    const m = mockFetch({ ...sharingRoutes, 'GET /api/events/e1/grants': { body: [] }, 'POST /api/events/e1/grants': { status: 201, body: link({ can_upload: true }) } })
    renderApp(<Shell><EventSharing /></Shell>)
    await userEvent.click(await screen.findByRole('button', { name: 'Create your first link' }))
    const box = screen.getByRole('checkbox', { name: /let guests add their own photos/i })
    expect(box).not.toBeChecked()
    await userEvent.click(box)
    await userEvent.click(screen.getByRole('button', { name: 'Create link' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'POST /api/events/e1/grants')).toBe(true))
    expect(JSON.parse(m.calls.find((c) => c.key === 'POST /api/events/e1/grants')!.body as string)).toMatchObject({ can_upload: true })
  })

  it('is a switch on an existing link, not offered on a one-photo link', async () => {
    const patches: unknown[] = []
    mockFetch({
      ...sharingRoutes,
      'GET /api/events/e1/grants': { body: [link(), link({ id: 'g2', label: 'One photo', asset_id: 'a1' })] },
      'PATCH /api/grants/g1': ({ body }: { body: unknown }) => {
        patches.push(JSON.parse(String(body)))
        return { body: link({ can_upload: true }) }
      },
    } as never)
    renderApp(<Shell><EventSharing /></Shell>)
    const sw = await screen.findByRole('switch', { name: 'Let guests add photos for Family' })
    expect(sw).toHaveAttribute('aria-checked', 'false')
    expect(screen.queryByRole('switch', { name: /Let guests add photos for One photo/ })).not.toBeInTheDocument()
    await userEvent.click(sw)
    await waitFor(() => expect(patches).toEqual([{ can_upload: true }]))
  })
})

describe('the guest page for adding photos', () => {
  const session = (over: Partial<GuestSession> = {}): GuestSession =>
    ({
      event: { id: 'e1', name: 'Launch', event_date: null, location: null, description: null, cover_url: null },
      studio: { name: 'Lumen Studio', logo_url: null, website: null, social_links: {}, brand_color: null },
      access: { kind: 'link', album_scoped: false, preview: false },
      albums_count: 1, highlights_count: 0, album_id: null, alerts_available: false, removal_available: true, can_download: false, download_quality: 'web',
      expires_at: '2030-01-01T00:00:00Z', face_search: { available: false, consent_given: false, searches_remaining: 0, photos_pending: 0 }, upload_allowed: true, ...over,
    }) as GuestSession

  it('lists Add photos in the menu only when the link allows it', () => {
    expect(guestNav(session()).map((i) => i.label)).toContain('Add photos')
    expect(guestNav(session({ upload_allowed: false })).map((i) => i.label)).not.toContain('Add photos')
  })

  it('asks for the sentence first, then sends each photo and says the host will review them', async () => {
    const m = mockFetch({ 'GET /api/guest/session': { body: session() }, 'POST /api/guest/uploads': { status: 201, body: { accepted: true } } })
    renderApp(<GuestUpload />)
    const choose = await screen.findByRole('button', { name: 'Choose photos' })
    expect(choose).toBeDisabled()
    await userEvent.click(screen.getByRole('checkbox', { name: /I took these photos/ }))
    expect(choose).toBeEnabled()
    await userEvent.upload(screen.getByLabelText('Choose photos'), [new File(['a'], 'a.jpg', { type: 'image/jpeg' }), new File(['b'], 'b.jpg', { type: 'image/jpeg' })])
    expect(await screen.findByText(/The host will review your photos/)).toBeInTheDocument()
    expect(m.calls.filter((c) => c.key === 'POST /api/guest/uploads')).toHaveLength(2)
    expect(screen.getAllByText('Sent for review')).toHaveLength(2)
  })

  it('shows a refusal per photo without hiding the ones that went through', async () => {
    let n = 0
    mockFetch({
      'GET /api/guest/session': { body: session() },
      'POST /api/guest/uploads': () => (++n === 1 ? { status: 201, body: { accepted: true } } : { status: 409, body: { detail: 'This gallery is not taking more photos.' } }),
    })
    renderApp(<GuestUpload />)
    await userEvent.click(await screen.findByRole('checkbox', { name: /I took these photos/ }))
    await userEvent.upload(screen.getByLabelText('Choose photos'), [new File(['a'], 'a.jpg', { type: 'image/jpeg' }), new File(['b'], 'b.jpg', { type: 'image/jpeg' })])
    expect(await screen.findByText('This gallery is not taking more photos.')).toBeInTheDocument()
    expect(screen.getByText('Sent for review')).toBeInTheDocument()
  })

  it('says so when this link does not take photos', async () => {
    mockFetch({ 'GET /api/guest/session': { body: session({ upload_allowed: false }) } })
    renderApp(<GuestUpload />)
    expect(await screen.findByText('This link does not take photos.')).toBeInTheDocument()
  })
})

describe('the approval queue names the link a guest photo came through', () => {
  it('shows the link label and explains that guest photos always wait', async () => {
    mockFetch({
      'GET /api/events/e1/review': {
        body: { enabled: false, pending: 1, items: [{ id: 'p1', filename: 'dance.jpg', thumb_url: '/api/assets/p1/thumb', uploaded_by: 'Guest upload (Family)', uploaded_at: '2026-12-19T10:00:00Z', status: 'ready' }] },
      },
    })
    renderApp(<Shell><EventReview /></Shell>)
    expect(await screen.findByText(/Guest upload \(Family\)/)).toBeInTheDocument()
    expect(screen.getByText(/Photos guests add always wait here/)).toBeInTheDocument()
  })
})
