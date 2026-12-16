import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { analyticsApi } from '../../api/photographer'
import { Alert, Badge, Button, Card, ConfirmDialog, TextField, useToast } from '../../components/ui'
import { formatDateTime } from '../../lib/format'
import { fmtInt, fmtPct } from './model'
import { useOperations } from './hooks'

/**
 * Large-event operations: what is happening right now (refreshed every 10 s while this tab is open) and
 * one reversible switch, "pause guests". While paused nobody new gets in and nobody keeps browsing, and
 * guests are shown your note. You and your team can still preview the gallery.
 */
export function OperationsCard({ eventId, canManage }: { eventId: string; canManage: boolean }) {
  const q = useOperations(eventId)
  const qc = useQueryClient()
  const toast = useToast()
  const [asking, setAsking] = useState(false)
  const [note, setNote] = useState('')
  const refresh = (o: unknown) => {
    qc.setQueryData(['operations', eventId], o)
    void qc.invalidateQueries({ queryKey: ['event', eventId] }) // the paused banner follows
  }
  const pause = useMutation({
    mutationFn: () => analyticsApi.pause(eventId, note),
    onSuccess: (o) => {
      refresh(o)
      setAsking(false)
      toast.show('Guests are paused. They see your note and can try again.', 'success')
    },
  })
  const resume = useMutation({
    mutationFn: () => analyticsApi.resume(eventId),
    onSuccess: (o) => {
      refresh(o)
      toast.show('Guests can get in again.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const o = q.data
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-lg font-semibold">Right now</h2>
          <p className="text-sm text-muted">Refreshes every 10 seconds while you are on this page.</p>
        </div>
        {o && (o.paused ? <Badge tone="warn">Guests paused</Badge> : <Badge tone="good">Guests can get in</Badge>)}
      </div>
      {q.error && <Alert className="mt-3">{q.error.message}</Alert>}
      {o && (
        <>
          <dl className="mt-4 grid grid-cols-2 gap-3 text-sm md:grid-cols-4">
            <div><dt className="text-muted">Guests browsing now</dt><dd className="text-2xl font-semibold tabular-nums">{fmtInt(o.active_sessions)}</dd></div>
            <div><dt className="text-muted">Visits, last 15 min</dt><dd className="text-2xl font-semibold tabular-nums">{fmtInt(o.visits_15m)}</dd></div>
            <div><dt className="text-muted">Searches, last 15 min</dt><dd className="text-2xl font-semibold tabular-nums">{fmtInt(o.searches_15m)}</dd></div>
            <div><dt className="text-muted">Photos waiting / running</dt><dd className="text-2xl font-semibold tabular-nums">{fmtInt(o.jobs_waiting)} / {fmtInt(o.jobs_running)}</dd></div>
            <div><dt className="text-muted">Photos processing</dt><dd className="text-2xl font-semibold tabular-nums">{fmtInt(o.photos_processing)}</dd></div>
            <div><dt className="text-muted">Photos failed</dt><dd className="text-2xl font-semibold tabular-nums">{fmtInt(o.photos_failed)}</dd></div>
            <div><dt className="text-muted">Failure rate, 24 h</dt><dd className="text-2xl font-semibold tabular-nums">{fmtPct(o.failure_rate_24h, 1)}</dd></div>
            <div><dt className="text-muted">E-mails waiting</dt><dd className="text-2xl font-semibold tabular-nums">{fmtInt(o.mail_waiting)}</dd></div>
          </dl>
          {o.paused && (
            <Alert tone="warn" className="mt-4">
              Guest access has been paused{o.paused_at ? ` since ${formatDateTime(o.paused_at)}` : ''}.{o.pause_note ? ` Guests are told: “${o.pause_note}”` : ''}
            </Alert>
          )}
          {canManage && (
            <div className="mt-4">
              {o.paused ? (
                <Button loading={resume.isPending} onClick={() => resume.mutate()}>
                  Let guests back in
                </Button>
              ) : (
                <Button variant="secondary" onClick={() => setAsking(true)}>
                  Pause guest access
                </Button>
              )}
            </div>
          )}
        </>
      )}
      <ConfirmDialog
        open={asking}
        title="Pause guest access?"
        confirmLabel="Pause guests"
        danger
        busy={pause.isPending}
        error={pause.error?.message}
        onConfirm={() => pause.mutate()}
        onClose={() => setAsking(false)}
      >
        <p>
          Nobody new can open the gallery and people already in stop at their next tap. Their photos and matches are not lost. You can resume at any time, and you can still preview the gallery yourself.
        </p>
        <TextField label="Message for guests (optional)" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} hint="For example: “Back in 10 minutes while we catch up on uploads.”" />
      </ConfirmDialog>
    </Card>
  )
}
