/** 22.2: what an owner can do to a whole workspace: keep records for a set time, hand it over, delete it. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { workspaceSafetyApi } from '../../api/account'
import type { Retention } from '../../api/account'
import { workspacesApi } from '../../api/photographer'
import { Alert, Button, Card, ErrorState, SectionHeading, SelectField, Skeleton, TextField, useToast } from '../../components/ui'
import { formatDateTime } from '../../lib/format'
import { useActiveWorkspace } from '../../lib/workspace'

const PERIODS: { key: keyof Retention; label: string; choices: [number, string][] }[] = [
  { key: 'archive_events_days', label: 'Archive events (closes guest access and removes face data) after', choices: [[90, '3 months'], [180, '6 months'], [365, '1 year'], [730, '2 years']] },
  { key: 'delete_rsvp_days', label: 'Delete invitation replies after', choices: [[30, '1 month'], [90, '3 months'], [365, '1 year']] },
  { key: 'delete_enquiry_days', label: 'Remove personal details from lost enquiries after', choices: [[180, '6 months'], [365, '1 year'], [730, '2 years']] },
  { key: 'erase_contact_days', label: 'Erase archived contacts after', choices: [[365, '1 year'], [730, '2 years'], [1825, '5 years']] },
]

function RetentionCard({ orgId }: { orgId: string }) {
  const qc = useQueryClient()
  const toast = useToast()
  const saved = useQuery({ queryKey: ['retention', orgId], queryFn: () => workspaceSafetyApi.retention(orgId) })
  const [draft, setDraft] = useState<Retention | null>(null)
  const value = draft ?? saved.data
  const save = useMutation({
    mutationFn: () => workspaceSafetyApi.setRetention(orgId, value!),
    onSuccess: (d) => {
      qc.setQueryData(['retention', orgId], d)
      setDraft(null)
      toast.show('Saved.', 'success')
    },
  })
  return (
    <Card>
      <SectionHeading icon="clock" title="How long records are kept">
        Everything is kept unless you choose otherwise. Photos are never deleted by these settings.
      </SectionHeading>
      {saved.isPending && <Skeleton lines={3} />}
      {saved.error && <ErrorState message={saved.error.message} onRetry={() => saved.refetch()} />}
      {value && (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            save.mutate()
          }}
        >
          {PERIODS.map((p) => (
            <SelectField
              key={p.key}
              label={p.label}
              value={String(value[p.key] ?? '')}
              onChange={(e) => setDraft({ ...value, [p.key]: e.target.value ? Number(e.target.value) : null })}
            >
              <option value="">Never (keep)</option>
              {p.choices.map(([n, label]) => (
                <option key={n} value={n}>
                  {label}
                </option>
              ))}
            </SelectField>
          ))}
          {save.error && <Alert>{save.error.message}</Alert>}
          <Button type="submit" loading={save.isPending} disabled={!draft}>
            Save
          </Button>
        </form>
      )}
    </Card>
  )
}

function TransferCard({ orgId, myId }: { orgId: string; myId: string }) {
  const qc = useQueryClient()
  const toast = useToast()
  const members = useQuery({ queryKey: ['team', orgId, 'members'], queryFn: () => workspacesApi.members(orgId) })
  const [person, setPerson] = useState('')
  const [password, setPassword] = useState('')
  const hand = useMutation({
    mutationFn: () => workspaceSafetyApi.transfer(orgId, password, person),
    onSuccess: () => {
      setPassword('')
      setPerson('')
      void qc.invalidateQueries()
      toast.show('The workspace was handed over. You are now an admin.', 'success')
    },
  })
  const others = (members.data ?? []).filter((m) => m.user_id !== myId)
  return (
    <Card>
      <SectionHeading icon="users" title="Hand the workspace to someone else">
        They become the owner and you become an admin.
      </SectionHeading>
      {members.isPending && <Skeleton lines={2} />}
      {members.data && others.length === 0 && <p className="text-sm text-muted">Invite the person to your team first.</p>}
      {others.length > 0 && (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            hand.mutate()
          }}
        >
          <SelectField label="New owner" value={person} onChange={(e) => setPerson(e.target.value)}>
            <option value="">Choose a team member</option>
            {others.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {`${m.display_name} (${m.email})`}
              </option>
            ))}
          </SelectField>
          <TextField label="Your password" type="password" autoComplete="current-password" required maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} />
          {hand.error && <Alert>{hand.error.message}</Alert>}
          <Button type="submit" loading={hand.isPending} disabled={!person || !password}>
            Hand over
          </Button>
        </form>
      )}
    </Card>
  )
}

function DeleteWorkspaceCard({ orgId, name, due }: { orgId: string; name: string; due: string | null }) {
  const qc = useQueryClient()
  const [typed, setTyped] = useState('')
  const [password, setPassword] = useState('')
  const refresh = () => qc.invalidateQueries()
  const remove = useMutation({
    mutationFn: () => workspaceSafetyApi.remove(orgId, password, typed),
    onSuccess: () => {
      setTyped('')
      setPassword('')
      void refresh()
    },
  })
  const keep = useMutation({ mutationFn: () => workspaceSafetyApi.keep(orgId), onSuccess: refresh })
  return (
    <Card>
      <SectionHeading icon="trash" title="Delete this workspace">
        Guest links close at once. You have 14 days to stop it; then all photos, events and client records are removed.
        Invoices we issued to you are kept.
      </SectionHeading>
      {due ? (
        <div className="space-y-3">
          <Alert tone="warn">
            <strong>{name}</strong> will be deleted on {formatDateTime(due)}.
          </Alert>
          {keep.error && <Alert>{keep.error.message}</Alert>}
          <Button loading={keep.isPending} onClick={() => keep.mutate()}>
            Keep this workspace
          </Button>
        </div>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            remove.mutate()
          }}
        >
          <TextField label={`Type the workspace name (${name})`} autoComplete="off" required value={typed} onChange={(e) => setTyped(e.target.value)} />
          <TextField label="Your password" type="password" autoComplete="current-password" required maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} />
          {remove.error && <Alert>{remove.error.message}</Alert>}
          <Button type="submit" variant="danger" loading={remove.isPending} disabled={typed.trim() !== name || !password}>
            Delete workspace
          </Button>
        </form>
      )}
    </Card>
  )
}

export function WorkspaceSafety({ myId }: { myId: string }) {
  const { active } = useActiveWorkspace()
  if (!active || active.role !== 'owner') return null
  return (
    <div className="mt-6 space-y-6">
      <h2 className="font-display text-xl font-semibold">Owner settings for {active.org_name}</h2>
      <RetentionCard orgId={active.org_id} />
      <TransferCard orgId={active.org_id} myId={myId} />
      <DeleteWorkspaceCard orgId={active.org_id} name={active.org_name} due={active.deletion_due_at ?? null} />
    </div>
  )
}
