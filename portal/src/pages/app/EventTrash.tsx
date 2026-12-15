import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useCallback, useMemo, useState } from 'react'
import { useOutletContext } from 'react-router'
import { assets as assetsApi } from '../../api/photographer'
import type { Asset, EventItem } from '../../api/types'
import { PhotoGrid } from '../../components/PhotoGrid'
import { Alert, Button, Dialog, EmptyState, PageSpinner, TextField, useToast } from '../../components/ui'
import { cn } from '../../lib/format'
import { useMe } from '../../lib/session'
import { useAssets } from './queries'

/** The word a person has to type before photos are destroyed for good. */
const PERMANENT_DELETE_WORD = 'DELETE'

/**
 * Minimal Trash: see what was moved to the trash, put photos back, or (workspace owners only)
 * delete them for good. Moving to the trash is the portal's normal "delete"; this is the only
 * place that can destroy an original.
 */
export default function EventTrash() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()
  const me = useMe()
  const isOwner = me.data?.memberships.some((m) => m.org_id === event.org_id && m.role === 'owner') ?? false

  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [destroying, setDestroying] = useState<string[] | null>(null)

  const q = useAssets(event.id, { trash: true })
  const items = useMemo(() => q.data?.pages.flatMap((p) => p.items) ?? [], [q.data])
  const total = q.data?.pages[0]?.total ?? 0
  const onNearEnd = useCallback(() => {
    if (q.hasNextPage && !q.isFetchingNextPage) void q.fetchNextPage()
  }, [q])

  const run = useMutation({
    mutationFn: async ({ ids, op }: { ids: string[]; op: 'restore' | 'destroy' }) => {
      const results = await Promise.allSettled(
        ids.map((id) => (op === 'restore' ? assetsApi.restore(id) : assetsApi.remove(id))),
      )
      return { op, ok: results.filter((r) => r.status === 'fulfilled').length, failed: results.filter((r) => r.status === 'rejected').length }
    },
    onSuccess: ({ op, ok, failed }) => {
      qc.invalidateQueries({ queryKey: ['assets', event.id] })
      qc.invalidateQueries({ queryKey: ['albums', event.id] })
      qc.invalidateQueries({ queryKey: ['event', event.id] })
      qc.invalidateQueries({ queryKey: ['account-usage'] })
      setSelected(new Set())
      setDestroying(null)
      const what = op === 'restore' ? 'Restored' : 'Permanently deleted'
      const text = `${what} ${ok} photo${ok === 1 ? '' : 's'}${failed ? `; ${failed} failed` : ''}.`
      toast.show(text, failed ? 'error' : 'success')
    },
  })

  const toggle = (id: string) =>
    setSelected((s) => {
      const n = new Set(s)
      if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })
  const ids = [...selected]

  return (
    <div>
      <p className="mb-4 max-w-2xl text-sm text-muted">
        Photos you move to the trash are hidden from guests, left out of downloads and not used for face matching. They
        stay here until you restore them
        {isOwner ? ' or delete them for good' : ''}; nothing is removed automatically.
        {!isOwner && ' Only the workspace owner can delete photos for good.'}
      </p>

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <p className="mr-auto text-sm text-muted" role="status" aria-live="polite">
          {total} photo{total === 1 ? '' : 's'} in the trash
          {selected.size > 0 && ` · ${selected.size} selected`}
        </p>
        <Button
          size="sm"
          variant="secondary"
          disabled={items.length === 0}
          onClick={() => setSelected(new Set(items.map((a) => a.id)))}
        >
          Select all loaded
        </Button>
        <Button size="sm" variant="ghost" disabled={selected.size === 0} onClick={() => setSelected(new Set())}>
          Clear
        </Button>
        <Button
          size="sm"
          disabled={selected.size === 0}
          loading={run.isPending && run.variables?.op === 'restore'}
          onClick={() => run.mutate({ ids, op: 'restore' })}
        >
          Restore{selected.size > 0 ? ` ${selected.size}` : ''}
        </Button>
        {isOwner && (
          <Button size="sm" variant="danger" disabled={selected.size === 0} onClick={() => setDestroying(ids)}>
            Delete permanently…
          </Button>
        )}
      </div>

      {q.isPending && <PageSpinner label="Loading the trash" />}
      {q.error && <Alert>{q.error.message}</Alert>}
      {!q.isPending && items.length === 0 && (
        <EmptyState title="The trash is empty">Photos you move to the trash from the Photos tab show up here.</EmptyState>
      )}
      {items.length > 0 && (
        <PhotoGrid<Asset>
          label="Photos in the trash"
          items={items}
          getKey={(a) => a.id}
          onNearEnd={onNearEnd}
          renderTile={(a, i) => <TrashTile asset={a} index={i} selected={selected.has(a.id)} onToggle={() => toggle(a.id)} />}
        />
      )}

      <Dialog
        open={destroying !== null}
        onClose={() => setDestroying(null)}
        title={`Delete ${destroying?.length ?? 0} photo${destroying?.length === 1 ? '' : 's'} for good?`}
        size="sm"
      >
        <PermanentDeleteForm
          count={destroying?.length ?? 0}
          busy={run.isPending}
          error={run.error?.message}
          onCancel={() => setDestroying(null)}
          onConfirm={() => run.mutate({ ids: destroying ?? [], op: 'destroy' })}
        />
      </Dialog>
    </div>
  )
}

function TrashTile({
  asset,
  index,
  selected,
  onToggle,
}: {
  asset: Asset
  index: number
  selected: boolean
  onToggle: () => void
}) {
  const ready = asset.status === 'ready'
  return (
    <div className={cn('relative aspect-square overflow-hidden rounded-lg bg-line', selected && 'ring-4 ring-brand-600')}>
      <button
        type="button"
        onClick={onToggle}
        aria-pressed={selected}
        aria-label={`Trashed photo ${index + 1}: ${asset.original_filename}${selected ? ', selected' : ''}`}
        className="absolute inset-0 block size-full text-left"
      >
        {ready ? (
          <img src={asset.thumb_url} alt="" loading="lazy" decoding="async" className="size-full object-cover opacity-70" />
        ) : (
          <span className="flex size-full items-center justify-center p-2 text-center text-xs text-muted">
            <span className="truncate">{asset.original_filename}</span>
          </span>
        )}
        <span
          aria-hidden="true"
          className={cn(
            'absolute left-1.5 top-1.5 grid size-7 place-items-center rounded-md border-2 border-white bg-black/40 text-white',
            selected && 'border-brand-600 bg-brand-600',
          )}
        >
          {selected ? '✓' : ''}
        </span>
      </button>
    </div>
  )
}

/** Remounted on every open (the dialog renders its body only while open), so it always starts empty. */
function PermanentDeleteForm({
  count,
  busy,
  error,
  onCancel,
  onConfirm,
}: {
  count: number
  busy: boolean
  error?: string
  onCancel: () => void
  onConfirm: () => void
}) {
  const [typed, setTyped] = useState('')
  const ok = typed.trim() === PERMANENT_DELETE_WORD
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault()
        if (ok) onConfirm()
      }}
    >
      <p className="text-[15px] text-muted">
        The original{count === 1 ? '' : 's'}, the previews and any face data of {count === 1 ? 'this photo' : 'these photos'} are
        erased. <strong className="text-ink">This cannot be undone.</strong> Guests and downloads already no longer show{' '}
        {count === 1 ? 'it' : 'them'}.
      </p>
      <TextField
        label={`Type ${PERMANENT_DELETE_WORD} to confirm`}
        value={typed}
        onChange={(e) => setTyped(e.target.value)}
        autoComplete="off"
        autoFocus
      />
      {error && <Alert>{error}</Alert>}
      <div className="flex justify-end gap-2 pt-2">
        <Button variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="submit" variant="danger" loading={busy} disabled={!ok}>
          Delete permanently
        </Button>
      </div>
    </form>
  )
}
