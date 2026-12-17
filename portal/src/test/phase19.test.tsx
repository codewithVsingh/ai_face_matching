import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'
import type { PublicDoc } from '../api/crm'
import { describeActivity } from '../lib/activity'
import { emptyRow, LinesEditor, rowsToLines } from '../features/crm/LinesEditor'
import type { Row } from '../features/crm/LinesEditor'
import { bpToPercent, formatMoney, parseMajor, parseQty, percentToBp, previewTotals, qtyText, toMajorText } from '../features/crm/money'
import { queryClient } from '../lib/session'
import { forgetWorkspace } from '../lib/workspace'
import DocumentPage from '../pages/crm/DocumentPage'
import EnquiryPage from '../pages/crm/EnquiryPage'
import { mockFetch, renderApp } from './utils'

beforeEach(() => forgetWorkspace())
afterEach(() => {
  vi.unstubAllGlobals()
  queryClient.clear()
})

describe('money', () => {
  it('rounds exactly like the server: half away from zero, once per line, tax on the net', () => {
    // the same vectors as backend/tests/test_phase19_money.py
    const a = previewTotals([{ description: 'x', qty_x100: 100, unit_minor: 5000050, discount_bp: 1000, tax_bp: 1800 }], 0)
    expect(a.lines[0]).toEqual({ net: 4500045, tax: 810008 })
    expect(a.total).toBe(4500045 + 810008)
    const b = previewTotals([{ description: 'x', qty_x100: 150, unit_minor: 333, discount_bp: 0, tax_bp: 500 }], 0)
    expect(b.lines[0]).toEqual({ net: 500, tax: 25 })
    // a line without its own tax takes the workspace default
    expect(previewTotals([{ description: 'x', qty_x100: 100, unit_minor: 10000, discount_bp: 0 }], 1800).tax).toBe(1800)
    // a negative (flat discount) line rounds away from zero as well
    expect(previewTotals([{ description: 'x', qty_x100: 150, unit_minor: -333, discount_bp: 0, tax_bp: 0 }], 0).subtotal).toBe(-500)
  })

  it('reads and writes amounts in whole minor units for the currency', () => {
    expect(parseMajor('1,234.50', 'INR')).toBe(123450)
    expect(parseMajor('1234.5', 'INR')).toBe(123450)
    expect(parseMajor('12.345', 'INR')).toBeNull()
    expect(parseMajor('abc', 'INR')).toBeNull()
    expect(parseMajor('1500', 'JPY')).toBe(1500)
    expect(parseMajor('1500.5', 'JPY')).toBeNull()
    expect(toMajorText(123450, 'INR')).toBe('1234.50')
    expect(toMajorText(1500, 'JPY')).toBe('1500')
    expect(formatMoney(null, 'INR')).toBe('—')
    expect(formatMoney(123450, 'USD')).toContain('1,234.50')
  })

  it('reads percentages and quantities strictly', () => {
    expect(percentToBp('18')).toBe(1800)
    expect(percentToBp('7.5%')).toBe(750)
    expect(percentToBp('100.01')).toBeNull()
    expect(percentToBp('-1')).toBeNull()
    expect(bpToPercent(1800)).toBe('18')
    expect(parseQty('1.5')).toBe(150)
    expect(parseQty('0')).toBeNull()
    expect(qtyText(150)).toBe('1.50')
    expect(qtyText(200)).toBe('2')
  })
})

describe('the lines editor', () => {
  function Harness({ initial }: { initial: Row[] }) {
    const [rows, setRows] = useState(initial)
    return <LinesEditor rows={rows} onChange={setRows} currency="INR" defaultTaxBp={1800} />
  }

  it('shows live totals that follow what is typed', async () => {
    const user = userEvent.setup()
    renderApp(<Harness initial={[{ ...emptyRow(), description: 'Wedding day', unit: '1000.00' }]} />)
    expect(screen.getAllByText(/1,180\.00/).length).toBeGreaterThan(0) // 1,000 + 18 % default tax
    await user.clear(screen.getByLabelText('Quantity, line 1'))
    await user.type(screen.getByLabelText('Quantity, line 1'), '2')
    await waitFor(() => expect(screen.getAllByText(/2,360\.00/).length).toBeGreaterThan(0))
  })

  it('does not turn half-typed rows into lines', () => {
    expect(rowsToLines([{ ...emptyRow(), description: 'Album' }], 'INR')).toBeNull() // no price yet
    expect(rowsToLines([{ ...emptyRow(), description: 'Album', unit: '500' }], 'INR')).toEqual([{ description: 'Album', qty_x100: 100, unit_minor: 50000, discount_bp: 0, tax_bp: null }])
  })
})

const doc = (over: Partial<PublicDoc> = {}): PublicDoc => ({
  kind: 'quote',
  number: 'Q-0001',
  title: 'Wedding coverage',
  studio_name: 'Rao Studio',
  has_logo: false,
  brand_color: null,
  client_name: 'Meera Nair',
  client_address: null,
  client_tax_id: null,
  currency: 'INR',
  lines: [{ description: 'Two photographers', qty_x100: 100, unit_minor: 5000000, discount_bp: 0, tax_bp: 0, net_minor: 5000000, tax_minor: 0 }],
  subtotal_minor: 5000000,
  tax_minor: 0,
  total_minor: 5000000,
  body: 'Thank you for choosing us.',
  issued_on: '2030-01-01',
  due_on: '2030-01-31',
  expired: false,
  decision: null,
  decided_at: null,
  decided_name: null,
  can_decide: true,
  fingerprint: null,
  status: null,
  paid_minor: null,
  balance_minor: null,
  payment_instructions: null,
  ...over,
})
const atDoc = (token: string) => renderApp(<Routes><Route path="d/:token" element={<DocumentPage />} /></Routes>, `/d/${token}`)

describe('the private document page', () => {
  it('asks search engines to skip it and shows the quotation', async () => {
    mockFetch({ 'GET /api/doc/tok.1': { body: doc() } })
    atDoc('tok.1')
    expect(await screen.findByRole('heading', { name: 'Wedding coverage' })).toBeInTheDocument()
    expect(screen.getByText('Two photographers')).toBeInTheDocument()
    expect(document.head.querySelector('meta[name="robots"]')?.getAttribute('content')).toContain('noindex')
  })

  it('answers every unusable link in the same way', async () => {
    mockFetch({ 'GET /api/doc/bad.1': { status: 404, body: { detail: 'Not found' } } })
    atDoc('bad.1')
    expect(await screen.findByText('This link is not working')).toBeInTheDocument()
  })

  it('needs the confirmation tick before a quotation can be accepted, then shows the reply', async () => {
    const user = userEvent.setup()
    const { calls } = mockFetch({
      'GET /api/doc/tok.1': { body: doc() },
      'POST /api/doc/tok.1/decision': { body: doc({ decision: 'accepted', decided_at: '2030-01-02T10:00:00Z', can_decide: false }) },
    })
    atDoc('tok.1')
    const accept = await screen.findByRole('button', { name: 'Accept quotation' })
    expect(accept).toBeDisabled()
    await user.click(screen.getByRole('checkbox'))
    await user.click(accept)
    expect(await screen.findByText(/You accepted this quotation/)).toBeInTheDocument()
    const sent = calls.find((c) => c.key === 'POST /api/doc/tok.1/decision')
    expect(JSON.parse(String(sent?.body))).toMatchObject({ decision: 'accepted', confirm: true })
  })

  it('records a contract agreement only with a typed name and says it is not a certified signature', async () => {
    const user = userEvent.setup()
    const { calls } = mockFetch({
      'GET /api/doc/c.1': { body: doc({ kind: 'contract', number: 'C-0001', lines: [], subtotal_minor: 0, total_minor: 0, body: 'The photographer will deliver 300 photos.' }) },
      'POST /api/doc/c.1/decision': { body: doc({ kind: 'contract', decision: 'agreed', decided_name: 'Meera Nair', decided_at: '2030-01-02T10:00:00Z', can_decide: false, fingerprint: 'abc123' }) },
    })
    atDoc('c.1')
    const agree = await screen.findByRole('button', { name: 'Agree to the contract' })
    expect(screen.getByText(/not a certified electronic signature/)).toBeInTheDocument()
    await user.click(screen.getByRole('checkbox'))
    expect(agree).toBeDisabled() // no name yet
    await user.type(screen.getByLabelText('Type your full name'), 'Meera Nair')
    await user.click(agree)
    expect(await screen.findByText(/Agreed by Meera Nair/)).toBeInTheDocument()
    expect(JSON.parse(String(calls.find((c) => c.key === 'POST /api/doc/c.1/decision')?.body))).toMatchObject({ decision: 'agreed', name: 'Meera Nair' })
  })

  it('offers no decision on an invoice and shows what is owed', async () => {
    mockFetch({ 'GET /api/doc/i.1': { body: doc({ kind: 'invoice', number: 'INV-0001', can_decide: false, status: 'part_paid', paid_minor: 2000000, balance_minor: 3000000, payment_instructions: 'UPI: rao@bank' }) } })
    atDoc('i.1')
    expect(await screen.findByText('Balance due')).toBeInTheDocument()
    expect(screen.getByText('Part paid')).toBeInTheDocument()
    expect(screen.getByText('UPI: rao@bank')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Accept|Agree/ })).toBeNull()
  })
})

describe('the public enquiry form', () => {
  const page = { studio_name: 'Rao Studio', has_logo: false, brand_color: null, notice: 'We use your details only to reply to this enquiry.', notice_version: 2, event_types: ['Wedding', 'Corporate'] }
  const at = (token: string) => renderApp(<Routes><Route path="enquire/:token" element={<EnquiryPage />} /></Routes>, `/enquire/${token}`)

  it('keeps Send off until the person has given a name, an address and agreed to the notice', async () => {
    const user = userEvent.setup()
    mockFetch({ 'GET /api/enquire/tok.1': { body: page } })
    at('tok.1')
    const send = await screen.findByRole('button', { name: 'Send enquiry' })
    expect(send).toBeDisabled()
    expect(document.head.querySelector('meta[name="robots"]')?.getAttribute('content')).toContain('noindex')
    await user.type(screen.getByLabelText('Your name'), 'Meera Nair')
    await user.type(screen.getByLabelText('E-mail'), 'meera@example.com')
    expect(send).toBeDisabled()
    await user.click(screen.getByRole('checkbox', { name: /I have read this/ }))
    expect(send).toBeEnabled()
  })

  it('sends the notice version it showed and an empty trap field, then says thank you', async () => {
    const user = userEvent.setup()
    const { calls } = mockFetch({ 'GET /api/enquire/tok.1': { body: page }, 'POST /api/enquire/tok.1': { body: { ok: true } } })
    at('tok.1')
    await user.type(await screen.findByLabelText('Your name'), 'Meera Nair')
    await user.type(screen.getByLabelText('E-mail'), 'meera@example.com')
    await user.click(screen.getByRole('checkbox', { name: /I have read this/ }))
    await user.click(screen.getByRole('button', { name: 'Send enquiry' }))
    expect(await screen.findByText('Thank you')).toBeInTheDocument()
    expect(JSON.parse(String(calls.find((c) => c.key === 'POST /api/enquire/tok.1')?.body))).toMatchObject({ name: 'Meera Nair', email: 'meera@example.com', consent: true, notice_version: 2, website: '' })
  })

  it('says a replaced or switched-off link is not working', async () => {
    mockFetch({ 'GET /api/enquire/old.1': { status: 404, body: { detail: 'Not found' } } })
    at('old.1')
    expect(await screen.findByText('This link is not working')).toBeInTheDocument()
  })
})

describe('the Studio CRM inside the app', () => {
  const caps = (extra: string[]) => ['workspace.view', 'events.create', 'storage.view', ...extra]
  const me = (capabilities: string[]) => ({
    id: 'u1',
    email: 'asha@example.com',
    display_name: 'Asha Rao',
    account_type: 'studio' as const,
    can_create_workspace: true,
    memberships: [{ org_id: 'o1', org_name: 'Rao Studio', role: 'photographer', role_label: 'Photographer', onboarding_status: 'completed', logo_url: null, capabilities }],
  })
  const shell = (m: unknown) => ({
    'GET /api/auth/me': { body: m },
    'GET /api/notifications': { body: { items: [], unread: 0 } },
    'GET /api/account/usage': { body: { total_bytes: 0, organizations: [] } },
    'GET /api/events': { body: [] },
    'GET /api/workspaces/o1': { status: 404, body: {} },
  })

  it('shows a plain refusal to a member who was not given CRM access', async () => {
    mockFetch(shell(me(caps([]))))
    renderApp(<AppRoutes />, '/app/crm')
    expect(await screen.findByText('The Studio CRM is not part of your role')).toBeInTheDocument()
  })

  it('hides the money tabs from someone who may view clients but not finance', async () => {
    mockFetch(shell(me(caps(['crm.view']))))
    renderApp(<AppRoutes />, '/app/crm')
    const tabs = await screen.findByRole('navigation', { name: 'Studio CRM' })
    expect(tabs).toHaveTextContent('Leads')
    expect(tabs).toHaveTextContent('Quotations')
    expect(tabs).not.toHaveTextContent('Invoices')
    expect(tabs).not.toHaveTextContent('Payments')
    expect(tabs).not.toHaveTextContent('Expenses')
  })

  it('shows every tab to someone with finance access', async () => {
    mockFetch(shell(me(caps(['crm.view', 'crm.manage', 'finance.view', 'finance.manage']))))
    renderApp(<AppRoutes />, '/app/crm')
    const tabs = await screen.findByRole('navigation', { name: 'Studio CRM' })
    for (const t of ['Invoices', 'Payments', 'Expenses', 'Reports', 'Settings']) expect(tabs).toHaveTextContent(t)
  })
})

describe('activity wording', () => {
  it('describes CRM actions in plain words, without any name or amount', () => {
    expect(describeActivity({ action: 'crm.doc_issue', decision: 'allow', details: { kind: 'invoice' } })).toBe('Issued an invoice')
    expect(describeActivity({ action: 'crm.payment_refund', decision: 'allow', details: {} })).toBe('Recorded a refund')
    expect(describeActivity({ action: 'crm.contact_erase', decision: 'allow', details: {} })).toContain('issued documents kept')
    expect(describeActivity({ action: 'crm.lead_stage', decision: 'allow', details: { from_stage: 'new', to_stage: 'won' } })).toContain('“won”')
  })
})
