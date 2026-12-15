import type { QueryClient } from '@tanstack/react-query'
import { createDirectUploader } from './directUpload'
import { UploadManager, xhrSender } from './uploadManager'

/**
 * One upload queue per event, kept for the lifetime of the page (not of a screen): moving between the
 * Photo Drive, Processing or Trash - or to another event - never stops or forgets a running upload.
 * A browser cannot keep a file after a full reload; that case is handled by the "interrupted" notice.
 */
const managers = new Map<string, UploadManager>()

export function managerFor(eventId: string, qc: QueryClient): UploadManager {
  let m = managers.get(eventId)
  if (!m) {
    const direct = createDirectUploader(eventId, { fallback: xhrSender(eventId) })
    m = new UploadManager({
      send: direct.send,
      cancel: direct.cancel,
      onFinished: () => {
        for (const key of [
          ['account-usage'],
          ['assets', eventId],
          ['albums', eventId],
          ['drive-tree', eventId],
          ['drive-summary', eventId],
          ['event', eventId],
          ['processing', eventId],
          ['upload-sessions', eventId],
        ])
          qc.invalidateQueries({ queryKey: key })
      },
    })
    managers.set(eventId, m)
  }
  return m
}

/** Uploads running in events other than `eventId` (the center mentions them so nothing is forgotten). */
export function busyElsewhere(eventId: string): number {
  let n = 0
  for (const [id, m] of managers) if (id !== eventId) n += m.getSnapshot().filter((i) => ['queued', 'uploading', 'verifying'].includes(i.status)).length
  return n
}

export const anyBusy = () => [...managers.values()].some((m) => m.busy)

/** Test helper: forget every queue. */
export function resetUploadRegistry() {
  managers.clear()
}
