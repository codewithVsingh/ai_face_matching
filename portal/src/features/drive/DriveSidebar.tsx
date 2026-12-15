import { useState } from 'react'
import type { DragEvent } from 'react'
import { Link } from 'react-router'
import type { Album, DriveSummary, DriveTree, Folder } from '../../api/types'
import { Icon } from '../../components/ui'
import type { IconName } from '../../components/ui'
import { cn } from '../../lib/format'
import { ContextMenu } from './ContextMenu'
import type { MenuEntry } from './ContextMenu'
import type { DriveState, Library } from './driveModel'

type Collection = { kind: 'album'; album: Album } | { kind: 'folder'; folder: Folder }

export type SidebarActions = {
  onLibrary: (l: Library) => void
  onOpen: (albumId: string, folderId: string) => void
  onNewAlbum: () => void
  onNewFolder: (albumId: string, parentId: string | null) => void
  onRename: (c: Collection) => void
  onDelete: (c: Collection) => void
  onMoveAlbum: (id: string, dir: -1 | 1) => void
  onClearCover: (c: Collection) => void
  onDropPhotos: (albumId: string | null, folderId: string | null, ids: string[]) => void
}
export type { Collection }

const LIBS: { key: Library; label: string; icon: IconName; count: (s: DriveSummary) => number | null }[] = [
  { key: 'all', label: 'All photos', icon: 'photo', count: (s) => s.all },
  { key: 'recent', label: 'Recent uploads', icon: 'clock', count: (s) => s.recent },
  { key: 'favorites', label: 'Favorites', icon: 'star', count: (s) => s.favorites },
  { key: 'processing', label: 'Processing', icon: 'activity', count: (s) => s.processing },
  { key: 'failed', label: 'Failed uploads', icon: 'alert', count: (s) => s.failed + s.quarantined },
  { key: 'highlights', label: 'Highlights', icon: 'brand', count: (s) => s.highlights ?? 0 },
  { key: 'hidden', label: 'Hidden', icon: 'eyeoff', count: (s) => s.hidden },
  { key: 'unfiled', label: 'Not in an album', icon: 'folder', count: (s) => s.unfiled },
]

export const PHOTO_DRAG = 'application/x-eventlens-photos'

/** The drive's left column: library views, then albums with their folders (collapsible, with counts). */
export function DriveSidebar({
  tree,
  summary,
  state,
  canEdit,
  actions,
  trashHref,
  trashCount,
}: {
  tree?: DriveTree
  summary?: DriveSummary
  state: DriveState
  canEdit: boolean
  actions: SidebarActions
  trashHref?: string
  trashCount?: number | null
}) {
  const [open, setOpen] = useState<Set<string>>(new Set())
  const [menu, setMenu] = useState<{ x: number; y: number; items: MenuEntry[]; label: string } | null>(null)
  const [over, setOver] = useState<string | null>(null)
  const inCollection = !!(state.album || state.folder)

  const toggle = (id: string) =>
    setOpen((s) => {
      const n = new Set(s)
      if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })

  const drop = (e: DragEvent, albumId: string | null, folderId: string | null) => {
    e.preventDefault()
    setOver(null)
    const raw = e.dataTransfer.getData(PHOTO_DRAG)
    if (!raw || !canEdit) return
    try {
      const ids = JSON.parse(raw) as string[]
      if (Array.isArray(ids) && ids.length) actions.onDropPhotos(albumId, folderId, ids)
    } catch {
      /* not ours */
    }
  }
  const dropProps = (key: string, albumId: string | null, folderId: string | null) => ({
    onDragOver: (e: DragEvent) => {
      if (canEdit && e.dataTransfer.types.includes(PHOTO_DRAG)) {
        e.preventDefault()
        setOver(key)
      }
    },
    onDragLeave: () => setOver((o) => (o === key ? null : o)),
    onDrop: (e: DragEvent) => drop(e, albumId, folderId),
  })

  const show = (e: { clientX: number; clientY: number; preventDefault: () => void }, label: string, items: MenuEntry[]) => {
    if (!canEdit) return
    e.preventDefault()
    setMenu({ x: e.clientX, y: e.clientY, items, label })
  }

  const albumItems = (a: Album, i: number, n: number): MenuEntry[] => [
    { label: 'New folder', onSelect: () => actions.onNewFolder(a.id, null) },
    { label: 'Rename', onSelect: () => actions.onRename({ kind: 'album', album: a }) },
    ...(a.cover_is_custom ? [{ label: 'Use automatic cover', onSelect: () => actions.onClearCover({ kind: 'album', album: a }) }] : []),
    { label: 'Move up', onSelect: () => actions.onMoveAlbum(a.id, -1), disabled: i === 0, separatorBefore: true },
    { label: 'Move down', onSelect: () => actions.onMoveAlbum(a.id, 1), disabled: i === n - 1 },
    { label: 'Delete album…', onSelect: () => actions.onDelete({ kind: 'album', album: a }), danger: true, separatorBefore: true },
  ]
  const folderItems = (f: Folder): MenuEntry[] => [
    { label: 'New subfolder', onSelect: () => actions.onNewFolder(f.album_id, f.id) },
    { label: 'Rename', onSelect: () => actions.onRename({ kind: 'folder', folder: f }) },
    ...(f.cover_is_custom ? [{ label: 'Use automatic cover', onSelect: () => actions.onClearCover({ kind: 'folder', folder: f }) }] : []),
    { label: 'Delete folder…', onSelect: () => actions.onDelete({ kind: 'folder', folder: f }), danger: true, separatorBefore: true },
  ]

  const renderFolders = (albumId: string, parent: string | null, depth: number) => {
    const kids = (tree?.folders ?? [])
      .filter((f) => f.album_id === albumId && (f.parent_id ?? null) === parent)
      .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' }))
    return kids.map((f) => {
      const hasKids = (tree?.folders ?? []).some((x) => x.parent_id === f.id)
      const expanded = open.has(f.id) || isAncestor(tree, f.id, state.folder)
      return (
        <li key={f.id}>
          <div
            className={cn('drive-row', state.folder === f.id && 'is-active', over === f.id && 'is-over')}
            style={{ paddingLeft: 8 + depth * 14 }}
            onContextMenu={(e) => show(e, `${f.name} actions`, folderItems(f))}
            {...dropProps(f.id, albumId, f.id)}
          >
            {hasKids ? (
              <button type="button" aria-label={`${expanded ? 'Collapse' : 'Expand'} ${f.name}`} aria-expanded={expanded} onClick={() => toggle(f.id)} className="drive-twist">
                <Icon name="chevron" className={cn('size-3.5', !expanded && '-rotate-90')} />
              </button>
            ) : (
              <span className="drive-twist" />
            )}
            <button type="button" className="drive-link" onClick={() => actions.onOpen(albumId, f.id)} aria-current={state.folder === f.id ? 'page' : undefined}>
              <Icon name="folder" className="size-4 shrink-0" />
              <span className="truncate">{f.name}</span>
              <span className="drive-count">{f.asset_count ?? 0}</span>
            </button>
            {canEdit && <RowMenu label={`${f.name} actions`} onOpen={(x, y) => setMenu({ x, y, items: folderItems(f), label: `${f.name} actions` })} />}
          </div>
          {hasKids && expanded && <ul>{renderFolders(albumId, f.id, depth + 1)}</ul>}
        </li>
      )
    })
  }

  return (
    <nav aria-label="Photo Drive library" className="drive-sidebar">
      <ul className="space-y-0.5">
        {LIBS.map((l) => {
          const n = summary ? l.count(summary) : null
          const active = state.library === l.key && !inCollection
          return (
            <li key={l.key}>
              <div className={cn('drive-row', active && 'is-active')}>
                <span className="drive-twist" />
                <button type="button" className="drive-link" onClick={() => actions.onLibrary(l.key)} aria-current={active ? 'page' : undefined}>
                  <Icon name={l.icon} className="size-4 shrink-0" />
                  <span className="truncate">{l.label}</span>
                  {n !== null && <span className="drive-count">{n}</span>}
                </button>
              </div>
            </li>
          )
        })}
        {trashHref && (
          <li>
            <div className="drive-row">
              <span className="drive-twist" />
              <Link className="drive-link" to={trashHref}>
                <Icon name="trash" className="size-4 shrink-0" />
                <span className="truncate">Trash</span>
                {!!trashCount && <span className="drive-count">{trashCount}</span>}
              </Link>
            </div>
          </li>
        )}
      </ul>

      <div className="mb-1 mt-5 flex items-center justify-between px-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-muted">Albums</h2>
        {canEdit && (
          <button type="button" onClick={actions.onNewAlbum} aria-label="New album" className="grid size-7 place-items-center rounded-md hover:bg-ink/5">
            <Icon name="plus" className="size-4" />
          </button>
        )}
      </div>
      {tree && tree.albums.length === 0 && <p className="px-2 text-sm text-muted">No albums yet.{canEdit ? ' Use + to add one, or upload a folder.' : ''}</p>}
      <ul className="space-y-0.5">
        {tree?.albums.map((a, i) => {
          const hasKids = tree.folders.some((f) => f.album_id === a.id)
          const expanded = open.has(a.id) || state.album === a.id || tree.folders.some((f) => f.id === state.folder && f.album_id === a.id)
          const active = state.album === a.id && !state.folder
          return (
            <li key={a.id}>
              <div
                className={cn('drive-row', active && 'is-active', over === a.id && 'is-over')}
                onContextMenu={(e) => show(e, `${a.title} actions`, albumItems(a, i, tree.albums.length))}
                {...dropProps(a.id, a.id, null)}
              >
                {hasKids ? (
                  <button type="button" aria-label={`${expanded ? 'Collapse' : 'Expand'} ${a.title}`} aria-expanded={expanded} onClick={() => toggle(a.id)} className="drive-twist">
                    <Icon name="chevron" className={cn('size-3.5', !expanded && '-rotate-90')} />
                  </button>
                ) : (
                  <span className="drive-twist" />
                )}
                <button type="button" className="drive-link" onClick={() => actions.onOpen(a.id, '')} aria-current={active ? 'page' : undefined}>
                  {a.cover_url ? <img src={a.cover_url} alt="" className="size-5 shrink-0 rounded object-cover" /> : <Icon name="folder" className="size-4 shrink-0" />}
                  <span className="truncate">{a.title}</span>
                  <span className="drive-count">{a.asset_count}</span>
                </button>
                {canEdit && <RowMenu label={`${a.title} actions`} onOpen={(x, y) => setMenu({ x, y, items: albumItems(a, i, tree.albums.length), label: `${a.title} actions` })} />}
              </div>
              {hasKids && expanded && <ul>{renderFolders(a.id, null, 1)}</ul>}
            </li>
          )
        })}
      </ul>
      {menu && <ContextMenu at={menu} items={menu.items} label={menu.label} onClose={() => setMenu(null)} />}
    </nav>
  )
}

function RowMenu({ label, onOpen }: { label: string; onOpen: (x: number, y: number) => void }) {
  return (
    <button
      type="button"
      aria-label={label}
      aria-haspopup="menu"
      className="drive-more"
      onClick={(e) => {
        const r = e.currentTarget.getBoundingClientRect()
        onOpen(r.left, r.bottom)
      }}
    >
      <Icon name="more" className="size-4" />
    </button>
  )
}

function isAncestor(tree: DriveTree | undefined, ancestor: string, folder: string): boolean {
  if (!tree || !folder) return false
  const byId = new Map(tree.folders.map((f) => [f.id, f]))
  for (let f = byId.get(folder); f; f = f.parent_id ? byId.get(f.parent_id) : undefined) if (f.parent_id === ancestor) return true
  return false
}
