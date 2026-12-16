import { guestCorporate } from '../../api/guest'

/** One photo download with progress and plain error messages (the server decides what is allowed). */
export class DownloadError extends Error {}

function message(status: number): string {
  if (status === 401) return 'Your visit has ended. Open your link again to come back.'
  if (status === 403) return 'Downloads are not allowed for this gallery.'
  if (status === 404) return 'This photo is no longer available.'
  if (status === 429) return 'Too many downloads at once. Please wait a moment and try again.'
  if (status === 503) return 'This photo can’t be prepared for download right now. Try again later.'
  return 'The download didn’t work. Check your connection and try again.'
}

function filenameOf(res: Response, fallback: string): string {
  const m = /filename="?([^";]+)"?/i.exec(res.headers.get('content-disposition') ?? '')
  return m?.[1] ?? fallback
}

/** Fetch the file (same origin, cookie session), report progress 0..1, return it as a Blob. */
export async function fetchPhoto(url: string, onProgress?: (fraction: number | null) => void): Promise<{ blob: Blob; name: string }> {
  let res: Response
  try {
    res = await fetch(url, { credentials: 'same-origin' })
  } catch {
    throw new DownloadError(message(0))
  }
  if (!res.ok) throw new DownloadError(message(res.status))
  const total = Number(res.headers.get('content-length')) || 0
  const type = res.headers.get('content-type') ?? 'image/jpeg'
  const name = filenameOf(res, 'photo.jpg')
  if (!res.body || !total) {
    onProgress?.(null)
    return { blob: await res.blob(), name }
  }
  const reader = res.body.getReader()
  const parts: BlobPart[] = []
  let got = 0
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    parts.push(value)
    got += value.length
    onProgress?.(Math.min(1, got / total))
  }
  return { blob: new Blob(parts, { type }), name }
}

export function saveBlob(blob: Blob, name: string) {
  const href = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = href
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(href), 10_000)
}

export function canShareFiles(): boolean {
  return typeof navigator !== 'undefined' && typeof navigator.share === 'function' && typeof navigator.canShare === 'function'
}

/** Share the photo file through the phone's own share sheet (only where the browser supports it). */
export async function sharePhoto(blob: Blob, name: string, title: string): Promise<'shared' | 'cancelled' | 'unsupported'> {
  const file = new File([blob], name, { type: blob.type || 'image/jpeg' })
  if (!canShareFiles() || !navigator.canShare({ files: [file] })) return 'unsupported'
  try {
    await navigator.share({ files: [file], title })
    void guestCorporate.shared().catch(() => undefined) // counts one share; never blocks or reports
    return 'shared'
  } catch (e) {
    return e instanceof DOMException && e.name === 'AbortError' ? 'cancelled' : 'unsupported'
  }
}
