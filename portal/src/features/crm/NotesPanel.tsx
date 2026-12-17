import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { crmApi } from '../../api/crm'
import type { Note } from '../../api/crm'
import { Alert, Badge, Button, Card, Spinner, TextAreaField, TextField } from '../../components/ui'
import { formatDateTime } from '../../lib/format'
import { useCrm } from './bits'

type Subject = { lead_id: string } | { contact_id: string } | { job_id: string }
const KINDS: { value: Note['kind']; label: string }[] = [
  { value: 'note', label: 'Note' },
  { value: 'call', label: 'Call' },
  { value: 'meeting', label: 'Meeting' },
  { value: 'follow_up', label: 'Follow-up' },
]
const KIND_LABEL = Object.fromEntries(KINDS.map((k) => [k.value, k.label])) as Record<Note['kind'], string>

/** Notes, calls and follow-ups on one lead, contact or job. A follow-up has a date and time and shows up on the dashboard and calendar. */
export function NotesPanel({ subject, title = 'Notes and follow-ups' }: { subject: Subject; title?: string }) {
  const { org, canManage } = useCrm()
  const qc = useQueryClient()
  const key = ['crm', org, 'notes', subject]
  const list = useQuery({ queryKey: key, queryFn: () => crmApi.notes(org, subject), enabled: !!org })
  const [kind, setKind] = useState<Note['kind']>('note')
  const [body, setBody] = useState('')
  const [due, setDue] = useState('')
  const done = () => {
    void qc.invalidateQueries({ queryKey: ['crm', org] })
  }
  const add = useMutation({
    mutationFn: () => crmApi.addNote(org, { ...subject, kind, body: body.trim(), due_at: kind === 'follow_up' && due ? new Date(due).toISOString() : null }),
    onSuccess: () => {
      setBody('')
      setDue('')
      done()
    },
  })
  const toggle = useMutation({ mutationFn: (n: Note) => crmApi.updateNote(org, n.id, { done: !n.done_at }), onSuccess: done })
  const remove = useMutation({ mutationFn: (n: Note) => crmApi.deleteNote(org, n.id), onSuccess: done })
  const needsDue = kind === 'follow_up'
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">{title}</h2>
      {canManage && (
        <form
          className="mt-3 space-y-3"
          onSubmit={(e) => {
            e.preventDefault()
            if (body.trim() && (!needsDue || due)) add.mutate()
          }}
        >
          <div className="flex flex-wrap gap-3">
            <label className="text-sm">
              <span className="mb-1 block font-medium">Type</span>
              <select className="select-control rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={kind} onChange={(e) => setKind(e.target.value as Note['kind'])}>
                {KINDS.map((k) => (
                  <option key={k.value} value={k.value}>
                    {k.label}
                  </option>
                ))}
              </select>
            </label>
            {needsDue && <TextField label="Due" type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} className="w-56" required />}
          </div>
          <TextAreaField label={needsDue ? 'What to do' : 'What happened'} rows={2} value={body} maxLength={2000} onChange={(e) => setBody(e.target.value)} />
          {add.error && <Alert>{add.error.message}</Alert>}
          <Button type="submit" loading={add.isPending} disabled={!body.trim() || (needsDue && !due)}>
            Add {KIND_LABEL[kind].toLowerCase()}
          </Button>
        </form>
      )}
      {list.isPending && <Spinner />}
      {list.error && <Alert className="mt-3">{list.error.message}</Alert>}
      {list.data && list.data.length === 0 && <p className="mt-4 text-[15px] text-muted">Nothing written yet.</p>}
      <ul role="list" className="mt-4 divide-y divide-line">
        {list.data?.map((n) => (
          <li key={n.id} className="py-3">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={n.kind === 'follow_up' ? (n.done_at ? 'good' : n.overdue ? 'bad' : 'warn') : 'neutral'}>{KIND_LABEL[n.kind]}</Badge>
              {n.kind === 'follow_up' && n.done_at && <span className="text-sm text-muted">Done {formatDateTime(n.done_at)}</span>}
              {n.kind === 'follow_up' && !n.done_at && n.due_at && (
                <span className={n.overdue ? 'text-sm font-medium text-rose-700' : 'text-sm text-muted'}>
                  {n.overdue ? 'Overdue: ' : 'Due '}
                  {formatDateTime(n.due_at)}
                </span>
              )}
              <span className="ml-auto text-xs text-muted">
                {n.by ? `${n.by} · ` : ''}
                {formatDateTime(n.created_at)}
              </span>
            </div>
            <p className="mt-1.5 whitespace-pre-wrap text-[15px]">{n.body}</p>
            {canManage && (
              <div className="mt-2 flex gap-2">
                {n.kind === 'follow_up' && (
                  <Button size="sm" variant="secondary" loading={toggle.isPending && toggle.variables?.id === n.id} onClick={() => toggle.mutate(n)}>
                    {n.done_at ? 'Reopen' : 'Mark done'}
                  </Button>
                )}
                <Button size="sm" variant="ghost" onClick={() => remove.mutate(n)}>
                  Delete
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </Card>
  )
}
