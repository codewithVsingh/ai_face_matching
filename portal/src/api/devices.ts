import { api } from './http'

/** Linked desktop computers (Phase 20). The pairing code is shown once and is never stored by the portal. */
export type Pairing = { code: string; expires_at: string }
export type LinkedComputer = {
  id: string
  label: string
  owner_name: string
  mine: boolean
  client_version: string | null
  created_at: string
  last_seen_at: string | null
  expires_at: string
  revoked_at: string | null
}

export const devicesApi = {
  list: (org: string) => api<LinkedComputer[]>(`/api/workspaces/${org}/devices`),
  pair: (org: string) => api<Pairing>(`/api/workspaces/${org}/devices/pairings`, { method: 'POST' }),
  revoke: (org: string, id: string) => api(`/api/workspaces/${org}/devices/${id}`, { method: 'DELETE' }),
}
