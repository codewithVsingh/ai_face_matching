import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { EventAccess, EventItem } from '../api/types'
import { AccessChips } from '../features/events/AccessChips'
import { fromDateInput, randomPin, toDateInput, AccessControlsCard } from '../features/sharing/AccessControlsCard'
import { useDownloadPin } from '../features/guest/DownloadPin'
import { queryClient } from '../lib/session'
import GuestEnter from '../pages/guest/GuestEnter'
import { mockFetch, renderApp } from './utils'

beforeEach(() => queryClient.clear())
afterEach(() => vi.unstubAllGlobals())

const session = (over: object = {}) => ({
  event: { id: 'e1', name: 'Wedding', event_date: null, location: null, description: null, cover_url: null },
  studio: { name: 'Test Studio', logo_url: null, website: null, social_links: {}, brand_color: null },
  access: { kind: 'invite', album_scoped: false, preview: false },
  albums_count: 1,
  highlights_count: 0,
  album_id: null,
  can_download: true,
  download_quality: 'web',
  expires_at: '2030-01-01T00:00:00Z',
  face_search: { available: false, consent_given: false, searches_remaining: 0, photos_pending: 0 },
  ...over,
})

describe('guest entry with a gallery PIN', () => {
  const ui = (
    <Routes>
      <Route path="/g/:token" element={<GuestEnter />} />
      <Route path="/guest" element={<p>THE GALLERY</p>} />
    </Routes>
  )

  it('asks for the PIN, says when it is wrong and enters with the right one', async () => {
    const m = mockFetch({
      'POST /api/guest/enter': ({ body }) => {
        const pin = JSON.parse(body as string).pin
        if (!pin) return { status: 401, body: { detail: { code: 'pin_required', message: 'x' } } }
        if (pin !== '4821') return { status: 401, body: { detail: { code: 'wrong_view_pin', message: 'x' } } }
        return { body: session() }
      },
    })
    renderApp(ui, '/g/tok-12345678')
    expect(await screen.findByRole('heading', { name: /enter the gallery pin/i })).toBeInTheDocument()
    const open = screen.getByRole('button', { name: /open gallery/i })
    expect(open).toBeDisabled() // fewer than four digits
    await userEvent.type(screen.getByLabelText('PIN'), '12ab34')
    expect(screen.getByLabelText('PIN')).toHaveValue('1234') // digits only
    await userEvent.click(open)
    expect(await screen.findByText(/isn’t right/i)).toBeInTheDocument()
    await userEvent.clear(screen.getByLabelText('PIN'))
    await userEvent.type(screen.getByLabelText('PIN'), '4821')
    await userEvent.click(screen.getByRole('button', { name: /open gallery/i }))
    expect(await screen.findByText('THE GALLERY')).toBeInTheDocument()
    expect(JSON.parse(m.calls.at(-1)!.body as string)).toEqual({ token: 'tok-12345678', pin: '4821' })
  })

  it('tells a guest the gallery has expired', async () => {
    mockFetch({ 'POST /api/guest/enter': { status: 410, body: { detail: { code: 'gallery_expired', message: 'x' } } } })
    renderApp(ui, '/g/tok-12345678')
    expect(await screen.findByRole('heading', { name: /gallery has expired/i })).toBeInTheDocument()
  })

  it('says too many tries plainly', async () => {
    mockFetch({ 'POST /api/guest/enter': { status: 429, body: { detail: 'Too many attempts. Try again later.' } } })
    renderApp(ui, '/g/tok-12345678')
    expect(await screen.findByText(/too many attempts/i)).toBeInTheDocument()
  })
})

describe('the download PIN', () => {
  function Probe({ onRun }: { onRun: () => void }) {
    const pin = useDownloadPin()
    return (
      <>
        <button onClick={() => pin.guard(onRun)}>Download</button>
        {pin.dialog}
      </>
    )
  }

  it('runs the download at once when no PIN is needed', async () => {
    mockFetch({ 'GET /api/guest/session': { body: session({ download_pin_required: false }) } })
    const run = vi.fn()
    renderApp(<Probe onRun={run} />)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Download' })).toBeEnabled())
    await new Promise((r) => setTimeout(r, 30))
    await userEvent.click(screen.getByRole('button', { name: 'Download' }))
    expect(run).toHaveBeenCalledTimes(1)
  })

  it('asks for the PIN first, then runs the download once it is right', async () => {
    const m = mockFetch({
      'GET /api/guest/session': { body: session({ download_pin_required: true }) },
      'POST /api/guest/download-pin': ({ body }) =>
        JSON.parse(body as string).pin === '7390'
          ? { body: session({ download_pin_required: false }) }
          : { status: 401, body: { detail: { code: 'wrong_download_pin', message: 'x' } } },
    })
    const run = vi.fn()
    renderApp(<Probe onRun={run} />)
    await waitFor(() => expect(m.calls.some((c) => c.key === 'GET /api/guest/session')).toBe(true))
    await new Promise((r) => setTimeout(r, 30))
    await userEvent.click(screen.getByRole('button', { name: 'Download' }))
    expect(run).not.toHaveBeenCalled()
    const dialog = await screen.findByRole('dialog', { name: /download pin/i })
    await userEvent.type(within(dialog).getByLabelText('Download PIN'), '0000')
    await userEvent.click(within(dialog).getByRole('button', { name: /unlock downloads/i }))
    expect(await within(dialog).findByText(/isn’t right/i)).toBeInTheDocument()
    expect(run).not.toHaveBeenCalled()
    await userEvent.clear(within(dialog).getByLabelText('Download PIN'))
    await userEvent.type(within(dialog).getByLabelText('Download PIN'), '7390')
    await userEvent.click(within(dialog).getByRole('button', { name: /unlock downloads/i }))
    await waitFor(() => expect(run).toHaveBeenCalledTimes(1))
  })
})

describe('the studio access card', () => {
  const access = (over: Partial<EventAccess> = {}): EventAccess => ({
    view_pin: null,
    download_pin: null,
    gallery_expires_at: null,
    view_only: false,
    ...over,
  })

  it('saves only what changed, with a random PIN and a closing day', async () => {
    let put: unknown = null
    mockFetch({
      'GET /api/events/e1/access': { body: access() },
      'PUT /api/events/e1/access': ({ body }) => {
        put = JSON.parse(body as string)
        return { body: access({ view_pin: '4821', view_only: true, gallery_expires_at: '2031-01-31T18:29:00Z' }) }
      },
    })
    renderApp(<AccessControlsCard event={{ id: 'e1' }} />)
    const save = await screen.findByRole('button', { name: /save access settings/i })
    expect(save).toBeDisabled()
    await userEvent.type(screen.getByLabelText('PIN to open the gallery'), '4821')
    await userEvent.click(screen.getByRole('switch', { name: 'View only' }))
    await userEvent.type(screen.getByLabelText('Gallery closes on'), '2031-01-31')
    expect(save).toBeEnabled()
    await userEvent.click(save)
    await waitFor(() => expect(put).not.toBeNull())
    const body = put as Record<string, unknown>
    expect(Object.keys(body).sort()).toEqual(['gallery_expires_at', 'view_only', 'view_pin'])
    expect(body.view_pin).toBe('4821')
    expect(body.view_only).toBe(true)
    expect(String(body.gallery_expires_at)).toMatch(/^2031-01-3[01]T/)
  })

  it('refuses a short PIN before sending anything', async () => {
    const m = mockFetch({ 'GET /api/events/e1/access': { body: access() } })
    renderApp(<AccessControlsCard event={{ id: 'e1' }} />)
    await userEvent.type(await screen.findByLabelText('PIN to open the gallery'), '12')
    expect(screen.getByText('A PIN is 4 to 8 digits.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /save access settings/i })).toBeDisabled()
    expect(m.calls.filter((c) => c.key.startsWith('PUT'))).toHaveLength(0)
  })

  it('is honest that a PIN is not strong security and view only cannot stop a screenshot', async () => {
    mockFetch({ 'GET /api/events/e1/access': { body: access() } })
    renderApp(<AccessControlsCard event={{ id: 'e1' }} />)
    expect(await screen.findByText(/not strong security/i)).toBeInTheDocument()
    expect(screen.getByText(/cannot stop a screenshot/i)).toBeInTheDocument()
  })

  it('date helpers close the gallery at the end of the chosen day and round-trip', () => {
    const iso = fromDateInput('2031-01-31')!
    expect(new Date(iso).getHours()).toBe(23)
    expect(toDateInput(iso)).toBe('2031-01-31')
    expect(fromDateInput('')).toBeNull()
    expect(toDateInput(null)).toBe('')
    expect(randomPin()).toMatch(/^\d{4}$/)
  })
})

describe('the access chips on a gallery card', () => {
  const ev = (over: Partial<EventItem> = {}) => ({ id: 'g1', name: 'G', ...over }) as EventItem

  it('shows nothing for a gallery with no access settings', () => {
    renderApp(<AccessChips ev={ev()} />)
    expect(screen.queryByLabelText('Access settings')).not.toBeInTheDocument()
  })

  it('shows the closing date, view only and the PINs with a copy button', async () => {
    const write = vi.fn()
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText: write } })
    renderApp(
      <AccessChips
        ev={ev({ gallery_expires_at: '2099-01-31T18:29:00Z', view_only: true, has_view_pin: true, view_pin: '4821', has_download_pin: true, download_pin: '7390' })}
      />,
    )
    expect(screen.getByText(/Closes/)).toBeInTheDocument()
    expect(screen.getByText('View only')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /copy download pin 7390/i }))
    expect(write).toHaveBeenCalledWith('7390')
  })

  it('says a PIN is set without revealing it to members who may not see it', () => {
    renderApp(<AccessChips ev={ev({ has_view_pin: true, view_pin: null })} />)
    expect(screen.getByText('Open PIN set')).toBeInTheDocument()
    expect(screen.queryByText(/\d{4}/)).not.toBeInTheDocument()
  })

  it('marks a past closing date as expired', () => {
    renderApp(<AccessChips ev={ev({ gallery_expires_at: '2020-01-01T00:00:00Z' })} />)
    expect(screen.getByText(/Expired/)).toBeInTheDocument()
  })
})
