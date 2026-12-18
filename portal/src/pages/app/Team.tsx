import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { events as eventsApi, eventTeam, workspacesApi } from '../../api/photographer'
import type { InvitationCreated, Member, PermissionGroup, Role } from '../../api/types'
import {
  Alert,
  Badge,
  Button,
  Card,
  CheckField,
  ConfirmDialog,
  Dialog,
  EmptyState,
  ErrorState,
  Icon,
  PageHeader,
  Pager,
  PermissionDenied,
  SectionHeading,
  SelectField,
  Skeleton,
  Switch,
  TextField,
  useClientPagination,
  useToast,
} from '../../components/ui'
import { initials } from '../../lib/account'
import { formatDate } from '../../lib/format'
import { PlanLimitNotice, planLimitOf } from '../../lib/plan'
import { forgetWorkspace, useActiveWorkspace } from '../../lib/workspace'

const ROLE_ORDER: Role[] = ['owner', 'admin', 'photographer', 'collaborator', 'organizer']

const PERMISSION_PRESETS: { label: string; keys: string[] }[] = [
  { label: 'View only (default)', keys: [] },
  { label: 'Upload photos only', keys: ['assets.upload'] },
  {
    label: 'Event photographer',
    keys: [
      'events.create',
      'galleries.create',
      'event.edit',
      'albums.write',
      'assets.upload',
      'assets.write',
      'assets.visibility',
      'design.manage',
      'exports',
      'ai.rescan',
    ],
  },
  {
    label: 'Sharing & QR manager',
    keys: ['links.create', 'links.qr', 'links.download_toggle', 'links.otp_toggle', 'links.replace', 'links.revoke'],
  },
]

/** The studio CRM holds clients' personal data and money: event-restricted roles can never have it, so it is not offered to them. */
const forRole = (role: string, groups: PermissionGroup[]) => (role === 'collaborator' || role === 'organizer' ? groups.filter((g) => g.id !== 'crm') : groups)

function PermissionToggleList({
  groups,
  selected,
  onChange,
  compact = false,
}: {
  groups: PermissionGroup[]
  selected: string[]
  onChange: (next: string[]) => void
  compact?: boolean
}) {
  const chosen = new Set(selected)
  const toggle = (key: string, next: boolean) => {
    const s = new Set(selected)
    if (next) s.add(key)
    else s.delete(key)
    onChange([...s])
  }
  const availableKeys = new Set(groups.flatMap((g) => g.items.map((i) => i.key)))
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-semibold uppercase tracking-wide text-muted">Presets:</span>
        {PERMISSION_PRESETS.map((p) => {
          const filtered = p.keys.filter((k) => availableKeys.has(k))
          return (
            <Button
              key={p.label}
              type="button"
              size="sm"
              variant="secondary"
              onClick={() => onChange(filtered)}
            >
              {p.label}
            </Button>
          )
        })}
      </div>
      <div className={compact ? 'max-h-72 space-y-4 overflow-y-auto pr-1' : 'max-h-[55vh] space-y-5 overflow-y-auto pr-1'}>
        {groups.map((g) => (
          <div key={g.id} className="rounded-xl border border-line bg-surface-muted/40 p-3.5">
            <h4 className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-muted">{g.label}</h4>
            <ul role="list" className="divide-y divide-line/60">
              {g.items.map((item) => {
                const checked = chosen.has(item.key)
                return (
                  <li key={item.key} className="flex items-start justify-between gap-4 py-2.5 first:pt-0 last:pb-0">
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-ink">{item.label}</p>
                      <p className="text-xs text-muted">{item.description}</p>
                    </div>
                    <Switch
                      checked={checked}
                      onChange={(next) => toggle(item.key, next)}
                      label={`${item.label} permission`}
                      statusText={checked ? 'Allowed' : 'Off'}
                    />
                  </li>
                )
              })}
            </ul>
          </div>
        ))}
      </div>
    </div>
  )
}

function MemberPermissionsDialog({
  orgId,
  member,
  groups,
  open,
  onClose,
}: {
  orgId: string
  member: Member | null
  groups: PermissionGroup[]
  open: boolean
  onClose: () => void
}) {
  const qc = useQueryClient()
  const toast = useToast()
  const [selected, setSelected] = useState<string[]>([])
  useEffect(() => {
    if (member && open) {
      setSelected(member.permissions ?? [])
    }
  }, [member, open])
  const save = useMutation({
    mutationFn: () => workspacesApi.setMemberPermissions(orgId, member!.user_id, selected),
    onSuccess: (updated) => {
      qc.invalidateQueries({ queryKey: ['team', orgId] })
      qc.invalidateQueries({ queryKey: ['me'] })
      toast.show(`Updated feature permissions for ${updated.display_name}.`, 'success')
      onClose()
    },
  })
  return (
    <Dialog
      open={open}
      onClose={() => {
        save.reset()
        onClose()
      }}
      title={member ? `Feature permissions · ${member.display_name}` : 'Feature permissions'}
      size="lg"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button onClick={() => save.mutate()} loading={save.isPending} disabled={!member}>
            Save permissions ({selected.length} enabled)
          </Button>
        </>
      }
    >
      {member && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted">
            <span>
              Role: <strong className="text-ink">{member.role_label}</strong>
              {(member.role === 'collaborator' || member.role === 'organizer') &&
                ' · Restricted to assigned events only'}
            </span>
            <Badge tone={selected.length > 0 ? 'accent' : 'neutral'}>
              {selected.length === 0 ? 'View only' : `${selected.length} feature${selected.length === 1 ? '' : 's'} enabled`}
            </Badge>
          </div>
          <PermissionToggleList groups={forRole(member.role, groups)} selected={selected} onChange={setSelected} />
          <Alert tone="neutral">
            <strong>Strictly Owner-only:</strong> Permanently purging photos, deleting archived events, and editing
            team permissions remain reserved for the Studio owner.
          </Alert>
          {save.error && <Alert>{save.error.message}</Alert>}
        </div>
      )}
    </Dialog>
  )
}

/** 22.7: give several people access to several events at once, optionally only until a date. */
export function BulkAssignDialog({ orgId, members, open, onClose }: { orgId: string; members: Member[]; open: boolean; onClose: () => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const evs = useQuery({ queryKey: ['events', 'all-for-assign', orgId], queryFn: eventsApi.list, enabled: open })
  const [people, setPeople] = useState<string[]>([])
  const [chosen, setChosen] = useState<string[]>([])
  const [until, setUntil] = useState('')
  const flip = (list: string[], set: (v: string[]) => void, id: string) => set(list.includes(id) ? list.filter((x) => x !== id) : [...list, id])
  const restricted = members.filter((m) => m.role === 'collaborator' || m.role === 'organizer')
  const go = useMutation({
    mutationFn: () => eventTeam.assignMany({ user_ids: people, event_ids: chosen, expires_at: until ? new Date(`${until}T23:59:59`).toISOString() : null }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['event-team'] })
      toast.show(r.created === 0 ? 'Everyone already had access.' : `Access given: ${r.created} new assignment${r.created === 1 ? '' : 's'}${r.already_assigned ? `, ${r.already_assigned} already existed` : ''}.`, 'success')
      close()
    },
  })
  const close = () => {
    setPeople([])
    setChosen([])
    setUntil('')
    go.reset()
    onClose()
  }
  return (
    <Dialog
      open={open}
      onClose={close}
      title="Give access to events"
      size="lg"
      footer={
        <>
          <Button variant="secondary" onClick={close}>
            Cancel
          </Button>
          <Button loading={go.isPending} disabled={people.length === 0 || chosen.length === 0} onClick={() => go.mutate()}>
            Give access
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold">People</legend>
          {restricted.length === 0 && <p className="text-sm text-muted">Nobody here needs to be assigned: owners and admins already see every event.</p>}
          {restricted.map((m) => (
            <CheckField key={m.user_id} label={`${m.display_name} (${m.role_label})`} checked={people.includes(m.user_id)} onChange={() => flip(people, setPeople, m.user_id)} />
          ))}
        </fieldset>
        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold">Events</legend>
          {evs.isPending && <Skeleton lines={2} />}
          {evs.error && <Alert>{evs.error.message}</Alert>}
          {evs.data?.map((e) => (
            <CheckField key={e.id} label={e.name} checked={chosen.includes(e.id)} onChange={() => flip(chosen, setChosen, e.id)} />
          ))}
        </fieldset>
        <TextField label="Only until (optional)" type="date" value={until} min={new Date(Date.now() + 86_400_000).toISOString().slice(0, 10)} onChange={(e) => setUntil(e.target.value)} hint="Access ends by itself at the end of that day." />
        {go.error && <Alert>{go.error.message}</Alert>}
      </div>
    </Dialog>
  )
}

function InviteDialog({
  orgId,
  roles,
  groups,
  canEditPermissions,
  open,
  onClose,
}: {
  orgId: string
  roles: Role[]
  groups: PermissionGroup[]
  canEditPermissions: boolean
  open: boolean
  onClose: () => void
}) {
  const qc = useQueryClient()
  const toast = useToast()
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<Role>(roles.includes('photographer') ? 'photographer' : roles[0])
  const [selectedPerms, setSelectedPerms] = useState<string[]>([])
  const [showPerms, setShowPerms] = useState(false)
  const [created, setCreated] = useState<InvitationCreated | null>(null)
  const invite = useMutation({
    mutationFn: () =>
      workspacesApi.invite(orgId, {
        email: email.trim(),
        role,
        ...(canEditPermissions && role !== 'owner' && selectedPerms.length > 0
          ? { permissions: selectedPerms }
          : {}),
      }),
    onSuccess: (inv) => {
      setCreated(inv)
      qc.invalidateQueries({ queryKey: ['team', orgId] })
    },
  })
  const link = created ? `${window.location.origin}${created.accept_path}` : ''
  const close = () => {
    setCreated(null)
    setEmail('')
    setSelectedPerms([])
    setShowPerms(false)
    invite.reset()
    onClose()
  }
  return (
    <Dialog
      open={open}
      onClose={close}
      title={created ? 'Invitation ready' : 'Invite a team member'}
      size="md"
      footer={
        created ? (
          <Button onClick={close}>Done</Button>
        ) : (
          <>
            <Button variant="secondary" onClick={close}>
              Cancel
            </Button>
            <Button type="submit" form="invite-form" loading={invite.isPending} disabled={!email.trim()}>
              Create invitation
            </Button>
          </>
        )
      }
    >
      {created ? (
        <div className="space-y-4">
          {created.email_delivery === 'queued' ? (
            <Alert tone="good">
              An e-mail with this invitation is on its way to <strong>{created.email}</strong>. You can also copy the link below
              and send it yourself. It works once, only for that e-mail address, and expires on {formatDate(created.expires_at)}.
              It is shown only now.
            </Alert>
          ) : (
            <Alert tone="warn">
              {created.email_delivery === 'not_configured' && 'No e-mail was sent: this installation has no mail server set up yet. '}
              {created.email_delivery === 'limit_reached' && 'No e-mail was sent: this workspace reached its daily limit of invitation e-mails. '}
              {created.email_delivery !== 'not_configured' && created.email_delivery !== 'limit_reached' && 'No e-mail was sent. '}
              Copy this link and send it to <strong>{created.email}</strong> yourself. It works once, only for that e-mail
              address, and expires on {formatDate(created.expires_at)}. It is shown only now.
            </Alert>
          )}
          <div className="copy-box">
            <input readOnly aria-label="Invitation link" value={link} onFocus={(e) => e.currentTarget.select()} />
            <Button
              variant="secondary"
              icon={<Icon name="copy" />}
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(link)
                  toast.show('Link copied.', 'success')
                } catch {
                  toast.show('Copy failed. Select the link and copy it by hand.', 'error')
                }
              }}
            >
              Copy
            </Button>
          </div>
          <p className="text-sm text-muted">
            They will join as <strong>{created.role_label}</strong>. If you create another invitation for the same
            address, this one stops working.
          </p>
        </div>
      ) : (
        <form
          id="invite-form"
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            invite.mutate()
          }}
        >
          <TextField
            label="E-mail address"
            type="email"
            autoComplete="off"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            autoFocus
            hint="They must sign in or register with this exact address to accept."
          />
          <SelectField label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {roles.map((r) => (
              <option key={r} value={r}>
                {r.charAt(0).toUpperCase() + r.slice(1)}
              </option>
            ))}
          </SelectField>
          {canEditPermissions && role !== 'owner' && groups.length > 0 && (
            <div className="space-y-2 rounded-xl border border-line p-3">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <p className="text-sm font-medium">Initial feature permissions</p>
                  <p className="text-xs text-muted">
                    By default, new members start view-only ({selectedPerms.length} enabled).
                  </p>
                </div>
                <Button type="button" variant="secondary" size="sm" onClick={() => setShowPerms((s) => !s)}>
                  {showPerms ? 'Hide options' : 'Choose permissions'}
                </Button>
              </div>
              {showPerms && (
                <PermissionToggleList groups={forRole(role, groups)} selected={selectedPerms} onChange={setSelectedPerms} compact />
              )}
            </div>
          )}
          {invite.error && (planLimitOf(invite.error) ? <PlanLimitNotice error={invite.error} /> : <Alert>{invite.error.message}</Alert>)}
        </form>
      )}
    </Dialog>
  )
}

export default function Team() {
  const { active, can } = useActiveWorkspace()
  const orgId = active?.org_id ?? ''
  const qc = useQueryClient()
  const toast = useToast()
  const navigate = useNavigate()
  const [inviting, setInviting] = useState(false)
  const [bulk, setBulk] = useState(false)
  const [removing, setRemoving] = useState<Member | null>(null)
  const [editingPerms, setEditingPerms] = useState<Member | null>(null)
  const canView = can('team.view')
  const canManage = can('team.manage')
  const canEditPermissions = can('team.permissions') || active?.role === 'owner'
  const members = useQuery({ queryKey: ['team', orgId, 'members'], queryFn: () => workspacesApi.members(orgId), enabled: canView && !!orgId })
  const invitations = useQuery({
    queryKey: ['team', orgId, 'invitations'],
    queryFn: () => workspacesApi.invitations(orgId),
    enabled: canManage && !!orgId,
  })
  const matrix = useQuery({ queryKey: ['team', orgId, 'matrix'], queryFn: () => workspacesApi.permissions(orgId), enabled: !!orgId })
  const membersPage = useClientPagination(members.data ?? [], 20)
  const invitesPage = useClientPagination(invitations.data ?? [], 15)
  const refresh = () => qc.invalidateQueries({ queryKey: ['team', orgId] })
  const setRole = useMutation({
    mutationFn: ({ m, role }: { m: Member; role: Role }) => workspacesApi.setRole(orgId, m.user_id, role),
    onSuccess: (_d, v) => {
      refresh()
      toast.show(`${v.m.display_name} is now ${v.role}.`, 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const remove = useMutation({
    mutationFn: (m: Member) => workspacesApi.removeMember(orgId, m.user_id),
    onSuccess: async (_d, m) => {
      setRemoving(null)
      if (m.is_you) {
        forgetWorkspace()
        await qc.invalidateQueries({ queryKey: ['me'] })
        navigate('/app')
      } else {
        refresh()
        toast.show(`${m.display_name} was removed from the workspace.`, 'success')
      }
    },
  })
  const revoke = useMutation({
    mutationFn: (id: string) => workspacesApi.revokeInvitation(orgId, id),
    onSuccess: () => {
      refresh()
      toast.show('Invitation cancelled.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })

  if (!active) return null
  if (!canView) {
    return (
      <>
        <PageHeader title="Team" />
        <PermissionDenied title="Team management is not part of your role">
          Only owners and admins can see and manage the team of {active.org_name}.
        </PermissionDenied>
      </>
    )
  }
  const assignable = matrix.data?.assignable_by_you ?? []
  const permissionGroups = matrix.data?.groups ?? []
  const ownerCanEditPerms = matrix.data?.can_edit_permissions ?? canEditPermissions
  return (
    <>
      <PageHeader
        title="Team"
        subtitle={`People who work in ${active.org_name}, and what each role may do.`}
        actions={
          canManage && (
            <span className="flex flex-wrap gap-2">
              {members.data && (
                <Button variant="secondary" onClick={() => setBulk(true)}>
                  Give access to events
                </Button>
              )}
              {assignable.length > 0 && (
                <Button icon={<Icon name="plus" />} onClick={() => setInviting(true)}>
                  Invite member
                </Button>
              )}
            </span>
          )
        }
      />
      <div className="page-grid">
        <div className="space-y-6">
          <Card>
            <SectionHeading icon="users" title="Members">
              {members.data ? `${members.data.length} in this workspace.` : 'Loading the team…'}
            </SectionHeading>
            {members.isPending && <Skeleton lines={3} />}
            {members.error && <ErrorState message={members.error.message} onRetry={() => members.refetch()} />}
            {members.data && (
              <div className="table-wrap">
                <table className="data-table">
                  <caption className="sr-only">Workspace members</caption>
                  <thead>
                    <tr>
                      <th scope="col">Person</th>
                      <th scope="col">Role</th>
                      <th scope="col">Access</th>
                      <th scope="col">Joined</th>
                      <th scope="col">
                        <span className="sr-only">Actions</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {membersPage.items.map((m) => {
                      const options = ROLE_ORDER.filter((r) => r === m.role || assignable.includes(r))
                      const grantedCount = m.permissions?.length ?? 0
                      return (
                        <tr key={m.user_id}>
                          <td>
                            <div className="person-cell">
                              <span className="profile-avatar">{initials(m.display_name)}</span>
                              <div>
                                <strong>
                                  {m.display_name} {m.is_you && <Badge tone="accent">You</Badge>}
                                </strong>
                                <span>{m.email}</span>
                              </div>
                            </div>
                          </td>
                          <td>
                            {m.you_can_manage && options.length > 1 ? (
                              <SelectField
                                label={`Role of ${m.display_name}`}
                                hideLabel
                                className="min-w-40"
                                value={m.role}
                                onChange={(e) => {
                                  const role = e.target.value as Role
                                  if (role !== m.role) setRole.mutate({ m, role })
                                }}
                              >
                                {options.map((r) => (
                                  <option key={r} value={r}>
                                    {r.charAt(0).toUpperCase() + r.slice(1)}
                                  </option>
                                ))}
                              </SelectField>
                            ) : (
                              <Badge tone={m.role === 'owner' ? 'accent' : 'neutral'}>{m.role_label}</Badge>
                            )}
                          </td>
                          <td className="text-sm">
                            {m.role === 'owner' ? (
                              <Badge tone="accent">Full owner access</Badge>
                            ) : (
                              <div className="space-y-0.5">
                                <Badge tone={grantedCount > 0 ? 'good' : 'neutral'}>
                                  {grantedCount === 0
                                    ? 'View only'
                                    : `${grantedCount} feature${grantedCount === 1 ? '' : 's'} enabled`}
                                </Badge>
                                {(m.role === 'collaborator' || m.role === 'organizer') && (
                                  <span className="block text-xs text-muted">Assigned events only</span>
                                )}
                              </div>
                            )}
                          </td>
                          <td className="text-sm text-muted">{formatDate(m.joined_at)}</td>
                          <td className="text-right">
                            <div className="inline-flex items-center justify-end gap-1">
                              {ownerCanEditPerms && m.role !== 'owner' && permissionGroups.length > 0 && (
                                <Button variant="secondary" size="sm" onClick={() => setEditingPerms(m)}>
                                  Permissions
                                </Button>
                              )}
                              {(m.you_can_manage || m.is_you) && (
                                <Button variant="ghost" size="sm" onClick={() => setRemoving(m)}>
                                  {m.is_you ? 'Leave' : 'Remove'}
                                  <span className="sr-only"> {m.display_name}</span>
                                </Button>
                              )}
                            </div>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
                <Pager
                  className="mt-2 border-t border-line pt-2 px-0"
                  offset={membersPage.offset}
                  limit={membersPage.limit}
                  total={membersPage.total}
                  onPage={membersPage.setOffset}
                />
              </div>
            )}
          </Card>

          {canManage && (
            <Card>
              <SectionHeading icon="mail" title="Pending invitations">
                Invitations are links you send yourself. Each works once and expires after seven days.
              </SectionHeading>
              {invitations.isPending && <Skeleton lines={2} />}
              {invitations.data?.length === 0 && (
                <EmptyState title="No pending invitations">Invite someone and their link will be listed here until it is used.</EmptyState>
              )}
              {invitations.data && invitations.data.length > 0 && (
                <div className="table-wrap">
                  <table className="data-table">
                    <caption className="sr-only">Pending invitations</caption>
                    <thead>
                      <tr>
                        <th scope="col">E-mail</th>
                        <th scope="col">Role</th>
                        <th scope="col">Expires</th>
                        <th scope="col">
                          <span className="sr-only">Actions</span>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {invitesPage.items.map((inv) => (
                        <tr key={inv.id}>
                          <td>
                            {inv.email}
                            {inv.invited_by && <span className="block text-sm text-muted">Invited by {inv.invited_by}</span>}
                          </td>
                          <td>
                            {inv.role_label}
                            {(inv.permissions?.length ?? 0) > 0 && (
                              <span className="block text-xs text-muted">
                                {inv.permissions!.length} feature{inv.permissions!.length === 1 ? '' : 's'} pre-enabled
                              </span>
                            )}
                          </td>
                          <td>{inv.expired ? <Badge tone="warn">Expired</Badge> : formatDate(inv.expires_at)}</td>
                          <td className="text-right">
                            <Button variant="ghost" size="sm" onClick={() => revoke.mutate(inv.id)} disabled={revoke.isPending}>
                              Cancel<span className="sr-only"> invitation for {inv.email}</span>
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <Pager
                    className="mt-2 border-t border-line pt-2 px-0"
                    offset={invitesPage.offset}
                    limit={invitesPage.limit}
                    total={invitesPage.total}
                    onPage={invitesPage.setOffset}
                  />
                </div>
              )}
            </Card>
          )}
        </div>

        <Card>
          <SectionHeading icon="lock" title="What each role can do" />
          {matrix.isPending && <Skeleton lines={4} />}
          <dl className="space-y-3 text-sm">
            {matrix.data?.roles.map((r) => (
              <div key={r.role}>
                <dt className="font-semibold">
                  {r.label} {r.role === matrix.data.you && <Badge tone="accent">Your role</Badge>}
                </dt>
                <dd className="text-muted">{r.summary}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-4 text-sm text-muted">
            <strong>Owner-first security:</strong> Major features start off for non-owner roles. Only the{' '}
            <strong>Studio owner</strong> can unlock specific capabilities (uploading photos, creating events, managing QR
            links, downloads, e-mail codes, AI rescan, etc.) per member via <strong>Permissions</strong>. Permanent data purge
            and permission management always stay owner-only.
          </p>
          <p className="mt-2 text-sm text-muted">
            Collaborators and event organisers open only the events assigned to them on each event’s “Team & Clients”
            page.
          </p>
        </Card>
      </div>

      {canManage && members.data && <BulkAssignDialog orgId={orgId} members={members.data} open={bulk} onClose={() => setBulk(false)} />}
      {canManage && assignable.length > 0 && (
        <InviteDialog
          orgId={orgId}
          roles={assignable}
          groups={permissionGroups}
          canEditPermissions={ownerCanEditPerms}
          open={inviting}
          onClose={() => setInviting(false)}
        />
      )}
      <MemberPermissionsDialog
        orgId={orgId}
        member={editingPerms}
        groups={permissionGroups}
        open={!!editingPerms}
        onClose={() => setEditingPerms(null)}
      />
      <ConfirmDialog
        open={!!removing}
        onClose={() => {
          setRemoving(null)
          remove.reset()
        }}
        title={removing?.is_you ? `Leave ${active.org_name}?` : `Remove ${removing?.display_name}?`}
        confirmLabel={removing?.is_you ? 'Leave workspace' : 'Remove from workspace'}
        danger
        busy={remove.isPending}
        error={remove.error?.message}
        onConfirm={() => removing && remove.mutate(removing)}
      >
        {removing?.is_you ? (
          <p>You will lose access to this workspace. The last owner cannot leave.</p>
        ) : (
          <p>
            {removing?.display_name} will lose access to this workspace straight away. Their account and any other
            workspaces they belong to are not affected.
          </p>
        )}
      </ConfirmDialog>
    </>
  )
}
