import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { analyticsApi, workspacesApi } from '../../api/photographer'
import { Alert, Button, Card, CheckField, ConfirmDialog, SelectField, TextField, useToast } from '../../components/ui'
import { useActiveWorkspace } from '../../lib/workspace'
import { formatDateTime } from '../../lib/format'
import { useReportLink } from './hooks'

/** 22.7: a password and end date for the link, and a summary e-mailed to chosen team members */
function Protection({ eventId }: { eventId: string }) {
  const qc = useQueryClient()
  const toast = useToast()
  const { active } = useActiveWorkspace()
  const key = ['report-settings', eventId]
  const q = useQuery({ queryKey: key, queryFn: () => analyticsApi.reportSettings(eventId) })
  const members = useQuery({ queryKey: ['team', active?.org_id, 'members'], queryFn: () => workspacesApi.members(active!.org_id), enabled: !!active, retry: false })
  const [password, setPassword] = useState('')
  const [until, setUntil] = useState<string | null>(null)
  const [schedule, setSchedule] = useState<'off' | 'weekly' | 'monthly' | null>(null)
  const [chosen, setChosen] = useState<string[] | null>(null)
  const s = q.data
  const date = until ?? (s?.expires_at ? s.expires_at.slice(0, 10) : '')
  const plan = schedule ?? s?.schedule ?? 'off'
  const who = chosen ?? s?.recipients ?? []
  const save = useMutation({
    mutationFn: (extra: { remove_password?: boolean }) =>
      analyticsApi.setReportSettings(eventId, { ...(password ? { password } : {}), ...extra, expires_on: date || null, schedule: plan === 'off' ? null : plan, recipients: plan === 'off' ? [] : who }),
    onSuccess: (r) => {
      qc.setQueryData(key, r)
      setPassword('')
      setUntil(null)
      setSchedule(null)
      setChosen(null)
      toast.show('Saved.', 'success')
    },
  })
  if (!s) return q.error ? <Alert className="mt-3">{q.error.message}</Alert> : null
  return (
    <div className="mt-4 space-y-3 border-t border-line pt-4">
      <h3 className="font-medium">Protect the link</h3>
      <TextField label={s.has_password ? 'New password (leave empty to keep the current one)' : 'Password (optional)'} type="password" autoComplete="new-password" minLength={6} maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} />
      <TextField label="Link stops working after (optional)" type="date" value={date} onChange={(e) => setUntil(e.target.value)} />
      <h3 className="pt-2 font-medium">E-mail a summary to your team</h3>
      <SelectField label="How often" value={plan} onChange={(e) => setSchedule(e.target.value as 'off' | 'weekly' | 'monthly')}>
        <option value="off">Never</option>
        <option value="weekly">Every week (the last 7 days)</option>
        <option value="monthly">Every month (the last 30 days)</option>
      </SelectField>
      {plan !== 'off' && (
        <fieldset className="space-y-1">
          <legend className="text-sm font-medium">Who gets it</legend>
          {members.error && <p className="text-sm text-muted">The team list is not available to you.</p>}
          {members.data?.map((m) => (
            <CheckField key={m.user_id} label={`${m.display_name} (${m.email})`} checked={who.includes(m.user_id)} onChange={(e) => setChosen(e.target.checked ? [...who, m.user_id] : who.filter((x) => x !== m.user_id))} />
          ))}
          {!s.mail_available && <p className="text-sm text-muted">E-mail is not set up on this server yet, so nothing is sent until it is.</p>}
          {s.last_sent_at && <p className="text-sm text-muted">Last sent {formatDateTime(s.last_sent_at)}.</p>}
        </fieldset>
      )}
      {save.error && <Alert>{save.error.message}</Alert>}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" loading={save.isPending} disabled={password.length > 0 && password.length < 6} onClick={() => save.mutate({})}>
          Save
        </Button>
        {s.has_password && (
          <Button size="sm" variant="secondary" disabled={save.isPending} onClick={() => save.mutate({ remove_password: true })}>
            Remove password
          </Button>
        )}
      </div>
    </div>
  )
}

/** A read-only page with the engagement numbers only, for a client or sponsor who has no login. */
export function ReportLinkCard({ eventId }: { eventId: string }) {
  const q = useReportLink(eventId)
  const qc = useQueryClient()
  const toast = useToast()
  const [confirm, setConfirm] = useState<'replace' | 'off' | null>(null)
  const set = (d: unknown) => qc.setQueryData(['report-link', eventId], d)
  const on = useMutation({
    mutationFn: (replace: boolean) => analyticsApi.enableReportLink(eventId, replace),
    onSuccess: (d, replace) => {
      set(d)
      setConfirm(null)
      toast.show(replace ? 'New report link made. The old one no longer works.' : 'Report link is on.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const off = useMutation({
    mutationFn: () => analyticsApi.disableReportLink(eventId),
    onSuccess: () => {
      set({ enabled: false, path: null })
      setConfirm(null)
      toast.show('Report link is off.', 'success')
    },
  })
  const url = q.data?.path ? `${window.location.origin}${q.data.path}` : null
  const copy = async () => {
    if (!url) return
    try {
      await navigator.clipboard.writeText(url)
      toast.show('Link copied.', 'success')
    } catch {
      toast.show('Could not copy. Select the link and copy it by hand.', 'error')
    }
  }
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">Report link for clients and sponsors</h2>
      <p className="mt-1 text-sm text-muted">
        Anyone with the link sees the engagement numbers for this event and nothing else: no photos, no names, no guest links, no e-mail addresses. It is read-only and search engines are told to skip it.
      </p>
      {q.error && <Alert className="mt-3">{q.error.message}</Alert>}
      {q.data?.enabled && url ? (
        <div className="mt-3 space-y-3">
          <input readOnly aria-label="Report link" value={url} className="w-full rounded-lg border border-line bg-paper px-3 py-2 text-sm" onFocus={(e) => e.currentTarget.select()} />
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={copy}>
              Copy link
            </Button>
            <Button variant="secondary" onClick={() => setConfirm('replace')}>
              Make a new link
            </Button>
            <Button variant="ghost" onClick={() => setConfirm('off')}>
              Turn off
            </Button>
          </div>
          <Protection eventId={eventId} />
        </div>
      ) : (
        <Button className="mt-3" loading={on.isPending} disabled={q.isPending} onClick={() => on.mutate(false)}>
          Create a report link
        </Button>
      )}
      <ConfirmDialog
        open={confirm === 'replace'}
        title="Make a new report link?"
        confirmLabel="Make a new link"
        busy={on.isPending}
        onConfirm={() => on.mutate(true)}
        onClose={() => setConfirm(null)}
      >
        <p>The current link stops working at once. Send the new one to whoever should still see the numbers.</p>
      </ConfirmDialog>
      <ConfirmDialog open={confirm === 'off'} title="Turn the report link off?" confirmLabel="Turn off" danger busy={off.isPending} onConfirm={() => off.mutate()} onClose={() => setConfirm(null)}>
        <p>The link stops working. You can create a new one later.</p>
      </ConfirmDialog>
    </Card>
  )
}
