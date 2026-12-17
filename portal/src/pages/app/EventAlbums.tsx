import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useOutletContext } from 'react-router'
import { albums as albumsApi } from '../../api/photographer'
import type { Album, EventItem, GrantCreated } from '../../api/types'
import {
  Alert,
  Button,
  Card,
  ConfirmDialog,
  Dialog,
  EmptyState,
  Icon,
  PageSpinner,
  PromptDialog,
  useToast,
} from '../../components/ui'
import { CoverFramingBox } from '../../features/gallery/CoverFramingBox'
import { CoverPickerDialog } from '../../features/gallery/CoverPickerDialog'
import { LinkReadyDialog, NewLinkDialog } from '../../features/sharing/ShareLinkDialogs'
import { can } from '../../lib/events'
import { buildTree } from '../../lib/folders'
import type { FolderNode } from '../../lib/folders'
import { useAlbums, useFolders } from './queries'

type Dlg =
  | { kind: 'new-album' }
  | { kind: 'rename-album'; album: Album }
  | { kind: 'cover-album'; album: Album }
  | { kind: 'delete-album'; album: Album }
  | { kind: 'new-folder'; album: Album; parent: FolderNode | null }
  | { kind: 'rename-folder'; album: Album; folder: FolderNode }
  | { kind: 'delete-folder'; album: Album; folder: FolderNode }

function FolderList({
  nodes,
  onAdd,
  onRename,
  onDelete,
}: {
  nodes: FolderNode[]
  onAdd: (f: FolderNode) => void
  onRename: (f: FolderNode) => void
  onDelete: (f: FolderNode) => void
}) {
  return (
    <ul className="ml-4 border-l border-line pl-3">
      {nodes.map((f) => (
        <li key={f.id} className="py-1">
          <div className="group flex flex-wrap items-center gap-1">
            <span className="mr-2 text-[15px]" aria-label={`Folder ${f.name}`}>
              📁 {f.name}
            </span>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => onAdd(f)}
              aria-label={`Add a subfolder inside ${f.name}`}
            >
              + Subfolder
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => onRename(f)}
              aria-label={`Rename folder ${f.name}`}
            >
              Rename
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => onDelete(f)}
              aria-label={`Delete folder ${f.name}`}
            >
              Delete
            </Button>
          </div>
          {f.children.length > 0 && (
            <FolderList nodes={f.children} onAdd={onAdd} onRename={onRename} onDelete={onDelete} />
          )}
        </li>
      ))}
    </ul>
  )
}

function AlbumCard({
  album,
  setDlg,
  disabled,
  canWrite,
  canShare,
  onShare,
}: {
  album: Album
  setDlg: (d: Dlg) => void
  disabled: boolean
  canWrite: boolean
  canShare: boolean
  onShare: () => void
}) {
  const folders = useFolders(album.id)
  const tree = buildTree(folders.data ?? [])
  return (
    <Card className="album-card">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          {album.cover_url ? (
            <img
              src={album.cover_url}
              alt=""
              style={{ objectPosition: `${album.cover_x ?? 50}% ${album.cover_y ?? 50}%` }}
              className="mb-2 size-14 rounded-xl object-cover"
            />
          ) : (
            <span className="album-mark">
              <Icon name="folder" />
            </span>
          )}
          <h2 className="font-display text-xl font-semibold">{album.title}</h2>
          <p className="text-sm text-muted">
            {album.asset_count} photo{album.asset_count === 1 ? '' : 's'} ·{' '}
            <Link to={`../photos?album=${album.id}`} className="text-brand-700 underline">
              Open in the Photo Drive
            </Link>
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {canShare && (
            <Button size="sm" disabled={disabled} onClick={onShare} icon={<Icon name="qr" />}>
              Share &amp; QR code
            </Button>
          )}
          {canWrite && (
            <Button
              size="sm"
              variant="secondary"
              disabled={disabled || album.asset_count === 0}
              onClick={() => setDlg({ kind: 'cover-album', album })}
            >
              Cover photo
            </Button>
          )}
          <Button
            size="sm"
            variant="secondary"
            disabled={disabled || !canWrite}
            onClick={() => setDlg({ kind: 'new-folder', album, parent: null })}
          >
            New folder
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={disabled || !canWrite}
            onClick={() => setDlg({ kind: 'rename-album', album })}
          >
            Rename
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={disabled || !canWrite}
            onClick={() => setDlg({ kind: 'delete-album', album })}
          >
            Delete
          </Button>
        </div>
      </div>
      {folders.isPending ? (
        <p className="mt-3 text-sm text-muted">Loading folders…</p>
      ) : tree.length === 0 ? (
        <p className="mt-3 text-sm text-muted">
          No folders yet. Folders are optional - use them to split an album (e.g. “Rings”, “Dance floor”).
        </p>
      ) : (
        <div className="mt-3">
          <FolderList
            nodes={tree}
            onAdd={(parent) => setDlg({ kind: 'new-folder', album, parent })}
            onRename={(folder) => setDlg({ kind: 'rename-folder', album, folder })}
            onDelete={(folder) => setDlg({ kind: 'delete-folder', album, folder })}
          />
        </div>
      )}
    </Card>
  )
}

export default function EventAlbums() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()
  const albums = useAlbums(event.id)
  const canWrite = can(event, 'albums.write')
  const canShare = can(event, 'links.create')
  const [dlg, setDlg] = useState<Dlg | null>(null)
  const [sharingAlbum, setSharingAlbum] = useState<Album | null>(null)
  const [created, setCreated] = useState<GrantCreated | null>(null)
  const close = () => setDlg(null)

  const run = useMutation({
    mutationFn: async (action: () => Promise<unknown>) => action(),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['albums', event.id] })
      qc.invalidateQueries({ queryKey: ['folders'] })
      qc.invalidateQueries({ queryKey: ['drive-tree', event.id] })
      qc.invalidateQueries({ queryKey: ['drive-summary', event.id] })
      qc.invalidateQueries({ queryKey: ['assets', event.id] })
      close()
    },
  })
  const exec = (action: () => Promise<unknown>, ok: string) =>
    run.mutate(action, { onSuccess: () => toast.show(ok, 'success') })
  const err = run.error?.message ?? null

  return (
    <div>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-xl text-[15px] text-muted">
          Albums group photos (ceremony, party…). A share link can be limited to one album. Folders inside an
          album are optional.
        </p>
        <Button disabled={event.state !== 'active' || !canWrite} onClick={() => setDlg({ kind: 'new-album' })}>
          New album
        </Button>
      </div>
      {albums.isPending && <PageSpinner />}
      {albums.error && <Alert>{albums.error.message}</Alert>}
      {albums.data?.length === 0 && (
        <EmptyState title="No albums yet">
          Photos can live without albums. Create one when you want to group or separately share them.
        </EmptyState>
      )}
      <div className="grid gap-4">
        {albums.data?.map((a) => (
          <AlbumCard
            key={a.id}
            album={a}
            setDlg={setDlg}
            disabled={event.state !== 'active'}
            canWrite={canWrite}
            canShare={canShare}
            onShare={() => setSharingAlbum(a)}
          />
        ))}
      </div>

      <div className="album-sharing-guide">
        <Icon name="qr" />
        <div>
          <h2>One album. Its own invitation.</h2>
          <p>
            Use Share &amp; QR code on an album to create a link limited to its photos. Choose a password,
            expiry and download permissions before generating the QR code. Save the link and QR when they
            appear; secret links are shown only once.
          </p>
        </div>
      </div>
      <NewLinkDialog
        event={event}
        initialAlbumId={sharingAlbum?.id}
        open={sharingAlbum !== null}
        onClose={() => setSharingAlbum(null)}
        onCreated={(g) => {
          setSharingAlbum(null)
          setCreated(g)
        }}
      />
      <LinkReadyDialog created={created} event={event} onClose={() => setCreated(null)} />
      <PromptDialog
        open={dlg?.kind === 'new-album'}
        title="New album"
        label="Album name"
        confirmLabel="Create album"
        busy={run.isPending}
        error={err}
        onClose={close}
        onSubmit={(v) => exec(() => albumsApi.create(event.id, v), 'Album created.')}
      />
      <PromptDialog
        open={dlg?.kind === 'rename-album'}
        title="Rename album"
        label="Album name"
        initial={dlg?.kind === 'rename-album' ? dlg.album.title : ''}
        busy={run.isPending}
        error={err}
        onClose={close}
        onSubmit={(v) =>
          dlg?.kind === 'rename-album' && exec(() => albumsApi.rename(dlg.album.id, v), 'Album renamed.')
        }
      />
      <PromptDialog
        open={dlg?.kind === 'new-folder'}
        title={dlg?.kind === 'new-folder' && dlg.parent ? `New folder in “${dlg.parent.name}”` : 'New folder'}
        label="Folder name"
        confirmLabel="Create folder"
        busy={run.isPending}
        error={err}
        onClose={close}
        onSubmit={(v) =>
          dlg?.kind === 'new-folder' &&
          exec(() => albumsApi.createFolder(dlg.album.id, v, dlg.parent?.id ?? null), 'Folder created.')
        }
      />
      <PromptDialog
        open={dlg?.kind === 'rename-folder'}
        title="Rename folder"
        label="Folder name"
        initial={dlg?.kind === 'rename-folder' ? dlg.folder.name : ''}
        busy={run.isPending}
        error={err}
        onClose={close}
        onSubmit={(v) =>
          dlg?.kind === 'rename-folder' &&
          exec(() => albumsApi.patchFolder(dlg.folder.id, { name: v }), 'Folder renamed.')
        }
      />
      <ConfirmDialog
        open={dlg?.kind === 'delete-album'}
        title="Delete this album?"
        confirmLabel="Delete album"
        danger
        busy={run.isPending}
        error={err}
        onClose={close}
        onConfirm={() =>
          dlg?.kind === 'delete-album' && exec(() => albumsApi.remove(dlg.album.id), 'Album deleted.')
        }
      >
        <p>
          “{dlg?.kind === 'delete-album' ? dlg.album.title : ''}” and its folders are removed. The photos are{' '}
          <strong>not</strong> deleted - they become unfiled. Links limited to this album stop showing
          anything.
        </p>
      </ConfirmDialog>
      <ConfirmDialog
        open={dlg?.kind === 'delete-folder'}
        title="Delete this folder?"
        confirmLabel="Delete folder"
        danger
        busy={run.isPending}
        error={err}
        onClose={close}
        onConfirm={() =>
          dlg?.kind === 'delete-folder' &&
          exec(() => albumsApi.removeFolder(dlg.folder.id), 'Folder deleted.')
        }
      >
        <p>
          “{dlg?.kind === 'delete-folder' ? dlg.folder.name : ''}” and any folders inside it are removed. The
          photos stay in the album, unfiled.
        </p>
      </ConfirmDialog>
      <AlbumCoverDialog
        eventId={event.id}
        album={dlg?.kind === 'cover-album' ? dlg.album : null}
        busy={run.isPending}
        error={err}
        onClose={close}
        onSave={(albumId, assetId, pos) =>
          exec(
            () => albumsApi.setCover(albumId, assetId, assetId ? pos : undefined),
            assetId ? 'Album cover updated.' : 'Album cover reset to automatic.',
          )
        }
      />
    </div>
  )
}

function AlbumCoverDialog({
  eventId,
  album,
  busy,
  error,
  onClose,
  onSave,
}: {
  eventId: string
  album: Album | null
  busy: boolean
  error: string | null
  onClose: () => void
  onSave: (albumId: string, assetId: string | null, pos: { cover_x: number; cover_y: number }) => void
}) {
  const [assetId, setAssetId] = useState<string | null>(null)
  const [isAutomatic, setIsAutomatic] = useState(true)
  const [x, setX] = useState(50)
  const [y, setY] = useState(50)
  const [picking, setPicking] = useState(false)

  useEffect(() => {
    if (!album) return
    setIsAutomatic(!album.cover_is_custom)
    setAssetId(album.cover_asset_id ?? null)
    setX(album.cover_x ?? 50)
    setY(album.cover_y ?? 50)
  }, [album])

  const previewSrc = assetId ? `/api/assets/${assetId}/preview` : null

  return (
    <>
      <Dialog
        open={album !== null}
        onClose={onClose}
        title={album ? `Cover photo — ${album.title}` : 'Cover photo'}
        size="md"
        footer={
          <>
            <Button variant="ghost" onClick={onClose} disabled={busy}>
              Cancel
            </Button>
            <Button
              loading={busy}
              disabled={!album}
              onClick={() => album && onSave(album.id, isAutomatic ? null : assetId, { cover_x: x, cover_y: y })}
            >
              Save cover
            </Button>
          </>
        }
      >
        {album && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm text-muted">
                {isAutomatic
                  ? 'Using automatic cover (first photo in this album).'
                  : 'Custom cover selected from this album.'}
              </p>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="secondary" onClick={() => setPicking(true)}>
                  Choose photo from album…
                </Button>
                {!isAutomatic && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      setIsAutomatic(true)
                      setX(50)
                      setY(50)
                    }}
                  >
                    Use automatic
                  </Button>
                )}
              </div>
            </div>

            <CoverFramingBox
              src={previewSrc}
              layout="card"
              x={x}
              y={y}
              onChange={(nx, ny) => {
                setIsAutomatic(false)
                setX(nx)
                setY(ny)
              }}
              titlePreview={album.title}
            />

            {error && <Alert>{error}</Alert>}
          </div>
        )}
      </Dialog>

      {album && (
        <CoverPickerDialog
          open={picking}
          eventId={eventId}
          lockedAlbumId={album.id}
          selectedId={isAutomatic ? null : assetId}
          title={`Choose cover from “${album.title}”`}
          onClose={() => setPicking(false)}
          onSelect={(a) => {
            setIsAutomatic(false)
            setAssetId(a.id)
            setX(50)
            setY(50)
          }}
          onUseAutomatic={() => {
            setIsAutomatic(true)
            setAssetId(album.cover_is_custom ? null : (album.cover_asset_id ?? null))
            setX(50)
            setY(50)
          }}
        />
      )}
    </>
  )
}
