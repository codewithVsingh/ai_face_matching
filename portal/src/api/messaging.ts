/** 22.3: a person's own number and browsers, what a workspace sent, and sending clients their links. */
import { api } from './http'

export type ChannelState = { available: boolean; problem: string | null }
export type MessagingSettings = {
  sms: ChannelState
  whatsapp: ChannelState
  push_key: string | null
  browsers: number
  phone: string | null
  phone_verified: boolean
  channels: { sms: boolean; whatsapp: boolean }
}
export type BrowserRow = { id: string; label: string | null; added: string }
export type BrowserKeys = { endpoint: string; p256dh: string; auth: string }
export type SendChannel = 'email' | 'sms' | 'whatsapp'
export type SendResult = { result: string; message: string }
export type MessageRow = {
  id: string
  channel: SendChannel
  kind: string
  to: string
  state: string
  delivery: string | null
  failure_code: string | null
  created_at: string
}
export type MessagesPage = {
  total: number
  items: MessageRow[]
  used: { sms: number; whatsapp: number }
  allowance: number | null
  channels: Record<SendChannel, ChannelState>
}

export const messagingApi = {
  browsers: () => api<BrowserRow[]>('/api/account/push/browsers'),
  forgetBrowser: (id: string) => api(`/api/account/push/browsers/${id}`, { method: 'DELETE' }),
  mine: () => api<MessagingSettings>('/api/account/messaging'),
  sendPhoneCode: (phone: string) =>
    api<{ phone: string; challenge_token: string; channel: string; test_code: string | null }>('/api/account/phone', { method: 'POST', json: { phone } }),
  confirmPhone: (phone: string, code: string, challenge_token: string) =>
    api<MessagingSettings>('/api/account/phone/confirm', { method: 'POST', json: { phone, code, challenge_token } }),
  removePhone: () => api<MessagingSettings>('/api/account/phone', { method: 'DELETE' }),
  setChannels: (body: { sms?: boolean; whatsapp?: boolean }) => api<MessagingSettings>('/api/account/channels', { method: 'PATCH', json: body }),
  addBrowser: (keys: BrowserKeys) => api<MessagingSettings>('/api/account/push', { method: 'POST', json: keys }),
  removeBrowser: (endpoint: string) => api<MessagingSettings>('/api/account/push/stop', { method: 'POST', json: { endpoint } }),
  workspace: (orgId: string, problems: boolean) => api<MessagesPage>(`/api/workspaces/${orgId}/messages?problems=${problems}`),
  stop: (token: string) => api('/api/messaging/stop', { method: 'POST', json: { token } }),
  sendProofing: (proofingId: string, clientId: string, channel: SendChannel, kind: 'invite' | 'reminder') =>
    api<SendResult>(`/api/proofings/${proofingId}/clients/${clientId}/send`, { method: 'POST', json: { channel, kind } }),
  sendDoc: (orgId: string, docId: string, channel: SendChannel) =>
    api<SendResult>(`/api/workspaces/${orgId}/crm/docs/${docId}/send`, { method: 'POST', json: { channel } }),
  guestPush: (keys: BrowserKeys) => api('/api/guest/alerts/push', { method: 'POST', json: keys }),
  guestPushStop: (endpoint: string) => api('/api/guest/alerts/push/stop', { method: 'POST', json: { endpoint } }),
}
