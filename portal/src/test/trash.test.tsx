import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Asset, EventItem } from '../api/types'
import EventPhotos from '../pages/app/EventPhotos'
import EventTrash from '../pages/app/EventTrash'
import { mockFetch, renderApp } from './utils'

afterEach(() => vi.unstubAllGlobals())

const event: EventItem = {
  id: 'e1',
  org_id: 'o1',
  name: 'Wedding 2026',
  event_date: null,
  state: 'active',
  face_search_enabled: false,
  watermark_text: null,
  created_at: '2026-12-01T00:00:00Z',
  asset_count: 2,
}
const asset = (id: string, over: Partial<Asset> = {}): Asset =>
  ({
    id,
    event_id: 'e1',
    album_id: null,
    folder_id: null,
    original_filename: `${id}.jpg`,
    content_type: 'image/jpeg',
    byte_size: 1000,
    status: 'ready',
    failure_reason: null,
    width: 100,
    height: 100,
    captured_at: null,
    faces_detected: null,
    faces_indexed: null,
    hidden: false,
    faces_excluded: false,
    created_at: '2026-12-01T00:00:00Z',
    thumb_url: `/api/assets/${id}/thumb`,
    preview_url: `/api/assets/${id}/preview`,
    ...over,
  }) as Asset
const me = (role: 'owner' | 'photographer') => ({
  id: 'u1',
  email: 'a@b.c',
  display_name: 'Asha',
  memberships: [{ org_id: 'o1', org_name: 'Studio', role }],
})
const page = (items: Asset[]) => ({ body: { total: items.length, items } })

function inEvent(el: React.ReactElement) {
  return (
    <Routes>
      <Route element={<Outlet context={{ event }} />}>
        <Route index element={el} />
      </Route>
    </Routes>
  )
}

/** The Photos page needs a few reads besides the list; unmocked requests answer 599 and fail the test. */
const photosApi = (items: Asset[]) => ({
  'GET /api/events/e1/assets': page(items),
  'GET /api/events/e1/drive/tree': { body: { albums: [], folders: [] } },
  'GET /api/events/e1/drive/summary': { body: { all: items.length, ready: items.length, processing: 0, failed: 0, quarantined: 0, hidden: 0, favorites: 0, recent: 0, unfiled: items.length, trash: 0, formats: [], cameras: [], tags: [] } },
  'GET /api/events/e1/processing': { body: { assets: { ready: items.length }, faces_indexed: 0 } },
  'GET /api/events/e1/uploads': { body: [] },
  'GET /api/account/usage': { body: { total_bytes: 0, organizations: [] } },
  'GET /api/auth/me': { body: me('owner') },
})

describe('the Photos page: delete means "move to the trash"', () => {
  it('trashes the selected photos through the soft-delete API and never calls the permanent one', async () => {
    const m = mockFetch({
      ...photosApi([asset('a1'), asset('a2')]),
      'POST /api/events/e1/assets/bulk': { body: { action: 'trash', matched: 1, succeeded: 1, failed: [], failed_total: 0 } },
    })
    renderApp(inEvent(<EventPhotos />))
    await userEvent.click(await screen.findByRole('button', { name: /^Select photo 1$/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Move to trash…' }))

    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).getByRole('heading', { name: 'Move 1 photo to the trash?' })).toBeInTheDocument()
    expect(within(dialog).getByText(/Nothing is erased yet/)).toBeInTheDocument()
    expect(within(dialog).queryByText(/cannot be undone/i)).not.toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Move to trash' }))

    await waitFor(() => expect(m.calls.some((c) => c.key === 'POST /api/events/e1/assets/bulk')).toBe(true))
    expect(JSON.parse(m.calls.find((c) => c.key === 'POST /api/events/e1/assets/bulk')!.body as string)).toMatchObject({ action: 'trash', ids: ['a1'] })
    expect(m.calls.some((c) => c.key.startsWith('DELETE /api/assets/'))).toBe(false)
    expect(await screen.findByText(/Moved to the trash: 1 photo\./)).toBeInTheDocument()
  })

  it('no longer offers a button that deletes permanently', async () => {
    mockFetch(photosApi([asset('a1')]))
    renderApp(inEvent(<EventPhotos />))
    await userEvent.click(await screen.findByRole('button', { name: /^Select photo 1$/ }))
    expect(screen.queryByRole('button', { name: /delete permanently/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Delete…$/ })).not.toBeInTheDocument()
  })
})

describe('the Trash page', () => {
  const trashApi = (role: 'owner' | 'photographer', items = [asset('t1'), asset('t2', { original_filename: 'cake.jpg' })]) => ({
    'GET /api/events/e1/assets': page(items),
    'GET /api/auth/me': { body: me(role) },
    'POST /api/events/e1/assets/bulk': ({ body }: { body: unknown }) => {
      const b = JSON.parse(body as string) as { action: string; ids?: string[] }
      const n = b.ids?.length ?? 0
      return { body: { action: b.action, matched: n, succeeded: n, failed: [], failed_total: 0 } }
    },
  })

  it('says it is empty when nothing was trashed', async () => {
    mockFetch(trashApi('owner', []))
    renderApp(inEvent(<EventTrash />))
    expect(await screen.findByText('The trash is empty')).toBeInTheDocument()
  })

  it('restores the selected photos', async () => {
    const m = mockFetch(trashApi('owner'))
    renderApp(inEvent(<EventTrash />))
    await userEvent.click(await screen.findByRole('button', { name: /Trashed photo 1: t1\.jpg/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Restore 1' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'POST /api/events/e1/assets/bulk')).toBe(true))
    const sent = JSON.parse(m.calls.find((c) => c.key === 'POST /api/events/e1/assets/bulk')!.body as string)
    expect(sent).toMatchObject({ action: 'restore', ids: ['t1'] })
    expect(await screen.findByText(/Restored 1 photo\./)).toBeInTheDocument()
    expect(m.calls.some((c) => c.key.startsWith('DELETE'))).toBe(false)
  })

  it('asks the owner to type DELETE before anything is destroyed, and starts empty every time', async () => {
    const m = mockFetch(trashApi('owner'))
    renderApp(inEvent(<EventTrash />))
    await userEvent.click(await screen.findByRole('button', { name: /Trashed photo 1: t1\.jpg/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Delete permanently…' }))

    let dialog = await screen.findByRole('dialog')
    const confirm = within(dialog).getByRole('button', { name: 'Delete permanently' })
    expect(confirm).toBeDisabled()
    await userEvent.type(within(dialog).getByLabelText(/Type DELETE to confirm/), 'delete me')
    expect(confirm).toBeDisabled() // wrong word
    expect(m.calls.some((c) => c.key.startsWith('DELETE'))).toBe(false)

    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    await userEvent.click(screen.getByRole('button', { name: 'Delete permanently…' }))
    dialog = await screen.findByRole('dialog')
    const field = within(dialog).getByLabelText(/Type DELETE to confirm/)
    expect(field).toHaveValue('') // a previous attempt does not carry over
    await userEvent.type(field, 'DELETE')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Delete permanently' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'POST /api/events/e1/assets/bulk')).toBe(true))
    const sent = JSON.parse(m.calls.find((c) => c.key === 'POST /api/events/e1/assets/bulk')!.body as string)
    expect(sent).toMatchObject({ action: 'purge', ids: ['t1'], confirm_count: 1 }) // the count is confirmed to the server
    expect(await screen.findByText(/Permanently deleted 1 photo\./)).toBeInTheDocument()
  })

  it('hides permanent deletion from a photographer who is not the workspace owner', async () => {
    mockFetch(trashApi('photographer'))
    renderApp(inEvent(<EventTrash />))
    await userEvent.click(await screen.findByRole('button', { name: /Trashed photo 1: t1\.jpg/ }))
    expect(screen.getByRole('button', { name: 'Restore 1' })).toBeEnabled()
    expect(screen.queryByRole('button', { name: 'Delete permanently…' })).not.toBeInTheDocument()
    expect(screen.getByText(/Only the workspace owner can delete photos for good/)).toBeInTheDocument()
  })

  it('reports a partial failure instead of pretending everything worked', async () => {
    mockFetch({
      ...trashApi('owner'),
      'POST /api/events/e1/assets/bulk': { body: { action: 'restore', matched: 2, succeeded: 1, failed: [{ id: 't2', reason: 'Storage is busy' }], failed_total: 1 } },
    })
    renderApp(inEvent(<EventTrash />))
    await userEvent.click(await screen.findByRole('button', { name: 'Select all loaded' }))
    await userEvent.click(screen.getByRole('button', { name: 'Restore 2' }))
    expect(await screen.findByText(/Restored 1 photo; 1 failed \(Storage is busy\)\./)).toBeInTheDocument()
  })
})
