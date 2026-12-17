import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { EventItem, GrantCreated } from '../api/types'
import EventSharing from '../pages/app/EventSharing'
import { mockFetch, renderApp } from './utils'

afterEach(() => vi.unstubAllGlobals())

const event: EventItem = {
  id: 'e1',
  org_id: 'o1',
  name: 'Wedding',
  event_date: null,
  state: 'active',
  face_search_enabled: true,
  watermark_text: null,
  created_at: '2026-12-01T00:00:00Z',
  asset_count: 3,
}

const created = (over: Partial<GrantCreated> = {}): GrantCreated => ({
  id: 'g1',
  event_id: 'e1',
  kind: 'invite',
  label: null,
  album_id: null,
  can_download: true,
  download_quality: 'web',
  expires_at: null,
  revoked_at: null,
  created_at: '2026-12-01T00:00:00Z',
  active_sessions: 0,
  visits: 0,
  searches: 0,
  last_visit_at: null,
  token: 'tok',
  path: '/g/tok',
  url: 'http://localhost/g/tok',
  ...over,
})

function Shell() {
  return <Outlet context={{ event }} />
}

function setup() {
  const m = mockFetch({
    'GET /api/events/e1/grants': { body: [] },
    'GET /api/events/e1/albums': { body: [] },
    'GET /api/events/e1/guest-activity': {
      body: { guest_sessions: 0, active_guest_sessions: 0, searches: 0, consents_active: 0, consents_withdrawn: 0 },
    },
    'POST /api/events/e1/grants': { status: 201, body: created() },
  })
  renderApp(
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<EventSharing />} />
      </Route>
    </Routes>,
  )
  return m
}

describe('creating a share link', () => {
  it('starts with downloads off and the safest audience', async () => {
    setup()
    await userEvent.click(await screen.findByRole('button', { name: 'Create your first link' }))
    expect(screen.getByRole('checkbox', { name: /allow downloads/i })).not.toBeChecked()
    expect(screen.getByRole('radio', { name: /anyone with the link/i })).toBeChecked()
  })

  it('does not carry "allow downloads" over from the previous link to the next one', async () => {
    const m = setup()
    await userEvent.click(await screen.findByRole('button', { name: 'Create your first link' }))
    await userEvent.click(screen.getByRole('checkbox', { name: /allow downloads/i }))
    await userEvent.click(screen.getByRole('button', { name: 'Create link' }))

    const post = m.fn.mock.calls.find(([u, i]) => String(u) === '/api/events/e1/grants' && i?.method === 'POST')!
    expect(JSON.parse(String(post[1]?.body))).toMatchObject({ can_download: true })

    await userEvent.click(await screen.findByRole('button', { name: 'Done' }))
    await userEvent.click(screen.getByRole('button', { name: 'New link' }))
    expect(screen.getByRole('checkbox', { name: /allow downloads/i })).not.toBeChecked()
  })

  it('also forgets half-filled choices when the dialog is cancelled', async () => {
    setup()
    await userEvent.click(await screen.findByRole('button', { name: 'Create your first link' }))
    await userEvent.click(screen.getByRole('checkbox', { name: /allow downloads/i }))
    await userEvent.type(screen.getByRole('textbox', { name: /label/i }), 'Vendors')
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    await userEvent.click(screen.getByRole('button', { name: 'New link' }))
    expect(screen.getByRole('checkbox', { name: /allow downloads/i })).not.toBeChecked()
    expect(screen.getByRole('textbox', { name: /label/i })).toHaveValue('')
  })

  it('toggles Allow downloads and the e-mail code on an existing active link via PATCH', async () => {
    const existing = { ...created({ can_download: false }), require_otp: false }
    const patches: unknown[] = []
    mockFetch({
      'GET /api/events/e1/grants': { body: [existing] },
      'GET /api/events/e1/albums': { body: [] },
      'GET /api/events/e1/guest-activity': {
        body: { guest_sessions: 0, active_guest_sessions: 0, searches: 0, consents_active: 0, consents_withdrawn: 0 },
      },
      'PATCH /api/grants/g1': ({ body }: { body: unknown }) => {
        const parsed = JSON.parse(String(body))
        patches.push(parsed)
        return { body: { ...existing, ...parsed } }
      },
    } as never)

    renderApp(
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<EventSharing />} />
        </Route>
      </Routes>,
    )

    const dlSwitch = await screen.findByRole('switch', { name: /allow downloads for/i })
    const otpSwitch = screen.getByRole('switch', { name: /require an e-mail code for/i })
    expect(dlSwitch).toHaveAttribute('aria-checked', 'false')
    expect(otpSwitch).toHaveAttribute('aria-checked', 'false')

    await userEvent.click(dlSwitch)
    await userEvent.click(otpSwitch)

    expect(patches).toEqual([{ can_download: true }, { require_otp: true }])
  })

  it('re-opens an active link and QR code via View link & QR without replacing it', async () => {
    const existing = { ...created({ label: 'Venue Gate' }), can_reopen: true }
    const m = mockFetch({
      'GET /api/events/e1/grants': { body: [existing] },
      'GET /api/events/e1/albums': { body: [] },
      'GET /api/events/e1/guest-activity': {
        body: { guest_sessions: 0, active_guest_sessions: 0, searches: 0, consents_active: 0, consents_withdrawn: 0 },
      },
      'GET /api/grants/g1/share': { body: existing },
    })

    renderApp(
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<EventSharing />} />
        </Route>
      </Routes>,
    )

    await userEvent.click(await screen.findByRole('button', { name: 'View link and QR for Venue Gate' }))
    const dialog = await screen.findByRole('dialog', { name: 'Your link is ready' })
    expect(dialog).toBeInTheDocument()
    expect(m.calls.some((c) => c.key === 'POST /api/grants/g1/replace')).toBe(false)
  })

  it('guards Revoke behind acknowledgment, typed phrase or OTP, and shows actor attribution on revoked links', async () => {
    const existing = { ...created({ label: 'Printed Banner' }), active_sessions: 3 }
    const revokedGrant = {
      ...existing,
      revoked_at: '2026-12-16T14:00:00Z',
      revoked_by_name: 'Vikram Owner',
      revoke_reason: 'Event moved indoors',
    }
    let current = [existing]
    let revokedBody: unknown = null
    mockFetch({
      'GET /api/events/e1/grants': () => ({ body: current }),
      'GET /api/events/e1/albums': { body: [] },
      'GET /api/events/e1/guest-activity': {
        body: { guest_sessions: 0, active_guest_sessions: 0, searches: 0, consents_active: 0, consents_withdrawn: 0 },
      },
      'POST /api/grants/g1/revoke': ({ body }: { body: unknown }) => {
        revokedBody = JSON.parse(String(body))
        current = [revokedGrant]
        return { status: 204 }
      },
    } as never)

    renderApp(
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<EventSharing />} />
        </Route>
      </Routes>,
    )

    await userEvent.click(await screen.findByRole('button', { name: 'Revoke Printed Banner' }))
    const dialog = await screen.findByRole('dialog', { name: 'Revoke this share link?' })
    expect(dialog).toHaveTextContent(/3 active guests right now/i)
    const submit = dialog.querySelector('button[type="submit"]') as HTMLButtonElement
    expect(submit).toBeDisabled()

    await userEvent.type(screen.getByLabelText(/reason/i), 'Event moved indoors')
    await userEvent.click(screen.getByRole('checkbox', { name: /previously printed qr codes/i }))
    await userEvent.type(screen.getByRole('textbox', { name: /type revoke to confirm/i }), 'REVOKE')
    expect(submit).toBeEnabled()
    await userEvent.click(submit)

    expect(revokedBody).toEqual({ confirm_text: 'REVOKE', reason: 'Event moved indoors' })
    expect(await screen.findByText(/Vikram Owner/)).toBeInTheDocument()
    expect(screen.getByText(/Reason: Event moved indoors/)).toBeInTheDocument()
  })

  it('explains legacy pre-recovery links when clicking View link & QR and offers Replace & upgrade', async () => {
    const legacy = { ...created({ label: 'Old Printed Link' }), can_reopen: false }
    mockFetch({
      'GET /api/events/e1/grants': { body: [legacy] },
      'GET /api/events/e1/albums': { body: [] },
      'GET /api/events/e1/guest-activity': {
        body: { guest_sessions: 0, active_guest_sessions: 0, searches: 0, consents_active: 0, consents_withdrawn: 0 },
      },
    })

    renderApp(
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<EventSharing />} />
        </Route>
      </Routes>,
    )

    await userEvent.click(await screen.findByRole('button', { name: 'View link and QR for Old Printed Link' }))
    const info = await screen.findByRole('dialog', { name: 'Legacy link cannot be reopened' })
    expect(info).toHaveTextContent(/before permanent QR recovery/i)
    await userEvent.click(within(info).getByRole('button', { name: /upgrade with replace/i }))
    expect(await screen.findByRole('dialog', { name: 'Replace this share link & QR code?' })).toBeInTheDocument()
  })
})
