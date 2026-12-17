import { useQuery } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'
import { workspacesApi } from '../api/photographer'
import { setActiveWorkspaceId } from '../api/http'
import type { Membership, Me } from '../api/types'
import { queryClient, useMe } from './session'

/**
 * The workspace the portal is showing. The choice is remembered per browser and user, checked against the
 * memberships the server reports (a stale or foreign id falls back to the first workspace), and sent with
 * every request as X-Workspace-Id so the server scopes lists to it.
 */
const KEY = 'afm.workspace'
const listeners = new Set<() => void>()
let chosen: string | null = null
try {
  chosen = localStorage.getItem(KEY)
} catch {
  chosen = null
}

function subscribe(cb: () => void) {
  listeners.add(cb)
  return () => listeners.delete(cb)
}

export function resolveWorkspace(me: Me | null | undefined, id: string | null = chosen): Membership | undefined {
  if (!me) return undefined
  return me.memberships.find((m) => m.org_id === id) ?? me.memberships[0]
}

/** Switch workspace: new header first, then drop everything cached for the previous one. */
export function switchWorkspace(id: string) {
  chosen = id
  setActiveWorkspaceId(id)
  try {
    localStorage.setItem(KEY, id)
  } catch {
    /* private mode: the choice just lasts for this tab */
  }
  void queryClient.resetQueries({ predicate: (q) => q.queryKey[0] !== 'me' && q.queryKey[0] !== 'guest' })
  listeners.forEach((l) => l())
}

export function forgetWorkspace() {
  chosen = null
  setActiveWorkspaceId(null)
  try {
    localStorage.removeItem(KEY)
  } catch {
    /* ignore */
  }
  listeners.forEach((l) => l())
}

const FALLBACK: Record<string, string[]> = {
  owner: [
    'workspace.view',
    'workspace.manage',
    'team.view',
    'team.manage',
    'team.permissions',
    'activity.view',
    'events.write',
    'events.create',
    'galleries.create',
    'events.team',
    'storage.view',
    'workspace.delete_data',
    'event.delete',
    'crm.view',
    'crm.manage',
    'finance.view',
    'finance.manage',
    'portfolio.manage',
    'billing.view',
    'billing.manage',
  ],
  admin: ['workspace.view', 'storage.view'],
  photographer: ['workspace.view', 'storage.view'],
  collaborator: ['workspace.view'],
  organizer: ['workspace.view'],
}

export function can(m: Membership | undefined, capability: string): boolean {
  if (!m) return false
  return (m.capabilities ?? FALLBACK[m.role] ?? []).includes(capability)
}

export function useActiveWorkspace() {
  const me = useMe()
  const id = useSyncExternalStore(subscribe, () => chosen)
  const active = resolveWorkspace(me.data, id)
  // set during render so that the queries of children rendered in the same pass already carry the header
  setActiveWorkspaceId(active?.org_id ?? null)
  const canCreateWorkspace =
    me.data?.can_create_workspace ?? (me.data?.account_type === 'studio' || me.data?.account_type === 'organizer')
  return {
    me: me.data ?? null,
    memberships: me.data?.memberships ?? [],
    active,
    canCreateWorkspace,
    can: (capability: string) => can(active, capability),
    switchTo: switchWorkspace,
  }
}

/** Full profile of the active workspace (completeness, contact details, brand ...). */
export function useWorkspaceProfile() {
  const { active } = useActiveWorkspace()
  return useQuery({
    queryKey: ['workspace', active?.org_id],
    queryFn: () => workspacesApi.get(active!.org_id),
    enabled: !!active,
  })
}
