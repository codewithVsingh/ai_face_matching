import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { devicesApi } from '../../api/devices'
import type { LinkedComputer, Pairing } from '../../api/devices'
import { Alert, Badge, Button, Card, ConfirmDialog, EmptyState, ErrorState, SectionHeading, Skeleton, useToast } from '../../components/ui'
import { formatDateTime } from '../../lib/format'
import { useActiveWorkspace } from '../../lib/workspace'
import { FeatureNotice } from '../../features/billing/FeatureNotice'

/** Settings > Computers: link a desktop computer for large uploads and local culling, and remove it again. */
export function ComputersSettings() {
  const { active } = useActiveWorkspace()
  const org = active?.org_id ?? ''
  const qc = useQueryClient()
  const toast = useToast()
  const [pairing, setPairing] = useState<Pairing | null>(null)
  const [left, setLeft] = useState(0)
  const [remove, setRemove] = useState<LinkedComputer | null>(null)
  const list = useQuery({ queryKey: ['devices', org], queryFn: () => devicesApi.list(org), enabled: !!org })

  const make = useMutation({
    mutationFn: () => devicesApi.pair(org),
    onSuccess: (p) => setPairing(p),
    onError: (e) => toast.show(e.message, 'error'),
  })
  const revoke = useMutation({
    mutationFn: (id: string) => devicesApi.revoke(org, id),
    onSuccess: () => {
      setRemove(null)
      qc.invalidateQueries({ queryKey: ['devices', org] })
      toast.show('That computer was removed. It can no longer upload.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })

  // the code counts down on screen, then disappears: it is never kept
  useEffect(() => {
    if (!pairing) return
    const tick = () => {
      const s = Math.max(0, Math.round((new Date(pairing.expires_at).getTime() - Date.now()) / 1000))
      setLeft(s)
      if (s === 0) setPairing(null)
    }
    tick()
    const t = setInterval(tick, 1000)
    return () => clearInterval(t)
  }, [pairing])

  // a computer that just linked appears without a reload
  useEffect(() => {
    if (!pairing) return
    const t = setInterval(() => qc.invalidateQueries({ queryKey: ['devices', org] }), 4000)
    return () => clearInterval(t)
  }, [pairing, org, qc])

  return (
    <div className="settings-grid">
      <FeatureNotice feature="desktop" />
      <Card>
        <SectionHeading icon="download" title="Link a desktop computer">
          The EventLens desktop app uploads large shoots from folders on your computer, keeps going after a lost
          connection, skips photos the event already has, and can help you pick the best frames before anything is
          uploaded. It only reads your original photos: it never deletes or changes them.
        </SectionHeading>
        <Alert tone="neutral">
          <strong>Run from source for now.</strong>
          {' '}There is no installer yet. The app is started from the project folder with{' '}
          <code>python -m eventlens_desktop</code>. Then type the code below into it.
        </Alert>
        {pairing ? (
          <div className="mt-4" aria-live="polite">
            <p className="text-sm text-muted">Type this code into the desktop app. It works once.</p>
            <p className="my-2 select-all font-mono text-3xl tracking-widest" data-testid="pair-code">
              {pairing.code}
            </p>
            <p className="text-sm text-muted">
              Expires in {Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')}. Only you can see it, and it is not
              shown again.
            </p>
            <div className="mt-3 flex gap-2">
              <Button variant="secondary" onClick={() => navigator.clipboard?.writeText(pairing.code)}>
                Copy code
              </Button>
              <Button variant="ghost" onClick={() => setPairing(null)}>
                Hide code
              </Button>
            </div>
          </div>
        ) : (
          <div className="mt-4">
            <Button loading={make.isPending} onClick={() => make.mutate()}>
              Link a computer
            </Button>
          </div>
        )}
      </Card>

      <Card>
        <SectionHeading icon="activity" title="Connected computers">
          Each computer acts as the person who linked it, inside this workspace only, and can only upload photos to
          events that person may upload to. Remove one you no longer use or trust.
        </SectionHeading>
        {list.isPending && <Skeleton lines={2} />}
        {list.error && <ErrorState message={list.error.message} onRetry={() => list.refetch()} />}
        {list.data && list.data.length === 0 && (
          <EmptyState title="No computer is linked">Make a code above and enter it in the desktop app.</EmptyState>
        )}
        <ul className="divide-y divide-line">
          {list.data?.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div>
                <strong className="text-[15px]">{d.label}</strong> {d.mine && <Badge tone="good">Yours</Badge>}
                <p className="text-sm text-muted">
                  {d.mine ? '' : `${d.owner_name} · `}Linked {formatDateTime(d.created_at)}
                  {d.last_seen_at ? ` · last seen ${formatDateTime(d.last_seen_at)}` : ' · not seen yet'}
                  {d.client_version ? ` · version ${d.client_version}` : ''}
                </p>
              </div>
              <Button variant="secondary" size="sm" onClick={() => setRemove(d)}>
                Remove <span className="sr-only">{d.label}</span>
              </Button>
            </li>
          ))}
        </ul>
      </Card>

      <ConfirmDialog
        open={!!remove}
        title="Remove this computer?"
        confirmLabel="Remove"
        danger
        busy={revoke.isPending}
        onConfirm={() => remove && revoke.mutate(remove.id)}
        onClose={() => setRemove(null)}
      >
        “{remove?.label}” stops working at once. Photos it already uploaded stay in their events, and files waiting on
        that computer stay on that computer.
      </ConfirmDialog>
    </div>
  )
}
