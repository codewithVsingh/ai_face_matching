import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { workspacesApi } from '../../api/photographer'
import type { Membership } from '../../api/types'
import { initials } from '../../lib/account'
import { cn } from '../../lib/format'
import { switchWorkspace, useActiveWorkspace } from '../../lib/workspace'
import { Alert, Badge, Button, Dialog, Icon, Menu, SelectField, TextField } from '../ui'

export function WorkspaceMark({ m, className, art }: { m: Pick<Membership, 'org_name' | 'logo_url'>; className?: string; art?: boolean }) {
  // `art`: the initials are drawn by CSS, so they are not part of the visible text of the button around them
  if (art && !m.logo_url) return <span className={cn('workspace-avatar initials-art', className)} aria-hidden="true" data-initials={initials(m.org_name)} />
  return m.logo_url ? (
    <img src={m.logo_url} alt="" className={cn('workspace-avatar is-logo', className)} />
  ) : (
    <span className={cn('workspace-avatar', className)}>{initials(m.org_name)}</span>
  )
}

const TYPES = [
  { value: 'individual', label: 'Individual photographer' },
  { value: 'studio', label: 'Photography studio' },
  { value: 'event_organizer', label: 'Event organiser' },
  { value: 'agency', label: 'Agency' },
  { value: 'other', label: 'Other' },
]

export function CreateWorkspaceDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [type, setType] = useState('studio')
  const create = useMutation({
    mutationFn: () => workspacesApi.create({ name: name.trim(), business_type: type }),
    onSuccess: async (ws) => {
      await qc.invalidateQueries({ queryKey: ['me'] })
      setName('')
      onClose()
      switchWorkspace(ws.id)
      navigate('/welcome')
    },
  })
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Create a workspace"
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form="create-workspace-form" loading={create.isPending} disabled={!name.trim()}>
            Create workspace
          </Button>
        </>
      }
    >
      <form
        id="create-workspace-form"
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (name.trim()) create.mutate()
        }}
      >
        <p className="text-sm text-muted">
          A workspace has its own events, team, storage and brand. You will be its owner and can switch between
          workspaces at any time.
        </p>
        <TextField label="Workspace name" value={name} onChange={(e) => setName(e.target.value)} maxLength={100} required />
        <SelectField label="Type" value={type} onChange={(e) => setType(e.target.value)}>
          {TYPES.map((t) => (
            <option key={t.value} value={t.value}>
              {t.label}
            </option>
          ))}
        </SelectField>
        {create.error && <Alert>{create.error.message}</Alert>}
      </form>
    </Dialog>
  )
}

export function WorkspaceUpgradeDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const navigate = useNavigate()
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Additional workspaces require an upgrade"
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Close
          </Button>
          <Button
            onClick={() => {
              onClose()
              navigate('/app/subscription')
            }}
          >
            View subscription
          </Button>
        </>
      }
    >
      <div className="space-y-3 text-sm text-muted">
        <p>
          Creating additional workspaces is only enabled for <strong>Photography studio</strong> and{' '}
          <strong>Event organiser</strong> accounts.
        </p>
        <p>
          To manage multiple studios or clients under separate workspaces, upgrade your subscription or contact your
          workspace administrator.
        </p>
      </div>
    </Dialog>
  )
}

export function WorkspaceSwitcher({ memberships, active, collapsed }: { memberships: Membership[]; active?: Membership; collapsed: boolean }) {
  const navigate = useNavigate()
  const { canCreateWorkspace } = useActiveWorkspace()
  const [creating, setCreating] = useState(false)
  const [upgradePrompt, setUpgradePrompt] = useState(false)
  if (!active) return null
  return (
    <>
      <Menu
        label={`Workspace: ${active.org_name} ${active.role_label ?? 'Workspace'}. Switch workspace`}
        className="workspace-switcher"
        triggerClassName="workspace-switcher-trigger"
        panelClassName="workspace-switcher-panel"
        trigger={
          <>
            <WorkspaceMark m={active} art />
            {!collapsed && (
              <span className="workspace-switcher-text">
                <strong>{active.org_name}</strong>{' '}
                <small>{active.role_label ?? 'Workspace'}</small>
              </span>
            )}
            {!collapsed && <Icon name="chevron" />}
          </>
        }
      >
        {({ close }) => (
          <>
            <p className="menu-caption">Your workspaces</p>
            <ul role="list" className="menu-list">
              {memberships.map((m) => (
                <li key={m.org_id}>
                  <button
                    type="button"
                    className="menu-item"
                    aria-current={m.org_id === active.org_id ? 'true' : undefined}
                    onClick={() => {
                      close()
                      if (m.org_id !== active.org_id) {
                        switchWorkspace(m.org_id)
                        navigate('/app')
                      }
                    }}
                  >
                    <WorkspaceMark m={m} />
                    <span className="menu-item-text">
                      <strong>{m.org_name}</strong>
                      <small>{m.role_label ?? m.role}</small>
                    </span>
                    {m.org_id === active.org_id && <Icon name="check" />}
                  </button>
                </li>
              ))}
            </ul>
            {canCreateWorkspace ? (
              <button
                type="button"
                className="menu-item menu-item-action"
                onClick={() => {
                  close()
                  setCreating(true)
                }}
              >
                <Icon name="plus" />
                Create workspace
              </button>
            ) : (
              <button
                type="button"
                className="menu-item menu-item-action is-locked"
                aria-disabled="true"
                title="Upgrade subscription or contact admin to create additional workspaces"
                onClick={() => {
                  close()
                  setUpgradePrompt(true)
                }}
              >
                <Icon name="lock" />
                <span className="menu-item-text">
                  <strong>Create workspace</strong>
                  <small>Upgrade plan or contact admin</small>
                </span>
                <Badge tone="neutral">Locked</Badge>
              </button>
            )}
          </>
        )}
      </Menu>
      <CreateWorkspaceDialog open={creating} onClose={() => setCreating(false)} />
      <WorkspaceUpgradeDialog open={upgradePrompt} onClose={() => setUpgradePrompt(false)} />
    </>
  )
}
