import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useCallback, useMemo, useState } from 'react'
import { useOutletContext } from 'react-router'
import { drive as driveApi } from '../../api/photographer'
import type { Asset, BulkAction, EventItem } from '../../api/types'
import { PhotoGrid } from '../../components/PhotoGrid'
import { Alert, Button, Dialog, EmptyState, Icon, PageSpinner, TextField, useToast } from '../../components/ui'
import { driveKeys, useAssets } from './queries'
import { cn, formatDate } from '../../lib/format'
import { useMe } from '../../lib/session'

/** The word a person has to type before photos are destroyed for good. */
const PERMANENT_DELETE_WORD = 'DELETE'
const MAX_BULK = 2000

/**
 * The Trash: see what was moved to the trash (with where it came from and when), put photos back, or
 * (workspace owners only) delete them for good. Moving to the trash is the portal's normal "delete";
 * nothing here is removed automatically.
 */
export default function EventTrash() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()
  const me = useMe()
  const isOwner = me.data?.memberships.some((m) => m.org_id === event.org_id && m.role === 'owner') ?? false

  const [search, setSearch] = useState('')
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [allKey, setAllKey] = useState<string | null>(null) // "everything in this search" was chosen for this search text
  const [destroying, setDestroying] = useState(false)

  const filter = useMemo(() => ({ trash: true, ...(search.trim() ? { q: search.trim() } : {}) }), [search])
  const q = useAssets(event.id, filter, { sort: 'uploaded', dir: 'desc' })
  const items = useMemo(() => q.data?.pages.flatMap((p) => p.items) ?? [], [q.data])
  const total = q.data?.pages[0]?.total ?? 0
  const allMatching = allKey === search.trim() && allKey !== null
  const count = allMatching ? total : picked.size
  const onNearEnd = useCallback(() => {
    if (q.hasNextPage && !q.isFetchingNextPage) void q.fetchNextPage()
  }, [q])
  const reset = () => {
    setPicked(new Set())
    setAllKey(null)
    setDestroying(false)
  }

  const run = useMutation({
    mutationFn: (op: { action: Extract<BulkAction, 'restore' | 'purge'> }) =>
      driveApi.bulk(event.id, {
        action: op.action,
        ...(allMatching ? { scope: filter } : { ids: [...picked] }),
        ...(op.action === 'purge' ? { confirm_count: count } : {}),
      }),
    onSuccess: (r, op) => {
      for (const key of driveKeys(event.id)) qc.invalidateQueries({ queryKey: key })
      reset()
      const what = op.action === 'restore' ? 'Restored' : 'Permanently deleted'
      const text = `${what} ${r.succeeded} photo${r.succeeded === 1 ? '' : 's'}${r.failed_total ? `; ${r.failed_total} failed (${r.failed[0]?.reason ?? 'unknown reason'})` : ''}.`
      toast.show(text, r.failed_total ? 'error' : 'success')
    },
  })

  const toggle = (id: string) => {
    setAllKey(null)
    setPicked((s) => {
      const n = new Set(s)
      if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })
  }
  const everyLoadedPicked = items.length > 0 && items.every((a) => picked.has(a.id))

  return (
    <div>
      <p className="mb-4 max-w-2xl text-sm text-muted">
        Photos you move to the trash are hidden from guests, left out of downloads and not used for face matching. They stay here until you restore them
        {isOwner ? ' or delete them for good' : ''}; nothing is removed automatically.
        {!isOwner && ' Only the workspace owner can delete photos for good.'}
      </p>

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <label className="relative block min-w-44 flex-1 sm:max-w-xs">
          <span className="sr-only">Search the trash</span>
          <Icon name="search" className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value)
              setAllKey(null)
            }}
            placeholder="Search the trash…"
            className="h-9 w-full rounded-xl border border-line-strong bg-surface pl-9 pr-3 text-sm"
          />
        </label>
        <p className="mr-auto text-sm text-muted" role="status" aria-live="polite">
          {total} photo{total === 1 ? '' : 's'} in the trash
          {search.trim() && ' matching your search'}
          {count > 0 && ` · ${count} selected`}
        </p>
        <Button size="sm" variant="secondary" disabled={items.length === 0} onClick={() => setPicked(new Set(items.map((a) => a.id)))}>
          Select all loaded
        </Button>
        <Button size="sm" variant="ghost" disabled={count === 0} onClick={reset}>
          Clear
        </Button>
        <Button size="sm" disabled={count === 0} loading={run.isPending && run.variables?.action === 'restore'} onClick={() => run.mutate({ action: 'restore' })}>
          Restore{count > 0 ? ` ${count}` : ''}
        </Button>
        {isOwner && (
          <Button size="sm" variant="danger" disabled={count === 0} onClick={() => setDestroying(true)}>
            Delete permanently…
          </Button>
        )}
      </div>
      {!allMatching && everyLoadedPicked && total > items.length && (
        <p className="mb-3 text-sm">
          All {items.length} loaded photos are selected.{' '}
          {total <= MAX_BULK ? (
            <button type="button" className="font-medium text-brand-700 underline" onClick={() => setAllKey(search.trim())}>
              Select all {total} photos in the trash{search.trim() ? ' that match' : ''}
            </button>
          ) : (
            <span className="text-muted">More than {MAX_BULK} photos match; narrow the search to act on all of them at once.</span>
          )}
        </p>
      )}
      {allMatching && <p className="mb-3 text-sm font-medium">All {total} photos {search.trim() ? 'matching this search ' : ''}in the trash are selected, including ones not on screen.</p>}
      {run.error && <Alert className="mb-3">{run.error.message}</Alert>}

      {q.isPending && <PageSpinner label="Loading the trash" />}
      {q.error && <Alert>{q.error.message}</Alert>}
      {!q.isPending && items.length === 0 && (
        <EmptyState title={search.trim() ? 'Nothing in the trash matches' : 'The trash is empty'}>
          {search.trim() ? 'Try a different file name.' : 'Photos you move to the trash from the Photo Drive show up here.'}
        </EmptyState>
      )}
      {items.length > 0 && (
        <PhotoGrid<Asset>
          label="Photos in the trash"
          items={items}
          getKey={(a) => a.id}
          onNearEnd={onNearEnd}
          minTile={200}
          renderTile={(a, i) => <TrashTile asset={a} index={i} selected={allMatching || picked.has(a.id)} onToggle={() => toggle(a.id)} />}
        />
      )}

      <Dialog open={destroying} onClose={() => setDestroying(false)} title={`Delete ${count} photo${count === 1 ? '' : 's'} for good?`} size="sm">
        <PermanentDeleteForm count={count} busy={run.isPending} error={run.error?.message} onCancel={() => setDestroying(false)} onConfirm={() => run.mutate({ action: 'purge' })} />
      </Dialog>
    </div>
  )
}

function TrashTile({ asset, index, selected, onToggle }: { asset: Asset; index: number; selected: boolean; onToggle: () => void }) {
  const ready = asset.status === 'ready'
  const from = [asset.album_title, asset.folder_name].filter(Boolean).join(' / ')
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
          className={cn('absolute left-1.5 top-1.5 grid size-7 place-items-center rounded-md border-2 border-white bg-black/40 text-white', selected && 'border-brand-600 bg-brand-600')}
        >
          {selected ? '✓' : ''}
        </span>
        <span className="absolute inset-x-0 bottom-0 bg-ink/80 px-2 py-1.5 text-white">
          <span className="block truncate text-xs font-medium">{asset.original_filename}</span>
          <span className="block truncate text-[11px] text-white/75">
            {asset.deleted_at ? `Deleted ${formatDate(asset.deleted_at)}` : 'In the trash'}
            {from ? ` · from ${from}` : ''}
          </span>
        </span>
      </button>
    </div>
  )
}

/** Remounted on every open (the dialog renders its body only while open), so it always starts empty. */
function PermanentDeleteForm({ count, busy, error, onCancel, onConfirm }: { count: number; busy: boolean; error?: string; onCancel: () => void; onConfirm: () => void }) {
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
        The original{count === 1 ? '' : 's'}, the previews and any face data of {count === 1 ? 'this photo' : 'these photos'} are erased.{' '}
        <strong className="text-ink">This cannot be undone.</strong> Guests and downloads already no longer show {count === 1 ? 'it' : 'them'}.
      </p>
      <TextField label={`Type ${PERMANENT_DELETE_WORD} to confirm`} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" autoFocus />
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
