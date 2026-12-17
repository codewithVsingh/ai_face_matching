import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { describeActivity } from '../lib/activity'
import { queryClient } from '../lib/session'
import { forgetWorkspace } from '../lib/workspace'
import { ComputersSettings } from '../pages/app/Computers'
import { mockFetch, renderApp } from './utils'

beforeEach(() => forgetWorkspace())
afterEach(() => {
  vi.unstubAllGlobals()
  queryClient.clear()
})

const me = {
  id: 'u',
  email: 'asha@example.test',
  display_name: 'Asha',
  memberships: [{ org_id: 'o1', org_name: 'Rao Studio', role: 'owner' }],
}
const laptop = {
  id: 'd1',
  label: 'Studio laptop',
  owner_name: 'Asha',
  mine: true,
  client_version: '0.1.0',
  created_at: '2026-12-17T08:00:00Z',
  last_seen_at: null,
  expires_at: '2027-03-17T08:00:00Z',
  revoked_at: null,
}

it('shows an honest empty state and says the app is run from source (no installer)', async () => {
  mockFetch({ 'GET /api/auth/me': { body: me }, 'GET /api/workspaces/o1/devices': { body: [] } })
  renderApp(<ComputersSettings />)
  expect(await screen.findByText('No computer is linked')).toBeInTheDocument()
  expect(screen.getByText(/There is no installer yet/)).toBeInTheDocument()
  expect(screen.getByText(/never deletes or changes them/)).toBeInTheDocument()
})

it('shows the pairing code once and never again after it is hidden', async () => {
  const mock = mockFetch({
    'GET /api/auth/me': { body: me },
    'GET /api/workspaces/o1/devices': { body: [] },
    'POST /api/workspaces/o1/devices/pairings': { status: 201, body: { code: 'ABCDE-FGH23', expires_at: new Date(Date.now() + 600_000).toISOString() } },
  })
  renderApp(<ComputersSettings />)
  await userEvent.click(await screen.findByRole('button', { name: 'Link a computer' }))
  expect(await screen.findByTestId('pair-code')).toHaveTextContent('ABCDE-FGH23')
  expect(screen.getByText(/it is not shown again/)).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Hide code' }))
  expect(screen.queryByText('ABCDE-FGH23')).not.toBeInTheDocument()
  // the code was never written to browser storage
  expect(JSON.stringify({ ...localStorage })).not.toContain('ABCDE')
  expect(mock.calls.filter((c) => c.key === 'POST /api/workspaces/o1/devices/pairings')).toHaveLength(1)
})

it('lists linked computers and removes one only after confirming', async () => {
  let removed = false
  const mock = mockFetch({
    'GET /api/auth/me': { body: me },
    'GET /api/workspaces/o1/devices': () => ({ body: removed ? [] : [laptop, { ...laptop, id: 'd2', label: 'Second unit', mine: false, owner_name: 'Ravi', last_seen_at: '2026-12-17T09:00:00Z' }] }),
    'DELETE /api/workspaces/o1/devices/d1': () => {
      removed = true
      return { status: 204 }
    },
  })
  renderApp(<ComputersSettings />)
  expect((await screen.findAllByText('Studio laptop')).length).toBeGreaterThan(0)
  expect(screen.getAllByText('Second unit').length).toBeGreaterThan(0)
  expect(screen.getByText('Yours')).toBeInTheDocument()
  expect(screen.getByText(/Ravi ·/)).toBeInTheDocument() // somebody else's computer names its owner
  await userEvent.click(screen.getByRole('button', { name: /Remove\s*Studio laptop/ }))
  const dialog = await screen.findByRole('dialog')
  expect(within(dialog).getByText(/stops working at once/)).toBeInTheDocument()
  expect(mock.calls.some((c) => c.key.startsWith('DELETE'))).toBe(false) // nothing happened yet
  await userEvent.click(within(dialog).getByRole('button', { name: 'Remove' }))
  await waitFor(() => expect(mock.calls.some((c) => c.key === 'DELETE /api/workspaces/o1/devices/d1')).toBe(true))
  expect(await screen.findByText('That computer was removed. It can no longer upload.')).toBeInTheDocument()
})

it('shows the server’s refusal in words when this role may not link a computer', async () => {
  mockFetch({
    'GET /api/auth/me': { body: me },
    'GET /api/workspaces/o1/devices': { body: [] },
    'POST /api/workspaces/o1/devices/pairings': { status: 403, body: { detail: 'Your role does not allow this.' } },
  })
  renderApp(<ComputersSettings />)
  await userEvent.click(await screen.findByRole('button', { name: 'Link a computer' }))
  expect(await screen.findByText('Your role does not allow this.')).toBeInTheDocument()
  expect(screen.queryByTestId('pair-code')).not.toBeInTheDocument()
})

it('words the activity entries without ever showing a code or key', () => {
  const item = (action: string) => ({ action, details: {} }) as never
  expect(describeActivity(item('device.pairing_created'))).toBe('Made a code to link a desktop computer')
  expect(describeActivity(item('device.linked'))).toBe('Linked a desktop computer')
  expect(describeActivity(item('device.revoked'))).toBe('Removed a linked desktop computer')
})
