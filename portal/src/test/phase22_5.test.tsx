/** 22.5: what a plan includes, gallery windows, per-event add-ons and the Darkroom request. */
import { QueryClient } from '@tanstack/react-query'
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/http'
import type { BillingOverview } from '../api/billing'
import { EventAddOn } from '../features/billing/EventAddOn'
import { FeatureNotice } from '../features/billing/FeatureNotice'
import { PlanCards } from '../features/billing/BillingParts'
import { PlanLimitNotice, planLimitOf } from '../lib/plan'
import { queryClient } from '../lib/session'
import { mockFetch, renderApp } from './utils'

afterEach(() => {
  vi.unstubAllGlobals()
  queryClient.clear()
})

const me = (features?: string[]) => ({
  id: 'u1', email: 'asha@example.com', display_name: 'Asha',
  memberships: [{ org_id: 'o1', org_name: 'Rao Studio', role: 'owner', ...(features ? { features } : {}) }],
})

const overview = (over: Partial<BillingOverview> = {}) =>
  ({
    can_manage: true, gst_percent: 18, billing_profile_complete: true,
    current: { plan: 'lens', state: 'active', cycle: 'monthly', suspended: false, complimentary: false },
    cycles: [{ key: 'monthly', label: 'Monthly' }],
    plans: [],
    gateway: { provider: 'fake', available: true, mode: 'simulated' },
    event_addons: { keepsake: { label: 'Keepsake Extension', price_paise: 19900 }, sponsor: { label: 'Sponsor Strip for one event', price_paise: 99900 } },
    feature_labels: { proofing: 'Client proofing', logo: 'Your logo on galleries' },
    ...over,
  }) as unknown as BillingOverview

describe('a screen whose feature the plan lacks', () => {
  it('says so and offers the plans', async () => {
    mockFetch({ 'GET /api/auth/me': { body: me(['logo']) } })
    renderApp(<FeatureNotice feature="proofing" />)
    expect(await screen.findByText('Client proofing: not in your plan')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'choose a plan that includes it' })).toHaveAttribute('href', '/app/subscription')
  })

  it('says nothing when the plan includes it, or the server does not say', async () => {
    for (const features of [['proofing'], undefined]) {
      queryClient.clear()
      const net = mockFetch({ 'GET /api/auth/me': { body: me(features) } })
      const view = renderApp(<FeatureNotice feature="proofing" />)
      await waitFor(() => expect(net.calls.length).toBeGreaterThan(0))
      expect(screen.queryByText(/not in your plan/)).toBeNull()
      view.unmount()
    }
  })

  it('reads the server’s refusal as a plan matter', () => {
    const e = new ApiError(402, 'Proofing is not in your plan.', { code: 'plan_feature', what: 'proofing' }, 'plan_feature')
    const info = planLimitOf(e)!
    expect(info).toMatchObject({ kind: 'plan_feature', what: 'proofing' })
    renderApp(<PlanLimitNotice error={e} />)
    expect(screen.getByText('Not in your plan')).toBeInTheDocument()
    expect(screen.getByRole('link')).toHaveAttribute('href', '/app/subscription')
  })
})

describe('an add-on for one event', () => {
  it('orders it for that event', async () => {
    const user = userEvent.setup()
    const net = mockFetch({
      'GET /api/auth/me': { body: me() },
      'GET /api/workspaces/o1/billing': { body: overview() },
      'POST /api/workspaces/o1/billing/checkout': { status: 409, body: { detail: { code: 'nothing_to_extend', message: 'This gallery stays open already.' } } },
    })
    renderApp(<EventAddOn eventId="e1" addon="keepsake" />)
    await user.click(await screen.findByRole('button', { name: 'Keep it open 12 more months (₹199 + GST)' }))
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByText('This gallery stays open already.')).toBeInTheDocument()
    const sent = net.calls.find((c) => c.key === 'POST /api/workspaces/o1/billing/checkout')!
    expect(JSON.parse(String(sent.body))).toEqual({ kind: 'event_addon', addon: 'keepsake', event_id: 'e1' })
  })

  it('keeps the receipt on screen, then reads the event again on closing', async () => {
    const user = userEvent.setup()
    mockFetch({
      'GET /api/auth/me': { body: me() },
      'GET /api/workspaces/o1/billing': { body: overview() },
      'POST /api/workspaces/o1/billing/checkout': { status: 201, body: { invoice: { id: 'i1', number: null, lines: [], total_paise: 117882 }, checkout: { kind: 'simulated', order_ref: 'sim_1' } } },
      'POST /api/workspaces/o1/billing/simulate/i1': { body: { result: 'applied', invoice: { id: 'i1', number: 'EL/INV/1', state: 'paid' } } },
    })
    const invalidate = vi.spyOn(QueryClient.prototype, 'invalidateQueries')
    renderApp(<EventAddOn eventId="e1" addon="sponsor" />)
    await user.click(await screen.findByRole('button', { name: /Sponsor Strip/ }))
    await user.click(screen.getByRole('button', { name: 'Continue' }))
    await user.click(await screen.findByRole('button', { name: 'Simulate a successful payment' }))
    expect(await screen.findByText(/sponsors can now be shown on this event/)).toBeInTheDocument()
    const readsEvent = () => invalidate.mock.calls.some(([f]) => (f?.queryKey as unknown[] | undefined)?.[0] === 'event')
    expect(readsEvent()).toBe(false)
    await user.click(screen.getAllByRole('button', { name: 'Close' }).at(-1)!)
    expect(readsEvent()).toBe(true)
    invalidate.mockRestore()
  })

  it('cannot be bought while online payment is off', async () => {
    mockFetch({
      'GET /api/auth/me': { body: me() },
      'GET /api/workspaces/o1/billing': { body: overview({ gateway: { provider: 'none', available: false, mode: 'off' } } as never) },
    })
    renderApp(<EventAddOn eventId="e1" addon="sponsor" />)
    expect(await screen.findByRole('button', { name: /Sponsor Strip/ })).toBeDisabled()
    expect(screen.getByText('Online payment is not switched on yet.')).toBeInTheDocument()
  })
})

const plan = (key: string, name: string, features: string[], gallery_days: number | null = null) => ({
  key, name, kind: 'paid', frames_limit: 1000, events_limit: null, seat_limit: 1, prices: { monthly: 29900 }, features, gallery_days,
})

describe('the plans', () => {
  it('list what each adds, and take a Darkroom enquiry', async () => {
    const user = userEvent.setup()
    const net = mockFetch({
      'GET /api/auth/me': { body: me() },
      'POST /api/workspaces/o1/billing/darkroom': { body: { status: 'received' } },
    })
    renderApp(<PlanCards o={overview({ plans: [plan('lens', 'Lens', ['logo'], 90), plan('prime', 'Prime', ['logo', 'proofing', 'own_domain'])] } as never)} onChoose={() => {}} />)
    expect(screen.getByText('Your logo on galleries')).toBeInTheDocument()
    expect(screen.getByText('Client proofing')).toBeInTheDocument()
    expect(screen.getByText('And everything in Lens.')).toBeInTheDocument()
    expect(screen.queryByText(/own domain/i)).toBeNull() // named in the catalogue, not built yet
    expect(screen.getByText('Galleries open to guests for 90 days')).toBeInTheDocument()

    await user.click(await screen.findByRole('button', { name: 'Ask about Darkroom' }))
    expect(screen.getByLabelText('E-mail')).toHaveValue('asha@example.com')
    const send = screen.getByRole('button', { name: 'Send' })
    expect(send).toBeDisabled()
    await user.type(screen.getByLabelText('What do you need?'), 'Forty weddings a month')
    await user.click(send)
    await waitFor(() => expect(net.calls.some((c) => c.key.endsWith('/darkroom'))).toBe(true))
    expect(JSON.parse(String(net.calls.find((c) => c.key.endsWith('/darkroom'))!.body))).toEqual({ contact_name: 'Asha', email: 'asha@example.com', message: 'Forty weddings a month' })
  })
})
