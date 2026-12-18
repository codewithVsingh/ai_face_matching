import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useOutletContext } from 'react-router'
import { collectionsApi } from '../../api/photographer'
import type { Collection, EventItem } from '../../api/types'
import { Alert, Badge, Button, Card, CheckField, ConfirmDialog, Dialog, EmptyState, ErrorState, PageSpinner, TextAreaField, TextField, useToast } from '../../components/ui'
import { CoverPickerDialog } from '../../features/gallery/CoverPickerDialog'
import { can } from '../../lib/events'
import { useCollections } from './queries'

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`

type Editing = { mode: 'create' } | { mode: 'edit'; c: Collection }

/** Collections: sets of photos that can span albums. Hand-picked, or filled by a tag; public, or private. */
export default function EventCollections() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()
  const list = useCollections(event.id)
  const writer = can(event, 'assets.visibility')
  const builder = can(event, 'albums.write')
  const [editing, setEditing] = useState<Editing | null>(null)
  const [deleting, setDeleting] = useState<Collection | null>(null)
  const [toggling, setToggling] = useState<Collection | null>(null)
  const [coverFor, setCoverFor] = useState<Collection | null>(null)
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['collections', event.id] })
    qc.invalidateQueries({ queryKey: ['assets', event.id] })
    qc.invalidateQueries({ queryKey: ['design', event.id] })
  }
  const remove = useMutation({
    mutationFn: (c: Collection) => collectionsApi.remove(c.id),
    onSuccess: () => {
      refresh()
      qc.invalidateQueries({ queryKey: ['grants', event.id] })
      setDeleting(null)
      toast.show('Collection deleted. Its photos are untouched.', 'success')
    },
  })
  const privacy = useMutation({
    mutationFn: (c: Collection) => collectionsApi.patch(c.id, { private: !c.private }),
    onSuccess: (c) => {
      refresh()
      setToggling(null)
      toast.show(c.private ? 'Now private: its photos only show on links made for it.' : 'Now public: its photos show on event and album links again.', 'success')
    },
  })
  const cover = useMutation({
    mutationFn: (v: { c: Collection; assetId: string | null }) => collectionsApi.patch(v.c.id, { cover_asset_id: v.assetId }),
    onSuccess: (c) => {
      refresh()
      setCoverFor(null)
      toast.show(c.cover_asset_id ? 'Cover photo set.' : 'The cover is chosen automatically again.', 'success')
    },
  })
  const order = useMutation({
    mutationFn: (ids: string[]) => collectionsApi.order(event.id, ids),
    onSuccess: refresh,
  })
  const move = (i: number, d: -1 | 1) => {
    const ids = (list.data ?? []).map((c) => c.id)
    const j = i + d
    if (j < 0 || j >= ids.length) return
    ;[ids[i], ids[j]] = [ids[j]!, ids[i]!]
    order.mutate(ids)
  }

  if (list.isPending) return <PageSpinner label="Loading collections" />
  if (list.error || !list.data) return <ErrorState message={list.error?.message} onRetry={() => list.refetch()} />
  const rows = list.data

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-2xl text-[15px] text-muted">
          A collection groups photos from any album: by hand, or automatically by a tag. Feature collections on the gallery home (Gallery design), or make a link for just one. A <strong>private</strong> collection’s photos are hidden from every other link.
        </p>
        <Button onClick={() => setEditing({ mode: 'create' })} disabled={!builder || event.state !== 'active'}>
          New collection
        </Button>
      </div>

      {rows.length === 0 ? (
        <EmptyState title="No collections yet">Create one, then add photos from the Photo Drive (select photos, then Collection…) or tag photos to fill a tag collection.</EmptyState>
      ) : (
        <ul className="space-y-3">
          {rows.map((c, i) => {
            const locked = c.private && !writer // private collections are for workspace writers
            return (
              <li key={c.id}>
                <Card className="flex flex-wrap items-start gap-4">
                  <div className="size-20 shrink-0 overflow-hidden rounded-lg bg-line">{c.cover_url && <img src={c.cover_url} alt="" className="size-full object-cover" />}</div>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="font-display text-lg font-semibold">{c.title}</h2>
                      {c.private && <Badge tone="warn">Private</Badge>}
                      <Badge tone="neutral">{c.kind === 'tag' ? `Tag: ${c.tag}` : 'Hand-picked'}</Badge>
                    </div>
                    {c.description && <p className="mt-1 text-sm text-muted">{c.description}</p>}
                    <p className="mt-1 text-sm">
                      {plural(c.asset_count, 'photo')}
                      <span className="text-muted"> · {c.visible_count} ready and not hidden · {plural(c.link_count, 'link')} made for it</span>
                    </p>
                    {c.private && <p className="mt-1 text-xs text-muted">Its photos show only on a link made for this collection, never on the event or an album link.</p>}
                    <div className="mt-3 flex flex-wrap gap-2">
                      <Link to={`../photos?coll=${c.id}`} className="text-sm text-brand-700 underline">
                        Open in Photo Drive
                      </Link>
                      {can(event, 'sharing.manage') && (
                        <Link to={`../sharing?collection=${c.id}`} className="text-sm text-brand-700 underline">
                          Make a link for it
                        </Link>
                      )}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-1">
                    <Button size="sm" variant="ghost" aria-label={`Move ${c.title} up`} disabled={!builder || i === 0 || order.isPending} onClick={() => move(i, -1)}>
                      ↑
                    </Button>
                    <Button size="sm" variant="ghost" aria-label={`Move ${c.title} down`} disabled={!builder || i === rows.length - 1 || order.isPending} onClick={() => move(i, 1)}>
                      ↓
                    </Button>
                    <Button size="sm" variant="secondary" disabled={!builder || locked} onClick={() => setEditing({ mode: 'edit', c })}>
                      Edit
                    </Button>
                    <Button size="sm" variant="secondary" disabled={!builder || locked || c.asset_count === 0} onClick={() => setCoverFor(c)}>
                      Choose cover
                    </Button>
                    {writer && (
                      <>
                        <Button size="sm" variant="secondary" onClick={() => setToggling(c)}>
                          {c.private ? 'Make public' : 'Make private'}
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => setDeleting(c)}>
                          Delete
                        </Button>
                      </>
                    )}
                  </div>
                </Card>
              </li>
            )
          })}
        </ul>
      )}
      {order.error && <Alert>{order.error.message}</Alert>}
      {cover.error && <Alert>{cover.error.message}</Alert>}
      <CoverPickerDialog
        open={coverFor !== null}
        eventId={event.id}
        collectionId={coverFor?.id}
        selectedId={coverFor?.cover_asset_id ?? null}
        title={coverFor ? `Cover for ${coverFor.title}` : 'Choose a cover photo'}
        onClose={() => setCoverFor(null)}
        onSelect={(a) => coverFor && cover.mutate({ c: coverFor, assetId: a.id })}
        onUseAutomatic={() => coverFor && cover.mutate({ c: coverFor, assetId: null })}
      />

      <CollectionDialog
        event={event}
        editing={editing}
        writer={writer}
        onClose={() => setEditing(null)}
        onSaved={() => {
          refresh()
          toast.show(editing?.mode === 'edit' ? 'Collection saved.' : 'Collection created.', 'success')
          setEditing(null)
        }}
      />

      <ConfirmDialog
        open={toggling !== null}
        title={toggling?.private ? 'Make this collection public?' : 'Make this collection private?'}
        confirmLabel={toggling?.private ? 'Make public' : 'Make private'}
        busy={privacy.isPending}
        error={privacy.error?.message}
        onConfirm={() => toggling && privacy.mutate(toggling)}
        onClose={() => setToggling(null)}
      >
        {toggling?.private
          ? `The ${plural(toggling.asset_count, 'photo')} in “${toggling.title}” will show again on event and album links (unless they are also in another private collection).`
          : `The ${plural(toggling?.asset_count ?? 0, 'photo')} in “${toggling?.title}” will disappear from every event and album link straight away. Only a link made for this collection will show them.`}
      </ConfirmDialog>
      <ConfirmDialog
        open={deleting !== null}
        title="Delete this collection?"
        confirmLabel="Delete collection"
        danger
        busy={remove.isPending}
        error={remove.error?.message}
        onConfirm={() => deleting && remove.mutate(deleting)}
        onClose={() => setDeleting(null)}
      >
        <p>
          “{deleting?.title}” is deleted. <strong>Its photos are not deleted.</strong>
        </p>
        {deleting && deleting.link_count > 0 && <p>The {plural(deleting.link_count, 'link')} made for it stop working at once, and guests using them are signed out.</p>}
        {deleting?.private && <p>Photos that were only in this private collection become visible on event and album links again.</p>}
      </ConfirmDialog>
    </div>
  )
}

function CollectionDialog({ event, editing, writer, onClose, onSaved }: { event: EventItem; editing: Editing | null; writer: boolean; onClose: () => void; onSaved: () => void }) {
  return (
    <Dialog open={editing !== null} onClose={onClose} title={editing?.mode === 'edit' ? 'Edit collection' : 'New collection'} size="md">
      {editing && <CollectionForm key={editing.mode === 'edit' ? editing.c.id : 'new'} event={event} editing={editing} writer={writer} onClose={onClose} onSaved={onSaved} />}
    </Dialog>
  )
}

// mounted only while open, so every opening starts from the collection's current values
function CollectionForm({ event, editing, writer, onClose, onSaved }: { event: EventItem; editing: Editing; writer: boolean; onClose: () => void; onSaved: () => void }) {
  const c = editing.mode === 'edit' ? editing.c : null
  const [title, setTitle] = useState(c?.title ?? '')
  const [description, setDescription] = useState(c?.description ?? '')
  const [kind, setKind] = useState<'manual' | 'tag'>(c?.kind ?? 'manual')
  const [tag, setTag] = useState(c?.tag ?? '')
  const [priv, setPriv] = useState(c?.private ?? false)
  const save = useMutation({
    mutationFn: () =>
      c
        ? collectionsApi.patch(c.id, { title, description: description.trim() || null, ...(c.kind === 'tag' && tag.trim() !== c.tag ? { tag } : {}) })
        : collectionsApi.create(event.id, { title, description: description.trim() || null, kind, tag: kind === 'tag' ? tag : null, private: priv }),
    onSuccess: onSaved,
  })
  const bad = !title.trim() || (kind === 'tag' && !tag.trim())
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        if (!bad) save.mutate()
      }}
    >
      <TextField label="Title" value={title} maxLength={100} onChange={(e) => setTitle(e.target.value)} autoFocus />
      <TextAreaField label="Description (optional)" value={description} maxLength={300} rows={3} hint="Guests see it on the collection page." onChange={(e) => setDescription(e.target.value)} />
      {!c && (
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">How photos get in</legend>
          {(
            [
              ['manual', 'Hand-picked', 'You add photos yourself from the Photo Drive.'],
              ['tag', 'By tag', 'Every photo carrying a tag is in it. Guests never see the tag itself.'],
            ] as const
          ).map(([k, label, blurb]) => (
            <label key={k} className="flex items-start gap-3 rounded-lg border border-line p-3 has-[:checked]:border-brand-600 has-[:checked]:bg-brand-50">
              <input type="radio" name="kind" className="mt-1 accent-brand-600" checked={kind === k} onChange={() => setKind(k)} />
              <span>
                <span className="block font-medium">{label}</span>
                <span className="text-sm text-muted">{blurb}</span>
              </span>
            </label>
          ))}
        </fieldset>
      )}
      {kind === 'tag' && (!c || c.kind === 'tag') && (
        <TextField
          label="Tag"
          value={tag}
          maxLength={30}
          onChange={(e) => setTag(e.target.value)}
          hint={c && writer ? 'Changing the tag changes which photos are in the collection.' : 'Letters, numbers and spaces. Photos tagged this are in the collection.'}
          disabled={!!c && !writer}
        />
      )}
      {!c && writer && (
        <CheckField
          label="Private collection"
          hint="Its photos are hidden from every link except one made for this collection."
          checked={priv}
          onChange={(e) => setPriv(e.target.checked)}
        />
      )}
      {save.error && <Alert>{save.error.message}</Alert>}
      <div className="flex justify-end gap-2 pt-1">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" loading={save.isPending} disabled={bad}>
          {c ? 'Save' : 'Create collection'}
        </Button>
      </div>
    </form>
  )
}
