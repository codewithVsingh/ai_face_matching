/** 22.3: mobile number and channel settings, the workspace's sent messages, sending a client their link. */
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MessagingCard, WorkspaceMessages } from '../features/account/MessagingCards'
import { StopMessages } from '../pages/AccountLinks'
import { queryClient } from '../lib/session'
import { mockFetch, renderApp } from './utils'

afterEach(() => {
  vi.unstubAllGlobals()
  window.location.hash = ''
  queryClient.clear()
})

const settings = (over: object = {}) => ({
  sms: { available: true, problem: null },
  whatsapp: { available: false, problem: 'WhatsApp is not set up.' },
  push_key: null,
  browsers: 0,
  phone: null,
  phone_verified: false,
  channels: { sms: false, whatsapp: false },
  ...over,
})

describe('mobile number and reminders', () => {
  it('confirms a number with the code and only then offers the channels', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    mockFetch({
      'GET /api/account/messaging': { body: settings() },
      'POST /api/account/phone': { body: { phone: '+919876543210', challenge_token: 'chal', channel: 'screen', test_code: '123456' } },
      'POST /api/account/phone/confirm': ({ body }: { body: unknown }) => (sent.push(JSON.parse(String(body))), { body: settings({ phone: '+919876543210', phone_verified: true }) }),
    } as never)
    renderApp(<MessagingCard />)
    expect(await screen.findByText('Not set up on this server.')).toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: /by SMS/ })).not.toBeInTheDocument()
    await user.type(screen.getByRole('textbox', { name: 'Mobile number' }), '98765 43210')
    await user.click(screen.getByRole('button', { name: 'Send me a code' }))
    expect(await screen.findByText(/your code is 123456/)).toBeInTheDocument()
    await user.type(screen.getByRole('textbox', { name: 'Code from the message' }), '123456')
    await user.click(screen.getByRole('button', { name: 'Confirm number' }))
    expect(await screen.findByRole('checkbox', { name: 'Plan and payment reminders by SMS' })).not.toBeChecked()
    expect(screen.getByRole('checkbox', { name: /by WhatsApp \(not set up\)/ })).toBeDisabled()
    expect(sent).toEqual([{ phone: '+919876543210', code: '123456', challenge_token: 'chal' }])
  })

  it('says so when neither text nor WhatsApp is set up', async () => {
    mockFetch({ 'GET /api/account/messaging': { body: settings({ sms: { available: false, problem: 'x' } }) } } as never)
    renderApp(<MessagingCard />)
    expect(await screen.findByText(/Text and WhatsApp messages are not set up/)).toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Mobile number' })).not.toBeInTheDocument()
  })
})

describe('what a workspace sent', () => {
  it('lists failures with a shortened address and the month’s count', async () => {
    mockFetch({
      'GET /api/workspaces/o1/messages': {
        body: {
          total: 1,
          items: [{ id: 'm1', channel: 'sms', kind: 'proofing_invite', to: '+91••••3210', state: 'failed', delivery: null, failure_code: 'invalid_number', created_at: '2026-12-18T10:00:00Z' }],
          used: { sms: 3, whatsapp: 1 },
          allowance: 100,
          channels: { email: { available: true, problem: null }, sms: { available: true, problem: null }, whatsapp: { available: false, problem: 'WhatsApp is not set up.' } },
        },
      },
    } as never)
    renderApp(<WorkspaceMessages orgId="o1" />)
    expect(await screen.findByText(/SMS to \+91••••3210/)).toBeInTheDocument()
    expect(screen.getByText('failed (invalid number)')).toBeInTheDocument()
    expect(screen.getByText(/of 100/)).toBeInTheDocument()
    expect(screen.getByText('WhatsApp: WhatsApp is not set up.')).toBeInTheDocument()
  })
})

describe('the stop link in a message', () => {
  it('does nothing until the button is pressed', async () => {
    const user = userEvent.setup()
    window.location.hash = '#token=abc'
    const net = mockFetch({ 'POST /api/messaging/stop': { status: 204 } } as never)
    renderApp(<StopMessages />)
    expect(net.calls).toHaveLength(0)
    await user.click(screen.getByRole('button', { name: 'Stop the messages' }))
    expect(await screen.findByText(/You will not get messages like this again/)).toBeInTheDocument()
    await waitFor(() => expect(JSON.parse(String(net.calls[0].body))).toEqual({ token: 'abc' }))
  })
})
