import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { AttentionPage, DeliverySummary, EventItem } from '../api/types'
import EventAIDelivery from '../pages/app/EventAIDelivery'
import { mockFetch, renderApp } from './utils'

afterEach(() => vi.unstubAllGlobals())

const event = (over: Partial<EventItem> = {}): EventItem => ({
  id: 'e1',
  org_id: 'o1',
  name: 'Wedding 2026',
  event_date: null,
  state: 'active',
  face_search_enabled: true,
  watermark_text: null,
  created_at: '2026-12-01T00:00:00Z',
  asset_count: 10,
  ...over,
})

const summary = (over: Partial<DeliverySummary> = {}): DeliverySummary => ({
  enabled: true,
  event_state: 'active',
  readiness: { verdict: 'ready', text: 'Every photo has been scanned. Guests can find their photos.', n: 0 },
  photos: 10,
  not_processed: 0,
  states: { scanned: 8, waiting: 0, partial: 1, no_usable: 0, no_face: 1, failed: 0, unscanned: 0, excluded: 0 },
  faces: 21,
  models: 'sface',
  thresholds: { match_threshold: 0.363, people_threshold: 0.45, min_face_px: 60, min_det_score: 0.8, max_yaw_ratio: 0.5, min_sharpness: 15 },
  guests: { searches: 5, searches_with_results: 4, searches_without_results: 1, consents_given: 6, consents_withdrawn: 1 },
  ...over,
})

const attention: AttentionPage = {
  total: 2,
  items: [
    { asset_id: 'a1', original_filename: 'IMG_1.jpg', thumb_url: '/t/a1', state: 'no_face', reason: 'No face was found.', faces_detected: 0, faces_indexed: 0, failure_code: null, can_rescan: true, can_exclude: true },
    { asset_id: 'a2', original_filename: 'IMG_2.jpg', thumb_url: '/t/a2', state: 'partial', reason: 'Some faces were too small or blurry.', faces_detected: 3, faces_indexed: 1, failure_code: null, can_rescan: true, can_exclude: true },
  ],
}

function page(ev: EventItem) {
  return (
    <Routes>
      <Route element={<Outlet context={{ event: ev }} />}>
        <Route index element={<EventAIDelivery />} />
      </Route>
    </Routes>
  )
}

describe('AI Delivery control center', () => {
  it('shows readiness, counts, guest totals and read-only thresholds', async () => {
    mockFetch({ 'GET /api/events/e1/ai-delivery': { body: summary() } })
    renderApp(page(event()))
    expect(await screen.findByText('Ready to deliver')).toBeInTheDocument()
    expect(screen.getByText('Every photo has been scanned. Guests can find their photos.')).toBeInTheDocument()
    expect(screen.getByText('0.363')).toBeInTheDocument()
    expect(screen.getByText(/open decision D1/)).toBeInTheDocument()
    const guests = screen.getByText('What guests got').closest('div')!.parentElement!
    expect(within(guests).getByText('Searches')).toBeInTheDocument()
    expect(screen.queryByRole('spinbutton')).toBeNull() // thresholds are not editable here
  })

  it('explains when face matching is off or the event is archived', async () => {
    mockFetch({
      'GET /api/events/e1/ai-delivery': { body: summary({ enabled: false, readiness: { verdict: 'off', text: 'Face matching is off for this event.', n: 0 } }) },
    })
    const { unmount } = renderApp(page(event({ face_search_enabled: false })))
    expect(await screen.findByText('Face matching is off')).toBeInTheDocument()
    unmount()
    mockFetch({
      'GET /api/events/e1/ai-delivery': { body: summary({ enabled: false, readiness: { verdict: 'archived', text: 'x', n: 0 } }) },
    })
    renderApp(page(event({ state: 'archived' })))
    expect(await screen.findByText('This event is archived')).toBeInTheDocument()
  })

  it('lists photos that need attention and re-scans one', async () => {
    const m = mockFetch({
      'GET /api/events/e1/ai-delivery': { body: summary() },
      'GET /api/events/e1/ai-delivery/attention': { body: attention },
      'POST /api/events/e1/ai-delivery/rescan': { body: { queued: 1, skipped_waiting: 0, skipped_excluded: 0 } },
    })
    renderApp(page(event()), '/?tab=attention')
    const list = await screen.findByRole('list', { name: 'Photos that need attention' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(2)
    expect(within(list).getByText('No face was found.')).toBeInTheDocument()
    expect(within(list).getByText(/1 of 3 faces usable/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Re-scan IMG_1.jpg' }))
    expect(await screen.findByText('Queued for scanning.')).toBeInTheDocument()
    const call = m.calls.find((c) => c.key === 'POST /api/events/e1/ai-delivery/rescan')!
    expect(JSON.parse(String(call.body))).toEqual({ asset_ids: ['a1'] })
  })

  it('excludes a photo from face matching only after confirming', async () => {
    const m = mockFetch({
      'GET /api/events/e1/ai-delivery': { body: summary() },
      'GET /api/events/e1/ai-delivery/attention': { body: attention },
      'PATCH /api/assets/a1': { body: {} },
    })
    renderApp(page(event()), '/?tab=attention')
    await userEvent.click(await screen.findByRole('button', { name: 'Exclude IMG_1.jpg from face matching' }))
    expect(m.calls.some((c) => c.key === 'PATCH /api/assets/a1')).toBe(false)
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Exclude photo' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'PATCH /api/assets/a1')).toBe(true))
    expect(JSON.parse(String(m.calls.find((c) => c.key === 'PATCH /api/assets/a1')!.body))).toEqual({ faces_excluded: true })
  })

  it('re-scans everything only after confirming', async () => {
    const m = mockFetch({
      'GET /api/events/e1/ai-delivery': { body: summary() },
      'POST /api/events/e1/ai-delivery/rescan': { body: { queued: 8, skipped_waiting: 0, skipped_excluded: 0 } },
    })
    renderApp(page(event()))
    await userEvent.click(await screen.findByRole('button', { name: 'Re-scan everything' }))
    expect(m.calls.some((c) => c.key === 'POST /api/events/e1/ai-delivery/rescan')).toBe(false)
    await userEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Re-scan everything' }))
    expect(await screen.findByText('Queued 8 photos for scanning.')).toBeInTheDocument()
    expect(JSON.parse(String(m.calls.find((c) => c.key === 'POST /api/events/e1/ai-delivery/rescan')!.body))).toEqual({ scope: 'all' })
  })

  it('keeps polling while photos are being scanned and stops when finished', async () => {
    let n = 0
    const m = mockFetch({
      'GET /api/events/e1/ai-delivery': () => {
        n += 1
        return {
          body:
            n === 1
              ? summary({ readiness: { verdict: 'scanning', text: '3 photos still being prepared or scanned.', n: 3 }, states: { scanned: 5, waiting: 3, partial: 0, no_usable: 0, no_face: 0, failed: 0, unscanned: 0, excluded: 0 } })
              : summary(),
        }
      },
    })
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      renderApp(page(event()))
      expect(await screen.findByText('Scanning')).toBeInTheDocument()
      await vi.advanceTimersByTimeAsync(3200)
      expect(await screen.findByText('Ready to deliver')).toBeInTheDocument()
      const seen = m.calls.filter((c) => c.key === 'GET /api/events/e1/ai-delivery').length
      await vi.advanceTimersByTimeAsync(10000)
      expect(m.calls.filter((c) => c.key === 'GET /api/events/e1/ai-delivery').length).toBe(seen)
    } finally {
      vi.useRealTimers()
    }
  })

  it('keeps the People view one tab away', async () => {
    mockFetch({
      'GET /api/events/e1/ai-delivery': { body: summary() },
      'GET /api/events/e1/people': { body: { threshold: 0.45, faces: 0, people: 0, seen_once: 0, offset: 0, limit: 24, items: [] } },
    })
    renderApp(page(event()))
    await userEvent.click(await screen.findByRole('tab', { name: 'People' }))
    expect(await screen.findByText('Show people in at least')).toBeInTheDocument()
  })
})
