import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useEffect, useMemo, useState, useSyncExternalStore } from 'react'
import type { ReactNode } from 'react'
import { albums as albumsApi, assets as assetsApi, uploadSessions } from '../../api/photographer'
import type { DriveTree } from '../../api/types'
import { looksLikePhoto } from './uploadManager'
import type { Target, UploadItem, UploadManager } from './uploadManager'
import { anyBusy, managerFor } from './uploadRegistry'

export type AddResult = { added: number; skipped: number; notPhotos: number }

type Ctx = {
  eventId: string
  manager: UploadManager
  items: UploadItem[]
  /** photos the server still holds an unfinished upload for (after a reload they must be chosen again) */
  interrupted: { id: string; filename: string }[]
  discardInterrupted: () => Promise<void>
  /** add loose files to a destination */
  addFiles: (files: File[], target: Target, label: string) => AddResult
  /** add a picked folder: its sub-folders are kept; with no album chosen, the folder's own name becomes the album */
  addFolder: (files: File[], target: Target, label: string, tree?: DriveTree) => Promise<AddResult>
}

const UploadCtx = createContext<Ctx | null>(null)
export const useUploads = () => {
  const c = useContext(UploadCtx)
  if (!c) throw new Error('useUploads needs an UploadProvider')
  return c
}
/** Same, but null outside an event (so shared components can be used anywhere). */
export const useMaybeUploads = () => useContext(UploadCtx)

export function UploadProvider({ eventId, children }: { eventId: string; children: ReactNode }) {
  const qc = useQueryClient()
  const manager = useMemo(() => managerFor(eventId, qc), [eventId, qc])
  const items = useSyncExternalStore(manager.subscribe, manager.getSnapshot)

  // closing the tab while photos are going up loses them: ask first (every event's queue counts)
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (anyBusy()) e.preventDefault()
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [])

  const sessions = useQuery({
    queryKey: ['upload-sessions', eventId],
    queryFn: () => uploadSessions.active(eventId),
    staleTime: 0,
    retry: false,
  })
  const known = new Set(items.map((i) => i.sessionId).filter(Boolean))
  const interrupted = manager.busy ? [] : (sessions.data ?? []).filter((s) => !known.has(s.id)).map((s) => ({ id: s.id, filename: s.filename }))

  // after an upload: follow each photo until the server has prepared it (or failed to)
  const pendingKey = items.filter((i) => i.processing === 'pending' && i.assetId).map((i) => i.assetId!).join(',')
  useEffect(() => {
    if (!pendingKey) return
    const ids = pendingKey.split(',').slice(0, 25)
    const timer = setInterval(() => {
      for (const id of ids) {
        assetsApi
          .get(id)
          .then((a) => {
            if (a.status === 'ready') manager.setProcessing(id, 'ready')
            else if (a.status === 'quarantined') manager.setProcessing(id, 'quarantined')
            else if (a.status === 'failed') manager.setProcessing(id, 'failed')
          })
          .catch(() => undefined)
      }
    }, 3000)
    return () => clearInterval(timer)
  }, [pendingKey, manager])

  const addFiles = useCallback(
    (files: File[], target: Target, label: string): AddResult => {
      const r = manager.add(files, target, { label })
      return { ...r, notPhotos: 0 }
    },
    [manager],
  )

  const addFolder = useCallback(
    async (all: File[], target: Target, label: string, tree?: DriveTree): Promise<AddResult> => {
      const photos = all.filter(looksLikePhoto)
      const notPhotos = all.length - photos.length
      if (photos.length === 0) return { added: 0, skipped: 0, notPhotos }
      let dest = target
      let destLabel = label
      let stripRoot = false
      if (!target.albumId) {
        // folders live inside albums, so the picked folder's own name becomes the album (reusing one of that name)
        const rootName = (photos[0] as File & { webkitRelativePath?: string }).webkitRelativePath?.split('/')[0]
        if (rootName) {
          const existing = tree?.albums.find((a) => a.title.toLowerCase() === rootName.toLowerCase())
          const album = existing ?? (await albumsApi.create(eventId, rootName).catch(async () => (await albumsApi.list(eventId)).find((a) => a.title.toLowerCase() === rootName.toLowerCase())))
          if (album) {
            dest = { albumId: album.id, folderId: null }
            destLabel = album.title
            stripRoot = true
            qc.invalidateQueries({ queryKey: ['drive-tree', eventId] })
            qc.invalidateQueries({ queryKey: ['albums', eventId] })
          }
        }
      }
      const r = manager.add(photos, dest, { label: destLabel, stripRoot })
      return { ...r, notPhotos }
    },
    [manager, eventId, qc],
  )

  const discardInterrupted = useCallback(async () => {
    await Promise.allSettled(interrupted.map((s) => uploadSessions.cancel(s.id)))
    qc.invalidateQueries({ queryKey: ['upload-sessions', eventId] })
    qc.invalidateQueries({ queryKey: ['account-usage'] })
  }, [interrupted, qc, eventId])

  const value = useMemo(
    () => ({ eventId, manager, items, interrupted, discardInterrupted, addFiles, addFolder }),
    [eventId, manager, items, interrupted, discardInterrupted, addFiles, addFolder],
  )
  return <UploadCtx.Provider value={value}>{children}</UploadCtx.Provider>
}

/** Upload speed and time left, from bytes actually sent in the last few seconds. */
export function useUploadStats(items: UploadItem[]) {
  const [samples, setSamples] = useState<{ t: number; bytes: number }[]>([])
  const total = items.filter((i) => !['canceled', 'duplicate'].includes(i.status) && !(i.status === 'error' && i.permanent)).reduce((n, i) => n + i.size, 0)
  const sent = items.reduce((n, i) => n + (['done', 'verifying'].includes(i.status) ? i.size : i.status === 'uploading' || i.status === 'paused' ? i.size * i.progress : 0), 0)
  const active = items.some((i) => i.status === 'uploading' || i.status === 'verifying')
  useEffect(() => {
    if (!active) {
      setSamples([])
      return
    }
    const timer = setInterval(() => setSamples((s) => [...s.filter((x) => Date.now() - x.t < 8000), { t: Date.now(), bytes: sent }]), 1000)
    return () => clearInterval(timer)
  }, [active, sent])
  const first = samples[0]
  const last = samples.at(-1)
  const bps = first && last && last.t > first.t ? Math.max(0, (last.bytes - first.bytes) / ((last.t - first.t) / 1000)) : 0
  const etaSeconds = bps > 1024 ? Math.round((total - sent) / bps) : null
  return { total, sent, bps, etaSeconds }
}
