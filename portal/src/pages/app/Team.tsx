import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { workspacesApi } from '../../api/photographer'
import type { InvitationCreated, Member, Role } from '../../api/types'
import {
  Alert,
  Badge,
  Button,
  Card,
  ConfirmDialog,
  Dialog,
  EmptyState,
  ErrorState,
  Icon,
  PageHeader,
  PermissionDenied,
  SectionHeading,
  SelectField,
  Skeleton,
  TextField,
  useToast,
} from '../../components/ui'
import { initials } from '../../lib/account'
import { formatDate } from '../../lib/format'
import { forgetWorkspace, useActiveWorkspace } from '../../lib/workspace'

const ROLE_ORDER: Role[] = ['owner', 'admin', 'photographer', 'collaborator', 'organizer']

function InviteDialog({ orgId, roles, open, onClose }: { orgId: string; roles: Role[]; open: boolean; onClose: () => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<Role>(roles.includes('photographer') ? 'photographer' : roles[0])
  const [created, setCreated] = useState<InvitationCreated | null>(null)
  const invite = useMutation({
    mutationFn: () => workspacesApi.invite(orgId, { email: email.trim(), role }),
    onSuccess: (inv) => {
      setCreated(inv)
      qc.invalidateQueries({ queryKey: ['team', orgId] })
    },
  })
  const link = created ? `${window.location.origin}${created.accept_path}` : ''
  const close = () => {
    setCreated(null)
    setEmail('')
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
          {invite.error && <Alert>{invite.error.message}</Alert>}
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
  const [removing, setRemoving] = useState<Member | null>(null)
  const canView = can('team.view')
  const canManage = can('team.manage')
  const members = useQuery({ queryKey: ['team', orgId, 'members'], queryFn: () => workspacesApi.members(orgId), enabled: canView && !!orgId })
  const invitations = useQuery({
    queryKey: ['team', orgId, 'invitations'],
    queryFn: () => workspacesApi.invitations(orgId),
    enabled: canManage && !!orgId,
  })
  const matrix = useQuery({ queryKey: ['team', orgId, 'matrix'], queryFn: () => workspacesApi.permissions(orgId), enabled: !!orgId })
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
  return (
    <>
      <PageHeader
        title="Team"
        subtitle={`People who work in ${active.org_name}, and what each role may do.`}
        actions={
          canManage && assignable.length > 0 && (
            <Button icon={<Icon name="plus" />} onClick={() => setInviting(true)}>
              Invite member
            </Button>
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
                      <th scope="col">Joined</th>
                      <th scope="col">
                        <span className="sr-only">Actions</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {members.data.map((m) => {
                      const options = ROLE_ORDER.filter((r) => r === m.role || assignable.includes(r))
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
                          <td className="text-sm text-muted">{formatDate(m.joined_at)}</td>
                          <td className="text-right">
                            {(m.you_can_manage || m.is_you) && (
                              <Button variant="ghost" size="sm" onClick={() => setRemoving(m)}>
                                {m.is_you ? 'Leave' : 'Remove'}
                                <span className="sr-only"> {m.display_name}</span>
                              </Button>
                            )}
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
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
                      {invitations.data.map((inv) => (
                        <tr key={inv.id}>
                          <td>
                            {inv.email}
                            {inv.invited_by && <span className="block text-sm text-muted">Invited by {inv.invited_by}</span>}
                          </td>
                          <td>{inv.role_label}</td>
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
            Collaborators and event organisers open only the events an owner or admin assigns to them (on the event’s
            “Team & Clients” page). Removing the assignment ends their access immediately.
          </p>
        </Card>
      </div>

      {canManage && assignable.length > 0 && (
        <InviteDialog orgId={orgId} roles={assignable} open={inviting} onClose={() => setInviting(false)} />
      )}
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
