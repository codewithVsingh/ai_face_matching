/** 22.4: paying by the payment window, automatic payment, a studio's own account, the client's "Pay now". */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { OnlinePayments } from '../features/crm/OnlinePayments'
import { openRazorpay } from '../lib/razorpay'
import { queryClient } from '../lib/session'
import DocumentPage from '../pages/crm/DocumentPage'
import { mockFetch, renderApp } from './utils'

vi.mock('../lib/razorpay', () => ({ openRazorpay: vi.fn() }))
vi.mock('../features/crm/bits', async (original) => ({
  ...(await original<typeof import('../features/crm/bits')>()),
  useCrm: () => ({ org: 'o1', canManage: true, canView: true, financeView: true, financeManage: true }),
}))

afterEach(() => {
  vi.unstubAllGlobals()
  vi.mocked(openRazorpay).mockReset()
  queryClient.clear()
})

const invoice = (over: object = {}) => ({
  kind: 'invoice', number: 'INV-0001', title: 'Wedding cover', studio_name: 'Rao Studio', has_logo: false, brand_color: null,
  client_name: 'Asha', client_address: null, client_tax_id: null, currency: 'INR', lines: [],
  subtotal_minor: 500000, tax_minor: 0, total_minor: 500000, body: '', issued_on: '2026-12-01', due_on: null, expired: false,
  decision: null, decided_at: null, decided_name: null, can_decide: false, fingerprint: null, status: 'unpaid', paid_minor: 0,
  balance_minor: 500000, payment_instructions: null, online_pay: { simulated: false },
  ...over,
})
const atDoc = () => renderApp(<Routes><Route path="d/:token" element={<DocumentPage />} /></Routes>, '/d/tok')

describe('a client pays an invoice', () => {
  it('opens the payment window and sends the server what came back to be checked', async () => {
    const user = userEvent.setup()
    vi.mocked(openRazorpay).mockResolvedValue({ payment_ref: 'pay_1', signature: 'a'.repeat(64) })
    const net = mockFetch({
      'GET /api/doc/tok': { body: invoice() },
      'POST /api/doc/tok/pay': { body: { kind: 'razorpay', order_ref: 'order_1', key_id: 'rzp_test_x', amount_paise: 500000 } },
      'POST /api/doc/tok/pay/confirm': { body: { state: 'paid' } },
    } as never)
    atDoc()
    await user.click(await screen.findByRole('button', { name: 'Pay ₹5,000.00 now' }))
    expect(await screen.findByText('Thank you. Your payment was received.')).toBeInTheDocument()
    expect(vi.mocked(openRazorpay).mock.calls[0]![0]).toMatchObject({ key: 'rzp_test_x', order_id: 'order_1', name: 'Rao Studio' })
    const sent = net.calls.find((c) => c.key === 'POST /api/doc/tok/pay/confirm')!
    expect(JSON.parse(String(sent.body))).toEqual({ order_ref: 'order_1', payment_ref: 'pay_1', signature: 'a'.repeat(64) })
  })

  it('does not say anything was paid when the window is closed', async () => {
    const user = userEvent.setup()
    vi.mocked(openRazorpay).mockResolvedValue(null)
    const net = mockFetch({
      'GET /api/doc/tok': { body: invoice() },
      'POST /api/doc/tok/pay': { body: { kind: 'razorpay', order_ref: 'order_1', key_id: 'rzp_test_x', amount_paise: 500000 } },
    } as never)
    atDoc()
    await user.click(await screen.findByRole('button', { name: /now$/ }))
    await waitFor(() => expect(openRazorpay).toHaveBeenCalled())
    expect(net.calls.some((c) => c.key.endsWith('/confirm'))).toBe(false)
    expect(screen.queryByText(/payment was received/)).toBeNull()
  })

  it('labels the practice service as simulated', async () => {
    const user = userEvent.setup()
    const net = mockFetch({
      'GET /api/doc/tok': { body: invoice({ online_pay: { simulated: true } }) },
      'POST /api/doc/tok/pay': { body: { kind: 'simulated', order_ref: 'sim_1', amount_paise: 500000 } },
      'POST /api/doc/tok/pay/simulate': { body: { result: 'applied' } },
    } as never)
    atDoc()
    await user.click(await screen.findByRole('button', { name: /now$/ }))
    expect(await screen.findByText(/SIMULATED: no money moves/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Simulate a successful payment' }))
    expect(await screen.findByText('Thank you. Your payment was received.')).toBeInTheDocument()
    expect(JSON.parse(String(net.calls.find((c) => c.key.endsWith('/simulate'))!.body))).toEqual({ order_ref: 'sim_1', outcome: 'paid' })
  })

  it('has no pay button when the studio cannot take it', async () => {
    mockFetch({ 'GET /api/doc/tok': { body: invoice({ online_pay: null }) } } as never)
    atDoc()
    expect(await screen.findByText('Wedding cover', { exact: false })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /now$/ })).toBeNull()
  })
})

const account = (over: object = {}) => ({
  configured: false, provider: null, key_id: null, enabled: false, usable: false, webhook_url: null,
  events: ['payment.captured', 'refund.processed'], can_edit: true, simulation_allowed: false, ...over,
})

describe('a studio’s own payment account', () => {
  it('saves the keys with the password, then shows the webhook address and forgets the secrets', async () => {
    const user = userEvent.setup()
    const net = mockFetch({
      'GET /api/workspaces/o1/crm/gateway': { body: account() },
      'PUT /api/workspaces/o1/crm/gateway': { body: account({ configured: true, provider: 'razorpay', key_id: 'rzp_test_x', enabled: true, usable: true, webhook_url: 'https://x.example/api/billing/studio/h1' }) },
    } as never)
    renderApp(<OnlinePayments />)
    await user.type(await screen.findByRole('textbox', { name: 'Key ID' }), 'rzp_test_x')
    await user.type(screen.getByLabelText('Key secret'), 'secret-key-1')
    await user.type(screen.getByLabelText('Webhook secret'), 'secret-hook-1')
    await user.type(screen.getByLabelText('Your password'), 'my password')
    await user.click(screen.getByRole('button', { name: 'Save payment account' }))
    expect(await screen.findByTestId('webhook-url')).toHaveTextContent('/api/billing/studio/h1')
    expect(JSON.parse(String(net.calls.find((c) => c.key.startsWith('PUT'))!.body))).toEqual({
      provider: 'razorpay', key_id: 'rzp_test_x', key_secret: 'secret-key-1', webhook_secret: 'secret-hook-1', enabled: true, current_password: 'my password',
    })
    expect(screen.getByLabelText('Key secret')).toHaveValue('')
    expect(screen.queryByText(/practice payment service/)).toBeNull()
  })

  it('lets someone who is not an owner see only whether it is on', async () => {
    mockFetch({ 'GET /api/workspaces/o1/crm/gateway': { body: account({ can_edit: false, configured: true, enabled: true }) } } as never)
    renderApp(<OnlinePayments />)
    const note = await screen.findByText(/Online payment is on/)
    expect(within(note.closest('div')!).queryByRole('button')).toBeNull()
  })
})
