import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { SettingsLayout, Profile, Security } from '../pages/app/Account'
import Storage from '../pages/app/Storage'
import EventAlbums from '../pages/app/EventAlbums'
import { mockFetch, renderApp } from './utils'

afterEach(() => vi.unstubAllGlobals())
const me = {
  id: 'u',
  email: 'asha@example.test',
  display_name: 'Asha',
  memberships: [{ org_id: 'o', org_name: 'Rao Studio', role: 'owner' }],
}

it('saves the profile to the API and updates the visible account name', async () => {
  const mock = mockFetch({
    'GET /api/auth/me': { body: me },
    'PATCH /api/auth/me': { body: { ...me, display_name: 'Asha Rao' } },
  })
  renderApp(<Profile />)
  const input = await screen.findByLabelText('Display name')
  await waitFor(() => expect(input).toHaveValue('Asha'))
  await userEvent.clear(input)
  await userEvent.type(input, 'Asha Rao')
  await userEvent.click(screen.getByRole('button', { name: 'Save profile' }))
  expect(await screen.findByText('Profile updated.')).toBeInTheDocument()
  expect(JSON.parse(String(mock.calls.find((c) => c.key === 'PATCH /api/auth/me')?.body))).toEqual({
    display_name: 'Asha Rao',
  })
  expect(screen.getByLabelText('Sign-in email')).toHaveAttribute('readonly')
})

it('blocks mismatched passwords and clears fields after a successful change', async () => {
  const mock = mockFetch({ 'POST /api/auth/password': { status: 204 }, 'GET /api/account/sessions': { body: [] } })
  renderApp(<Security />)
  await userEvent.type(screen.getByLabelText('Current password'), 'current password')
  await userEvent.type(screen.getByLabelText('New password'), 'a new strong password')
  await userEvent.type(screen.getByLabelText('Confirm new password'), 'does not match')
  expect(screen.getByRole('button', { name: 'Update password' })).toBeDisabled()
  await userEvent.clear(screen.getByLabelText('Confirm new password'))
  await userEvent.type(screen.getByLabelText('Confirm new password'), 'a new strong password')
  await userEvent.click(screen.getByRole('button', { name: 'Update password' }))
  expect(await screen.findByText(/Other sessions have been signed out/)).toBeInTheDocument()
  expect(screen.getByLabelText('Current password')).toHaveValue('')
  expect(JSON.parse(String(mock.calls.find((c) => c.key === 'POST /api/auth/password')?.body))).toMatchObject({ new_password: 'a new strong password' })
})

it('shows real usage with no fictional quota and can navigate account tabs', async () => {
  mockFetch({
    'GET /api/account/usage': {
      body: {
        total_bytes: 1073741824,
        organizations: [
          {
            ...me.memberships[0],
            total_bytes: 1073741824,
            original_bytes: 1073741824,
            preview_bytes: 0,
            thumbnail_bytes: 0,
            export_bytes: 0,
            photo_count: 2,
            event_count: 1,
            pending_deletions: 0,
          },
        ],
      },
    },
  })
  renderApp(<Storage />)
  expect((await screen.findAllByText('1.00 GB')).length).toBeGreaterThan(0)
  expect(screen.getByText(/No account storage quota/)).toBeInTheDocument()
})

it('routes Profile and Security tabs', async () => {
  renderApp(
    <Routes>
      <Route path="/app/settings" element={<SettingsLayout />}>
        <Route index element={<p>PROFILE PANEL</p>} />
        <Route path="security" element={<p>SECURITY PANEL</p>} />
      </Route>
    </Routes>,
    '/app/settings',
  )
  await userEvent.click(screen.getByRole('link', { name: 'Security' }))
  expect(await screen.findByText('SECURITY PANEL')).toBeInTheDocument()
})

it('creates a password-protected album-scoped link then exposes its QR download', async () => {
  const event = {
    id: 'e',
    org_id: 'o',
    name: 'Sample event',
    event_date: null,
    state: 'active',
    face_search_enabled: false,
    watermark_text: null,
    created_at: '',
    asset_count: 1,
  }
  const album = { id: 'a', event_id: 'e', title: 'Reception', position: 0, asset_count: 1 }
  const mock = mockFetch({
    'GET /api/events/e/albums': { body: [album] },
    'GET /api/albums/a/folders': { body: [] },
    'POST /api/events/e/grants': {
      status: 201,
      body: { id: 'g', album_id: 'a', kind: 'password', path: '/g/synthetic-only', token: 'synthetic-only' },
    },
  })
  renderApp(
    <Routes>
      <Route element={<Outlet context={{ event }} />}>
        <Route index element={<EventAlbums />} />
      </Route>
    </Routes>,
  )
  await userEvent.click(await screen.findByRole('button', { name: 'Share & QR code' }))
  expect(screen.getByLabelText('What they can see')).toHaveTextContent('Album: Reception')
  await userEvent.click(screen.getByRole('radio', { name: /Link \+ password/ }))
  await userEvent.type(screen.getByLabelText('Password'), 'album-password')
  await userEvent.click(screen.getByRole('button', { name: 'Create link' }))
  expect(await screen.findByRole('button', { name: 'Download QR code' })).toBeInTheDocument()
  expect(
    JSON.parse(String(mock.calls.find((c) => c.key === 'POST /api/events/e/grants')?.body)),
  ).toMatchObject({ album_id: 'a', kind: 'password', password: 'album-password', can_download: false })
})

it('shows storage flush stacked bar, filter pills, category breakdown and remaining space', async () => {
  const seen: string[] = []
  mockFetch({
    'GET /api/account/usage': ({ url }) => {
      seen.push(url)
      return {
        body: {
          total_bytes: 1_900_000,
          organizations: [
            {
              org_id: 'o',
              org_name: 'Rao Studio',
              role: 'owner',
              original_bytes: 1_000_000,
              preview_bytes: 700_000,
              thumbnail_bytes: 150_000,
              export_bytes: 50_000,
              total_bytes: 1_900_000,
              photo_count: 24,
              event_count: 1,
              pending_deletions: 0,
              quota_bytes: 10_000_000,
              available_bytes: 8_100_000,
            },
          ],
        },
      }
    },
    'GET /api/events': {
      body: [{ id: 'ev1', org_id: 'o', name: 'Sample Wedding', event_date: null, state: 'active', face_search_enabled: false, watermark_text: null, created_at: '', asset_count: 24 }],
    },
    'GET /api/events/ev1/albums': {
      body: [{ id: 'al1', event_id: 'ev1', title: 'Haldi', position: 0, asset_count: 8 }],
    },
  })
  renderApp(<Storage />)
  expect(await screen.findByRole('img', { name: /Storage distribution:/ })).toBeInTheDocument()
  expect(screen.getByText('Rao Studio')).toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: 'Workspace breakdown' })).not.toBeInTheDocument()
  for (const label of ['Original photographs', 'Web previews', 'Thumbnails', 'Prepared ZIPs', 'Remaining space']) {
    expect(screen.getAllByText(label).length).toBeGreaterThan(0)
  }
  expect(screen.getByText(/19% used/)).toBeInTheDocument()

  await userEvent.click(screen.getByRole('button', { name: /filter by file type/ }))
  await userEvent.click(screen.getByRole('button', { name: 'Original photos' }))
  await waitFor(() => expect(seen.some((u) => u.includes('file_type=original'))).toBe(true))

  await userEvent.click(screen.getByRole('button', { name: /filter by event or album/ }))
  await userEvent.click(await screen.findByRole('button', { name: /Haldi/ }))
  await waitFor(() => expect(seen.some((u) => u.includes('album_id=al1'))).toBe(true))
})
