import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'
import type { BillingOverview, Invoice } from '../api/billing'
import { ApiError } from '../api/http'
import { CYCLE_LABEL, passStateText, percent, perMonth, saving } from '../features/billing/billingModel'
import { describeActivity } from '../lib/activity'
import { limitText, planLimitOf, rupees } from '../lib/plan'
import { queryClient } from '../lib/session'
import { forgetWorkspace } from '../lib/workspace'
import { SIZES, TEMPLATES, computeLayout } from '../features/qr/layout'
import type { SizeKey, TemplateKey } from '../features/qr/layout'
import { QrStudioDialog } from '../features/qr/QrStudioDialog'
import type { EventItem } from '../api/types'
import { mockFetch, renderApp } from './utils'

beforeEach(() => forgetWorkspace())
afterEach(() => {
  vi.unstubAllGlobals()
  queryClient.clear()
  window.location.hash = ''
})

const caps = (extra: string[]) => ['workspace.view', 'events.create', 'storage.view', ...extra]
const me = (capabilities: string[], over: Record<string, unknown> = {}) => ({
  id: 'u1',
  email: 'asha@example.com',
  display_name: 'Asha Rao',
  account_type: 'studio' as const,
  can_create_workspace: true,
  memberships: [{ org_id: 'o1', org_name: 'Rao Studio', role: 'owner', role_label: 'Studio owner', onboarding_status: 'completed', logo_url: null, capabilities }],
  ...over,
})
const shell = (m: unknown) => ({
  'GET /api/auth/me': { body: m },
  'GET /api/notifications': { body: { items: [], unread: 0 } },
  'GET /api/account/usage': { body: { total_bytes: 0, organizations: [{ org_id: 'o1', total_bytes: 2048, quota_bytes: null, event_count: 2, photo_count: 40 }] } },
  'GET /api/events': { body: [] },
  'GET /api/workspaces/o1': { status: 404, body: {} },
})

const PRICES = (m: number) => ({ monthly: m, quarterly: Math.round(m * 3 * 0.9), half_yearly: Math.round(m * 6 * 0.8), annual: Math.round(m * 12 * 0.7) })
const overview = (over: Partial<BillingOverview> = {}, current: Partial<BillingOverview['current']> = {}): BillingOverview => ({
  current: { plan_key: 'pinhole', plan_name: 'Pinhole', state: 'active', cycle: null, period_end: null, grace_until: null, cancel_at_period_end: false, complimentary: false, suspended: false, degraded: false, extra_frames: 0, extra_seats: 0, ...current },
  limits: { frames: 2000, events: 2, seats: 1 },
  usage: { frames_used: 1500, events_used: 2, seats_used: 1 },
  plans: [
    { key: 'pinhole', name: 'Pinhole', kind: 'free', frame_limit: 2000, event_limit: 2, seat_limit: 1, prices: {} },
    { key: 'lens', name: 'Lens', kind: 'paid', frame_limit: 20000, event_limit: null, seat_limit: 1, prices: PRICES(29900) },
    { key: 'prime', name: 'Prime', kind: 'paid', frame_limit: 50000, event_limit: null, seat_limit: 1, prices: PRICES(54900) },
  ],
  cycles: [
    { key: 'monthly', label: 'Monthly', months: 1 },
    { key: 'quarterly', label: 'Quarterly', months: 3 },
    { key: 'half_yearly', label: 'Half-yearly', months: 6 },
    { key: 'annual', label: 'Annual', months: 12 },
  ],
  passes: [],
  pass_skus: [{ sku: 'single', label: 'Single Event Pass', count: 1, frames: 3000, valid_days: 90, price_paise: 29900 }],
  addons: { frames: { unit: 10000, month_paise: 9900 }, seats: { unit: 1, month_paise: 9900 } },
  gst_percent: 18,
  gateway: { provider: 'fake', available: true, mode: 'simulated' },
  billing_profile_complete: false,
  supplier_certified: false,
  can_manage: true,
  ...over,
})

const invoice = (over: Partial<Invoice> = {}): Invoice => ({
  id: 'i1',
  number: 'EL/INV/2026-27/000001',
  series: 'INV',
  kind: 'subscription',
  state: 'paid',
  lines: [{ description: 'Lens plan, monthly', quantity: 1, unit_paise: 29900, amount_paise: 29900 }],
  subtotal_paise: 29900,
  cgst_paise: 0,
  sgst_paise: 0,
  igst_paise: 5382,
  total_paise: 35282,
  customer: { name: 'Rao Studio', gstin: null, address: null },
  supplier: { name: 'EventLens', gstin: null, address: null },
  paid_at: '2026-12-17T09:00:00Z',
  paid_method: 'gateway',
  created_at: '2026-12-17T08:59:00Z',
  credit_note_of: null,
  reason: null,
  simulated: true,
  review_note: 'Layout draft: not reviewed by a chartered accountant and not a certified tax invoice until the supplier’s registration details are set.',
  gst_percent: 18,
  ...over,
})

// ---- the small rules ---------------------------------------------------------------------------------
describe('money, limits and plan arithmetic', () => {
  it('writes paise as rupees the Indian way', () => {
    expect(rupees(124900)).toBe('₹1,249')
    expect(rupees(95226)).toBe('₹952.26')
    expect(rupees(12345678)).toBe('₹1,23,456.78')
    expect(rupees(-5000)).toBe('−₹50')
    expect(rupees(null)).toBe('—')
    expect(limitText(null)).toBe('No limit')
    expect(limitText(20000)).toBe('20,000')
  })

  it('works out the per-month price and the saving of a longer period', () => {
    const lens = overview().plans[1]!
    expect(perMonth(lens, 'annual')).toBe(Math.round((29900 * 12 * 0.7) / 12))
    expect(saving(lens, 'annual')).toBe(30)
    expect(saving(lens, 'quarterly')).toBe(10)
    expect(saving(lens, 'monthly')).toBe(0)
    expect(saving(overview().plans[0]!, 'annual')).toBe(0) // a free plan has nothing to save
    expect(percent(1500, 2000)).toBe(75)
    expect(percent(5000, 2000)).toBe(100)
    expect(percent(5, null)).toBe(0)
    expect(CYCLE_LABEL.half_yearly).toBe('Half-yearly')
    expect(passStateText({ state: 'unused' } as never)).toBe('Not used yet')
  })

  it('recognises a plan-limit and a suspension answer, and nothing else', () => {
    const limit = new ApiError(402, 'Your Pinhole plan includes 2 live events.', { code: 'plan_limit', what: 'events', limit: 2, used: 2 }, 'plan_limit')
    expect(planLimitOf(limit)).toMatchObject({ kind: 'plan_limit', what: 'events', limit: 2, used: 2 })
    expect(planLimitOf(new ApiError(423, 'This workspace is suspended.', {}, 'workspace_suspended'))).toMatchObject({ kind: 'suspended' })
    expect(planLimitOf(new ApiError(402, 'x', {}, 'something_else'))).toBeNull()
    expect(planLimitOf(new Error('boom'))).toBeNull()
  })

  it('describes the new activity entries in plain words', () => {
    const row = (action: string, details = {}) => describeActivity({ action, details, decision: 'allow' } as never)
    expect(row('admin.suspended')).toMatch(/Platform support suspended/)
    expect(row('asset.review_approved', { count: 3 })).toBe('Approved 3 new photos')
    expect(row('event.ai.auto_rescan', { queued: 1 })).toMatch(/1 photo to be scanned again/)
    expect(row('user.password_reset')).toMatch(/all sessions signed out/)
  })
})

// ---- the new poster designs ------------------------------------------------------------------------------
describe('poster designs of Phase 22', () => {
  it('offers six designs and keeps every one of them on the page at every size', () => {
    expect(Object.keys(TEMPLATES)).toEqual(['photo', 'focus', 'color', 'frame', 'stripe', 'minimal'])
    for (const size of Object.keys(SIZES) as SizeKey[])
      for (const template of ['frame', 'stripe', 'minimal'] as TemplateKey[])
        for (const showStudio of [true, false]) {
          const l = computeLayout({ size, template, showPhoto: true, showStudio })
          const where = `${size}/${template}/${showStudio}`
          expect(l.qr.w, where).toBeGreaterThanOrEqual(l.w * 0.4)
          expect(l.qr.y + l.qr.h, where).toBeLessThanOrEqual(l.footer ? l.footer.y : l.h)
          if (template === 'frame') {
            expect(l.border, where).toBeGreaterThan(0)
            const edge = Math.round(l.w * 0.035) + (l.border ?? 0)
            expect(l.qr.x, where).toBeGreaterThan(edge) // the code never touches the border
            if (l.footer) expect(l.footer.y + l.footer.h, where).toBeLessThanOrEqual(l.h - edge)
          }
          if (template === 'stripe' && l.band) {
            expect(l.band.y, where).toBeLessThanOrEqual(l.qr.y)
            expect(l.band.y + l.band.h, where).toBeGreaterThanOrEqual(l.qr.y + l.qr.h)
            expect(l.text.y + l.text.h, where).toBeLessThanOrEqual(l.band.y + 1) // the headline stays above the band
          }
        }
  })
})

// ---- the subscription page ----------------------------------------------------------------------------------
describe('the Subscription page', () => {
  const owner = me(caps(['billing.view', 'billing.manage']))

  it('shows the plan, the meters, draft prices without GST, and what is not built is not offered', async () => {
    mockFetch({ ...shell(owner), 'GET /api/workspaces/o1/billing': { body: overview() }, 'GET /api/workspaces/o1/billing/invoices': { body: [] }, 'GET /api/workspaces/o1/billing/profile': { body: { legal_name: null, gstin: null, address: null, state_code: null, billing_email: null } } })
    renderApp(<AppRoutes />, '/app/subscription')
    expect(await screen.findByTestId('current-plan')).toHaveTextContent('Pinhole')
    const frames = screen.getByTestId('meter-frames')
    expect(within(frames).getByText('1,500')).toBeInTheDocument()
    expect(within(frames).getByRole('progressbar', { name: 'Frames used' })).toHaveAttribute('aria-valuenow', '75')
    expect(screen.getAllByText(/before GST/).length).toBeGreaterThan(0)
    expect(screen.getByText(/prices shown are drafts/i)).toBeInTheDocument()
    expect(screen.getByText(/not certified tax invoices/)).toBeInTheDocument()
    for (const later of ['Original Vault', 'Keepsake', 'Sponsor Strip', 'own domain']) expect(screen.queryByText(new RegExp(later, 'i'))).toBeNull()
    expect(screen.getByText(/Simulated payments/)).toBeInTheDocument()
  })

  it('lists an invoice from the light rows the server sends (no line items), without breaking the page', async () => {
    const { lines: _l, customer: _c, supplier: _s, ...row } = invoice()
    mockFetch({ ...shell(owner), 'GET /api/workspaces/o1/billing': { body: overview() }, 'GET /api/workspaces/o1/billing/invoices': { body: [{ ...row, description: 'Lens plan, every 12 months' }] }, 'GET /api/workspaces/o1/billing/profile': { body: {} } })
    renderApp(<AppRoutes />, '/app/subscription')
    expect(await screen.findByText('Lens plan, every 12 months')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: row.number as string })).toHaveAttribute('href', '/app/subscription/invoices/i1')
  })

  it('changes the prices when the billing period changes', async () => {
    const user = userEvent.setup()
    mockFetch({ ...shell(owner), 'GET /api/workspaces/o1/billing': { body: overview() }, 'GET /api/workspaces/o1/billing/invoices': { body: [] }, 'GET /api/workspaces/o1/billing/profile': { body: {} } })
    renderApp(<AppRoutes />, '/app/subscription')
    await user.click(await screen.findByRole('radio', { name: 'Monthly' }))
    expect(screen.getByTestId('price-lens')).toHaveTextContent('₹299')
    await user.click(screen.getByRole('radio', { name: 'Annual' }))
    expect(screen.getByTestId('price-lens')).toHaveTextContent('₹2,511.6') // 29,900 x 12 x 0.7 = 251,160 paise
  })

  it('walks a simulated purchase, says plainly that no money moves, and refreshes when it is paid', async () => {
    const user = userEvent.setup()
    let paid = false
    const { calls } = mockFetch({
      ...shell(owner),
      'GET /api/workspaces/o1/billing': () => ({ body: paid ? overview({}, { plan_key: 'lens', plan_name: 'Lens', cycle: 'monthly', period_end: '2027-01-17T00:00:00Z' }) : overview() }),
      'GET /api/workspaces/o1/billing/invoices': { body: [] },
      'GET /api/workspaces/o1/billing/profile': { body: {} },
      'POST /api/workspaces/o1/billing/checkout': { status: 201, body: { invoice: invoice({ state: 'open', number: null, paid_at: null }), checkout: { kind: 'simulated', order_ref: 'sim_order_1' } } },
      'POST /api/workspaces/o1/billing/simulate/i1': () => {
        paid = true
        return { body: { result: 'applied', invoice: invoice() } }
      },
    })
    renderApp(<AppRoutes />, '/app/subscription')
    await user.click(await screen.findByRole('radio', { name: 'Monthly' }))
    await user.click(screen.getByRole('button', { name: /Choose Lens/ }))
    const dlg = await screen.findByRole('dialog')
    await user.click(within(dlg).getByRole('button', { name: 'Continue' }))
    expect(await within(dlg).findByText(/SIMULATED: no money moves/)).toBeInTheDocument()
    expect(within(dlg).getByText('IGST')).toBeInTheDocument()
    expect(within(dlg).getByText('₹352.82')).toBeInTheDocument()
    await user.click(within(dlg).getByRole('button', { name: 'Simulate a successful payment' }))
    expect(await within(dlg).findByText(/Paid\. Invoice EL\/INV\/2026-27\/000001 was issued/)).toBeInTheDocument()
    expect(JSON.parse(String(calls.find((c) => c.key.endsWith('/checkout'))!.body))).toEqual({ kind: 'subscription', plan: 'lens', cycle: 'monthly' })
    await waitFor(() => expect(screen.getByTestId('current-plan')).toHaveTextContent('Lens'))
  })

  it('says online payment is off, and offers no way to buy, when no payment service is set up', async () => {
    mockFetch({ ...shell(owner), 'GET /api/workspaces/o1/billing': { body: overview({ gateway: { provider: 'none', available: false, mode: 'off' } }) }, 'GET /api/workspaces/o1/billing/invoices': { body: [] }, 'GET /api/workspaces/o1/billing/profile': { body: {} } })
    renderApp(<AppRoutes />, '/app/subscription')
    expect(await screen.findByText(/Online payment is not switched on/)).toBeInTheDocument()
    expect(screen.queryByText(/Simulated payments/)).toBeNull()
  })

  it('shows what a suspended or lapsed workspace may still do, and never claims data was removed', async () => {
    mockFetch({ ...shell(owner), 'GET /api/workspaces/o1/billing': { body: overview({}, { suspended: true }) }, 'GET /api/workspaces/o1/billing/invoices': { body: [] }, 'GET /api/workspaces/o1/billing/profile': { body: {} } })
    renderApp(<AppRoutes />, '/app/subscription')
    expect(await screen.findByText('This workspace is suspended')).toBeInTheDocument()
    expect(screen.getByText(/still view and download everything/)).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /Choose (Lens|Prime)/ })[0]).toBeDisabled()
  })

  it('lets someone who may only view see the plan but not change it', async () => {
    mockFetch({ ...shell(me(caps(['billing.view']))), 'GET /api/workspaces/o1/billing': { body: overview({ can_manage: false }) }, 'GET /api/workspaces/o1/billing/invoices': { body: [] }, 'GET /api/workspaces/o1/billing/profile': { body: {} } })
    renderApp(<AppRoutes />, '/app/subscription')
    expect(await screen.findByText(/Only the workspace owner, or someone they allow, can change them/)).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /Choose Lens/ })[0]).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Save billing details' })).toBeNull()
  })

  it('shows only usage, and never asks for billing, to a member without billing.view', async () => {
    const { calls } = mockFetch(shell(me(caps([]))))
    renderApp(<AppRoutes />, '/app/subscription')
    expect(await screen.findByText(/managed by the workspace owner/)).toBeInTheDocument()
    expect(calls.some((c) => c.key.includes('/billing'))).toBe(false)
  })

  it('shows an invoice with its tax split, the draft note and the simulated mark', async () => {
    mockFetch({ ...shell(owner), 'GET /api/workspaces/o1/billing/invoices/i1': { body: invoice() } })
    renderApp(<AppRoutes />, '/app/subscription/invoices/i1')
    expect(await screen.findByTestId('invoice-number')).toHaveTextContent('EL/INV/2026-27/000001')
    expect(screen.getByText('IGST (18%)')).toBeInTheDocument()
    expect(screen.getAllByText('₹352.82').length).toBeGreaterThan(0)
    expect(screen.getByText(/not a certified tax invoice/)).toBeInTheDocument()
    expect(screen.getByText(/SIMULATED payment: no money moved/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Print or save as PDF' })).toBeInTheDocument()
  })

  it('shows the plan-limit notice, with a link to the plans, when creating an event is refused', async () => {
    const user = userEvent.setup()
    mockFetch({
      ...shell(owner),
      'GET /api/workspaces/o1/members': { body: [] },
      'POST /api/events': { status: 402, body: { detail: { code: 'plan_limit', message: 'Your Pinhole plan includes 2 live events, all in use.', what: 'events', limit: 2, used: 2 } } },
    })
    renderApp(<AppRoutes />, '/app/events/new')
    await user.type(await screen.findByLabelText('Event name'), 'Third')
    await user.click(screen.getByRole('button', { name: 'Create without client details' }))
    expect(await screen.findByText('Your plan’s limit is reached')).toBeInTheDocument()
    expect(screen.getByText(/Nothing was removed or hidden/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'See plans' })).toHaveAttribute('href', '/app/subscription')
  })
})

// ---- the platform administration console ------------------------------------------------------------------------
describe('the platform administration console', () => {
  it('is not there for anyone who is not an administrator, and asks the server for nothing', async () => {
    const { calls } = mockFetch(shell(me(caps([]))))
    renderApp(<AppRoutes />, '/admin')
    expect(await screen.findByText('Page not found')).toBeInTheDocument()
    expect(calls.some((c) => c.key.includes('/api/admin'))).toBe(false)
  })

  const row = { id: 'o9', name: 'Mehta Photography', created_at: '2026-12-01T00:00:00Z', owners: [{ name: 'Ira Mehta', email: 'ira@example.com', verified: true }], plan_key: 'lens', plan_name: 'Lens', state: 'active', period_end: '2027-01-01T00:00:00Z', suspended: false, frames_used: 120, events_used: 3, seats_used: 1, frame_limit: 20000 }
  const detail = { ...row, suspended_at: null, suspended_reason: null, storage_quota_bytes: null, subscription: null, billing_profile: null, passes: [], invoices: [], admin_actions: [], photo_count: 120, event_count: 3 }
  const admin = me(caps([]), { is_platform_admin: true })

  it('lists workspaces with counts only, and the simulated payment service is named as such', async () => {
    mockFetch({
      ...shell(admin),
      'GET /api/admin/overview': { body: { workspaces: 2, suspended: 0, by_plan: { lens: 1, founders: 1 }, by_state: {}, mrr_paise_estimate: 29900, paid_this_month_paise: 35282, open_orders: 0, gateway: { provider: 'fake', available: true }, note: 'The monthly figure is an estimate.' } },
      'GET /api/admin/workspaces': { body: { total: 1, items: [row] } },
    })
    renderApp(<AppRoutes />, '/admin')
    expect(await screen.findByRole('link', { name: 'Mehta Photography' })).toHaveAttribute('href', '/admin/workspaces/o9')
    expect(screen.getByText('ira@example.com')).toBeInTheDocument()
    expect(screen.getByText(/SIMULATED \(no money moves\)/)).toBeInTheDocument()
    expect(screen.queryByText(/photo\.jpg|selfie|guest/i)).toBeNull()
  })

  it('will not suspend a workspace without a reason, and sends the reason with the request', async () => {
    const user = userEvent.setup()
    const { calls } = mockFetch({
      ...shell(admin),
      'GET /api/admin/workspaces/o9': { body: detail },
      'GET /api/admin/plans': { body: [] },
      'POST /api/admin/workspaces/o9/suspend': { body: { ...row, suspended: true } },
    })
    renderApp(<AppRoutes />, '/admin/workspaces/o9')
    await user.click(await screen.findByRole('button', { name: 'Suspend' }))
    const dlg = await screen.findByRole('dialog')
    const go = within(dlg).getByRole('button', { name: 'Suspend' })
    expect(go).toBeDisabled()
    await user.type(within(dlg).getByLabelText(/Reason/), 'ab')
    expect(go).toBeDisabled() // at least three characters
    await user.type(within(dlg).getByLabelText(/Reason/), 'c dispute')
    expect(go).toBeEnabled()
    await user.click(go)
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /api/admin/workspaces/o9/suspend')).toBe(true))
    expect(JSON.parse(String(calls.find((c) => c.key.endsWith('/suspend'))!.body))).toEqual({ reason: 'abc dispute' })
  })
})

// ---- confirming the address and resetting a password -----------------------------------------------------------------
describe('e-mail links', () => {
  it('asks for a reset and answers the same however the address is known', async () => {
    const user = userEvent.setup()
    mockFetch({ 'GET /api/auth/me': { status: 401, body: {} }, 'POST /api/auth/forgot-password': { body: { status: 'ok', mail_configured: true } } })
    renderApp(<AppRoutes />, '/forgot-password')
    await user.type(await screen.findByLabelText('Email'), 'nobody@example.com')
    await user.click(screen.getByRole('button', { name: 'Send the link' }))
    expect(await screen.findByText(/If an account uses/)).toBeInTheDocument()
    expect(screen.getByText(/Nothing tells you whether the address has an account/)).toBeInTheDocument()
  })

  it('says so, instead of pretending, when the server cannot send e-mail', async () => {
    const user = userEvent.setup()
    mockFetch({ 'GET /api/auth/me': { status: 401, body: {} }, 'POST /api/auth/forgot-password': { body: { status: 'ok', mail_configured: false } } })
    renderApp(<AppRoutes />, '/forgot-password')
    await user.type(await screen.findByLabelText('Email'), 'a@example.com')
    await user.click(screen.getByRole('button', { name: 'Send the link' }))
    expect(await screen.findByText(/not set up to send e-mail yet/)).toBeInTheDocument()
  })

  it('links to it from the sign-in page', async () => {
    mockFetch({ 'GET /api/auth/me': { status: 401, body: {} } })
    renderApp(<AppRoutes />, '/login')
    expect(await screen.findByRole('link', { name: 'Forgot your password?' })).toHaveAttribute('href', '/forgot-password')
  })

  it('reads the reset link from the fragment, checks the two passwords, and sends the token in the body', async () => {
    const user = userEvent.setup()
    window.location.hash = '#token=abc.123.sig'
    const { calls } = mockFetch({ 'GET /api/auth/me': { status: 401, body: {} }, 'POST /api/auth/reset-password': { status: 204 } })
    renderApp(<AppRoutes />, '/reset-password')
    await user.type(await screen.findByLabelText('New password'), 'A-long-new-passphrase')
    await user.type(screen.getByLabelText('Type it again'), 'A-long-new-passphras')
    expect(screen.getByText('The two passwords differ.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Change password' })).toBeDisabled()
    await user.type(screen.getByLabelText('Type it again'), 'e')
    await user.click(screen.getByRole('button', { name: 'Change password' }))
    expect(await screen.findByText(/every session was signed out/)).toBeInTheDocument()
    expect(JSON.parse(String(calls.find((c) => c.key === 'POST /api/auth/reset-password')!.body))).toEqual({ token: 'abc.123.sig', new_password: 'A-long-new-passphrase' })
  })

  it('refuses a reset page that has no token, without calling the server', async () => {
    const { calls } = mockFetch({ 'GET /api/auth/me': { status: 401, body: {} } })
    renderApp(<AppRoutes />, '/reset-password')
    expect(await screen.findByText(/This link is incomplete/)).toBeInTheDocument()
    expect(calls.some((c) => c.key.includes('reset-password'))).toBe(false)
  })

  it('confirms the address from the link and tells a failed one how to get a new link', async () => {
    window.location.hash = '#token=good.token.value'
    mockFetch({ 'GET /api/auth/me': { status: 401, body: {} }, 'POST /api/auth/verify-email': { body: { status: 'verified' } } })
    const first = renderApp(<AppRoutes />, '/verify-email')
    expect(await screen.findByText(/Your e-mail address is confirmed/)).toBeInTheDocument()
    expect(screen.queryByText('One moment.')).toBeNull() // the waiting words are gone once it is done
    first.unmount()
    vi.unstubAllGlobals()
    queryClient.clear()
    window.location.hash = '#token=old.token.value'
    mockFetch({ 'GET /api/auth/me': { status: 401, body: {} }, 'POST /api/auth/verify-email': { status: 400, body: { detail: 'This link is not valid or has expired. Ask for a new one.' } } })
    renderApp(<AppRoutes />, '/verify-email')
    expect(await screen.findByText(/not valid or has expired/)).toBeInTheDocument()
  })

  it('shows a banner while the address is not confirmed, and is honest when no mail can be sent', async () => {
    const user = userEvent.setup()
    mockFetch({ ...shell(me(caps([]), { email_verified: false })), 'POST /api/auth/verify-email/send': { body: { status: 'not_configured', mail_configured: false } } })
    renderApp(<AppRoutes />, '/app')
    expect(await screen.findByText(/Please confirm your e-mail address/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Send the link' }))
    expect(await screen.findByText(/cannot send e-mail yet, so no message was sent/)).toBeInTheDocument()
  })

  it('shows no banner once confirmed', async () => {
    mockFetch(shell(me(caps([]), { email_verified: true })))
    renderApp(<AppRoutes />, '/app')
    await screen.findAllByText('Rao Studio')
    expect(screen.queryByText(/Please confirm your e-mail address/)).toBeNull()
  })
})

// ---- the approval queue ----------------------------------------------------------------------------------------------
describe('the approval queue', () => {
  const ev = (over: Record<string, unknown> = {}) => ({ id: 'e1', org_id: 'o1', name: 'Mehta wedding', state: 'active', face_search_enabled: false, kind: 'event', watermark_text: null, created_at: '2026-12-01T00:00:00Z', asset_count: 4, access: ['uploads.review', 'assets.read', 'event.view', 'assets.trash'], review_new_uploads: true, pending_review: 2, ...over })
  const item = (id: string, name: string) => ({ id, filename: name, thumb_url: `/api/assets/${id}/thumb`, uploaded_by: 'Ben Lee', uploaded_at: '2026-12-17T08:00:00Z', status: 'ready' })
  const world = () => ({
    ...shell(me(caps([]))),
    'GET /api/events/e1': { body: ev() },
    'GET /api/events/e1/review': { body: { enabled: true, pending: 2, items: [item('a1', 'first.jpg'), item('a2', 'second.jpg')] } },
    'GET /api/events/e1/removal-requests': { body: { open: 0, items: [] } },
    'GET /api/events/e1/trash-count': { body: { count: 0 } },
  })

  it('lists the waiting photos, and approves exactly the ones that were chosen', async () => {
    const user = userEvent.setup()
    const { calls } = mockFetch({ ...world(), 'POST /api/events/e1/review/approve': { body: { approved: 1, pending: 1 } } })
    renderApp(<AppRoutes />, '/app/events/e1/review')
    await user.click(await screen.findByRole('checkbox', { name: 'Choose second.jpg' }))
    expect(screen.getByRole('button', { name: /^Approve 1$/ })).toBeEnabled()
    await user.click(screen.getByRole('button', { name: /^Approve 1$/ }))
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /api/events/e1/review/approve')).toBe(true))
    expect(JSON.parse(String(calls.find((c) => c.key.endsWith('/review/approve'))!.body))).toEqual({ ids: ['a2'] })
  })

  it('rejects nothing until something is chosen, and says what rejecting does elsewhere on the page', async () => {
    mockFetch(world())
    renderApp(<AppRoutes />, '/app/events/e1/review')
    expect(await screen.findByRole('button', { name: /^Reject/ })).toBeDisabled()
    expect(screen.getByText(/Guests cannot see them until you approve them/)).toBeInTheDocument()
  })

  it('shows the Needs approval tab with the waiting count only to those who may review', async () => {
    mockFetch(world())
    const first = renderApp(<AppRoutes />, '/app/events/e1')
    const tab = await screen.findByRole('link', { name: /Needs approval/ })
    expect(within(tab).getByLabelText('2 photos waiting for approval')).toBeInTheDocument()
    first.unmount()
    vi.unstubAllGlobals()
    queryClient.clear()
    mockFetch({ ...world(), 'GET /api/events/e1': { body: ev({ access: ['assets.read', 'event.view'] }) } })
    renderApp(<AppRoutes />, '/app/events/e1')
    await screen.findByText('EVENT CONTROL CENTER')
    expect(screen.queryByRole('link', { name: /Needs approval/ })).toBeNull()
  })
})

// ---- the saved poster design ------------------------------------------------------------------------------------------
describe('the QR poster designer saves its design', () => {
  const event = { id: 'e1', org_id: 'o1', name: 'Mehta wedding', state: 'active', face_search_enabled: true, kind: 'event', watermark_text: null, created_at: '2026-12-01T00:00:00Z', asset_count: 0, event_date: null, location: null, cover_url: null } as unknown as EventItem
  const design = { template: 'frame', size: 'story', headline: 'Find your photos', subline: 'Take a selfie.', accent: '#7a4b2a', font: 'playfair', show_photo: true, show_studio: true, show_date: true, show_place: true, background_asset_id: null }

  it('brings back the design saved last time, offers the JPEG for the phone story, and saves what is on screen', async () => {
    const user = userEvent.setup()
    const { calls } = mockFetch({
      'GET /api/events/e1/poster-design': { body: { design } },
      'GET /api/workspaces/o1': { status: 404, body: {} },
      'PUT /api/events/e1/poster-design': ({ body }) => ({ body: { design: JSON.parse(String(body)) } }),
    })
    renderApp(<QrStudioDialog created={{ id: 'g1', path: '/g/token' }} event={event} onClose={() => {}} />)
    await screen.findByRole('dialog')
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Headline' })).toHaveValue('Find your photos'))
    expect(screen.getByRole('button', { name: 'Download JPEG' })).toBeInTheDocument() // the story size
    expect(screen.getByRole('button', { name: 'Download PDF' })).toBeDisabled() // screen-only: no paper size
    await user.click(screen.getByRole('button', { name: 'Save this design' }))
    await waitFor(() => expect(calls.some((c) => c.key === 'PUT /api/events/e1/poster-design')).toBe(true))
    const sent = JSON.parse(String(calls.find((c) => c.key === 'PUT /api/events/e1/poster-design')!.body))
    expect(sent).toMatchObject({ template: 'frame', size: 'story', headline: 'Find your photos', font: 'playfair', accent: '#7a4b2a', background_asset_id: null })
    expect(JSON.stringify(sent)).not.toMatch(/token/) // the link's secret is never part of what is saved
  })
})
