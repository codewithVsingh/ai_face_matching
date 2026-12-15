import { screen } from '@testing-library/react'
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
})
