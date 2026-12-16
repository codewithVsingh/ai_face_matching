import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { analyticsApi } from '../../api/photographer'
import { Alert, Button, Card, ConfirmDialog, useToast } from '../../components/ui'
import { useReportLink } from './hooks'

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
