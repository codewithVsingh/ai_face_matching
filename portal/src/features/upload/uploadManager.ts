/**
 * Multi-file upload queue: a few files in flight at once, per-file progress, automatic retry for
 * network/server hiccups, pause / resume / cancel, clear messages for files the server refuses.
 *
 * Framework-free on purpose: the network call is injected (`send`), so the logic is unit-tested
 * without a browser. The real sender (features/upload/directUpload.ts) sends the bytes straight to
 * private storage with short-lived signed URLs and falls back to the classic multipart POST when the
 * server has no direct-upload storage.
 */

export const ACCEPTED_TYPES = ['image/jpeg', 'image/png', 'image/webp']
export const MAX_FILE_BYTES = 100 * 1024 * 1024 // mirrors the server's AFM_MAX_UPLOAD_BYTES default

export type UploadStatus =
  | 'queued'
  | 'uploading'
  | 'paused'
  | 'verifying' // bytes are in staging; the server is checking and committing them
  | 'done'
  | 'duplicate'
  | 'error'
  | 'canceled'

export type UploadItem = {
  id: number
  file: File
  name: string
  size: number
  status: UploadStatus
  progress: number // 0..1
  attempts: number
  error?: string
  /** true when retrying cannot help (unsupported type, too large, event archived, ...) */
  permanent?: boolean
  assetId?: string
  /** the server-side upload session (an opaque id; never a signed URL) once one exists */
  sessionId?: string
  /** folder path inside a folder import, e.g. "Day 1/Stage/IMG_1.jpg" */
  relativePath?: string
  /** what happens to the photo after the upload: pending → ready / failed (filled in by the panel) */
  processing?: 'pending' | 'ready' | 'failed' | 'quarantined'
  /** where the photo is going, as the person saw it when they added it ("Haldi / Stage") */
  destination?: string
}

export type Target = { albumId?: string | null; folderId?: string | null }
export type AddOptions = {
  /** shown in the upload center next to every file */
  label?: string
  /** a folder pick whose top folder became the album: do not create it a second time as a folder */
  stripRoot?: boolean
}
export type SendResult = { status: number; body: unknown }

/** Extra context for senders that can use it (the direct uploader). Plain senders ignore it. */
export type SendContext = {
  signal?: AbortSignal
  relativePath?: string
  onSession?: (sessionId: string) => void
  onStage?: (stage: 'sending' | 'verifying') => void
}
export type SendFn = (
  file: File,
  target: Target,
  onProgress: (fraction: number) => void,
  ctx?: SendContext,
) => Promise<SendResult>

type Options = {
  send: SendFn
  /** best-effort: tell the server to drop an unfinished upload session */
  cancel?: (sessionId: string) => Promise<void>
  concurrency?: number
  maxRetries?: number
  /** wait before retry n (1-based); injectable so tests do not sleep */
  sleep?: (ms: number) => Promise<void>
  onFinished?: (item: UploadItem) => void
}

type Control = { abort: AbortController; intent: 'pause' | 'cancel' | null }

const extType = (name: string): string | null => {
  const ext = name.split('.').pop()?.toLowerCase()
  if (ext === 'jpg' || ext === 'jpeg') return 'image/jpeg'
  if (ext === 'png') return 'image/png'
  if (ext === 'webp') return 'image/webp'
  return null
}

/** The content type to declare to the server: what the browser says, else what the extension implies. */
export const declaredType = (file: File): string => file.type || extType(file.name) || 'application/octet-stream'

/** The user-facing reason a file cannot even be tried, or null if it looks fine. */
export function precheck(file: File): string | null {
  const type = file.type || extType(file.name)
  if (!type || !ACCEPTED_TYPES.includes(type)) return 'Only JPEG, PNG and WebP photos are supported.'
  if (file.size === 0) return 'The file is empty.'
  if (file.size > MAX_FILE_BYTES) return 'The file is larger than 100 MB.'
  return null
}

const PHOTO_EXTENSIONS = new Set([
  'jpg', 'jpeg', 'png', 'webp', 'heic', 'heif', 'gif', 'bmp', 'tif', 'tiff', 'avif',
  'dng', 'cr2', 'cr3', 'nef', 'arw', 'raf', 'orf', 'rw2',
]) // prettier-ignore

/**
 * For a folder pick: is this a photo (even one we cannot take, which then shows a clear refusal)
 * as opposed to clutter such as .DS_Store, Thumbs.db or notes that should be skipped silently.
 */
export function looksLikePhoto(file: File): boolean {
  if (file.type.startsWith('image/')) return true
  const ext = file.name.split('.').pop()?.toLowerCase() ?? ''
  return PHOTO_EXTENSIONS.has(ext)
}

function serverMessage(res: SendResult): string {
  const detail = (res.body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object') {
    const message = (detail as { message?: unknown }).message
    if (typeof message === 'string' && message) return message
  }
  if (res.status === 413) return 'The file is too large, or this workspace is out of storage.'
  if (res.status === 415) return 'Only JPEG, PNG and WebP photos are supported.'
  if (res.status === 401) return 'You were signed out. Sign in again and retry.'
  if (res.status === 409) return 'This event is archived and no longer accepts photos.'
  if (res.status === 429) return 'Too many uploads at once. Wait a moment and retry.'
  return `The server refused this file (${res.status}).`
}

const isActive = (s: UploadStatus) => s === 'queued' || s === 'uploading' || s === 'verifying'

export class UploadManager {
  private items: UploadItem[] = []
  private listeners = new Set<() => void>()
  private nextId = 1
  private running = 0
  private targets = new Map<number, Target>()
  private controls = new Map<number, Control>()
  private readonly opts: Required<Omit<Options, 'onFinished' | 'cancel'>> &
    Pick<Options, 'onFinished' | 'cancel'>

  constructor(opts: Options) {
    this.opts = {
      concurrency: 3,
      maxRetries: 2,
      sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
      ...opts,
    }
  }

  // ---- store interface (useSyncExternalStore) ----
  subscribe = (fn: () => void) => {
    this.listeners.add(fn)
    return () => this.listeners.delete(fn)
  }
  getSnapshot = () => this.items
  private emit() {
    this.items = [...this.items] // new identity so React notices
    this.listeners.forEach((l) => l())
  }
  private update(id: number, patch: Partial<UploadItem>) {
    this.items = this.items.map((i) => (i.id === id ? { ...i, ...patch } : i))
    this.listeners.forEach((l) => l())
  }
  private get(id: number) {
    return this.items.find((i) => i.id === id)
  }

  // ---- commands ----
  /** The folder path a picked file had inside the chosen directory ("Day 1/Stage/a.jpg"), optionally without its top folder. */
  private static pathOf(file: File, stripRoot?: boolean): string | undefined {
    const raw = (file as File & { webkitRelativePath?: string }).webkitRelativePath || undefined
    if (!raw || !stripRoot) return raw
    const parts = raw.split('/')
    return parts.length > 2 ? parts.slice(1).join('/') : parts.length === 2 ? parts[1] : raw
  }

  /** Same file, same place: used to avoid a second row for a file that is already on its way. */
  private static identity(file: File, relativePath: string | undefined, target: Target) {
    return [file.name, file.size, file.lastModified, relativePath ?? '', target.albumId ?? '', target.folderId ?? ''].join('|')
  }

  /**
   * Queue files. A file that is ALREADY queued, uploading, verifying or paused for the same place is not
   * added a second time (two rows would share one server session, so cancelling one would cancel both);
   * the number skipped is returned so the page can say so. A finished or failed file can be added again.
   */
  add(files: File[], target: Target = {}, opts: AddOptions = {}): { added: number; skipped: number } {
    let skipped = 0
    const inFlight = new Set(
      this.items
        .filter((i) => i.status === 'queued' || i.status === 'uploading' || i.status === 'verifying' || i.status === 'paused')
        .map((i) => UploadManager.identity(i.file, i.relativePath, this.targets.get(i.id) ?? {})),
    )
    for (const file of files) {
      const relPath = UploadManager.pathOf(file, opts.stripRoot)
      const key = UploadManager.identity(file, relPath, target)
      if (inFlight.has(key)) {
        skipped++
        continue
      }
      inFlight.add(key)
      const id = this.nextId++
      this.targets.set(id, { ...target })
      const problem = precheck(file)
      const relativePath = relPath
      this.items.push({
        id,
        file,
        name: file.name,
        size: file.size,
        status: problem ? 'error' : 'queued',
        progress: 0,
        attempts: 0,
        error: problem ?? undefined,
        permanent: problem ? true : undefined,
        relativePath,
        destination: opts.label,
      })
    }
    this.emit()
    this.pump()
    return { added: files.length - skipped, skipped }
  }

  retry(id: number) {
    this.update(id, { status: 'queued', progress: 0, error: undefined, permanent: undefined, attempts: 0 })
    this.pump()
  }

  /** Stop sending but keep the place: resume() continues (a big file continues from its last part). */
  pause(id: number) {
    const item = this.get(id)
    if (!item) return
    if (item.status === 'queued') {
      this.update(id, { status: 'paused' })
    } else if (item.status === 'uploading') {
      const c = this.controls.get(id)
      if (c) c.intent = 'pause'
      this.update(id, { status: 'paused' })
      c?.abort.abort()
    } // 'verifying' cannot be interrupted: the server is already committing the file
  }

  resume(id: number) {
    if (this.get(id)?.status !== 'paused') return
    this.update(id, { status: 'queued', error: undefined })
    this.pump()
  }

  pauseAll() {
    this.items.filter((i) => i.status === 'queued' || i.status === 'uploading').forEach((i) => this.pause(i.id))
  }
  resumeAll() {
    this.items.filter((i) => i.status === 'paused').forEach((i) => this.resume(i.id))
  }

  /** Abandon a file for good (and ask the server to free what it reserved for it). */
  cancel(id: number) {
    const item = this.get(id)
    if (!item || !(isActive(item.status) || item.status === 'paused')) return
    const c = this.controls.get(id)
    if (c && item.status === 'uploading') {
      c.intent = 'cancel'
      this.update(id, { status: 'canceled', error: undefined })
      c.abort.abort() // run() notices and tells the server
      return
    }
    this.update(id, { status: 'canceled', error: undefined })
    void this.dropSession(item.sessionId)
  }

  clearFinished() {
    this.items = this.items.filter((i) => isActive(i.status) || i.status === 'paused')
    const retained = new Set(this.items.map((i) => i.id))
    for (const id of this.targets.keys()) if (!retained.has(id)) this.targets.delete(id)
    this.emit()
  }

  /** The panel reports what happened to an uploaded photo afterwards. */
  setProcessing(assetId: string, processing: 'pending' | 'ready' | 'failed' | 'quarantined') {
    const item = this.items.find((i) => i.assetId === assetId)
    if (item && item.processing !== processing) this.update(item.id, { processing })
  }

  /** Resolves when nothing is queued, uploading or verifying (used by tests and "leave page?" guards). */
  async idle(): Promise<void> {
    while (this.items.some((i) => isActive(i.status))) {
      await new Promise((r) => setTimeout(r, 0))
    }
  }

  get busy() {
    return this.items.some((i) => isActive(i.status))
  }

  // ---- engine ----
  private pump() {
    while (this.running < this.opts.concurrency) {
      const next = this.items.find((i) => i.status === 'queued')
      if (!next) return
      this.running++
      this.update(next.id, { status: 'uploading', progress: 0 })
      void this.run(next.id, next.file, this.targets.get(next.id) ?? {}, next.relativePath).finally(() => {
        this.running--
        this.controls.delete(next.id)
        this.pump()
      })
    }
  }

  private async dropSession(sessionId?: string) {
    if (!sessionId || !this.opts.cancel) return
    try {
      await this.opts.cancel(sessionId)
    } catch {
      /* the server frees abandoned sessions by itself when they expire */
    }
  }

  private async run(id: number, file: File, target: Target, relativePath?: string) {
    const control: Control = { abort: new AbortController(), intent: null }
    this.controls.set(id, control)
    let attempts = 0
    for (;;) {
      attempts++
      this.update(id, { attempts, progress: 0 })
      let res: SendResult
      try {
        res = await this.opts.send(file, target, (p) => this.update(id, { progress: p }), {
          signal: control.abort.signal,
          relativePath,
          onSession: (sessionId) => this.update(id, { sessionId }),
          onStage: (stage) => {
            if (!control.intent) this.update(id, { status: stage === 'verifying' ? 'verifying' : 'uploading' })
          },
        })
      } catch {
        if (control.intent) return this.interrupted(id, control)
        res = { status: 0, body: null } // network failure
      }
      if (control.intent && !(res.status === 200 || res.status === 201)) return this.interrupted(id, control)
      const transient = res.status === 0 || res.status >= 500
      if (transient && attempts <= this.opts.maxRetries) {
        await this.opts.sleep(1000 * attempts)
        if (control.intent) return this.interrupted(id, control)
        continue
      }
      this.finish(id, res)
      return
    }
  }

  private interrupted(id: number, control: Control) {
    if (control.intent === 'cancel') void this.dropSession(this.get(id)?.sessionId)
    // 'pause': the status was already set; the session stays on the server for resume()
  }

  private finish(id: number, res: SendResult) {
    if (res.status === 200 || res.status === 201) {
      const body = res.body as { id?: string; duplicate?: boolean } | null
      this.update(id, {
        status: body?.duplicate ? 'duplicate' : 'done',
        progress: 1,
        assetId: body?.id,
        error: undefined,
        processing: body?.duplicate || !body?.id ? undefined : 'pending',
      })
    } else {
      const message =
        res.status === 0 ? 'Network problem. Check your connection and retry.' : serverMessage(res)
      // 4xx answers other than "signed out" / "slow down" will not change on a retry
      const permanent = res.status >= 400 && res.status < 500 && res.status !== 401 && res.status !== 429
      this.update(id, { status: 'error', error: message, permanent })
    }
    const item = this.get(id)
    if (item) this.opts.onFinished?.(item)
  }
}

/** Browser sender (classic path): XMLHttpRequest because fetch cannot report upload progress. */
export function xhrSender(eventId: string): SendFn {
  return (file, target, onProgress, ctx) =>
    new Promise((resolve, reject) => {
      const form = new FormData()
      form.append('file', file, file.name)
      if (target.albumId) form.append('album_id', target.albumId)
      if (target.albumId && target.folderId) form.append('folder_id', target.folderId)
      if (target.albumId && ctx?.relativePath) form.append('relative_path', ctx.relativePath) // keeps the picked folder's sub-folders
      const xhr = new XMLHttpRequest()
      xhr.open('POST', `/api/events/${eventId}/assets`)
      xhr.setRequestHeader('Accept', 'application/json')
      xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total)
      xhr.onerror = () => reject(new Error('network'))
      xhr.ontimeout = () => reject(new Error('timeout'))
      xhr.onabort = () => reject(new DOMException('aborted', 'AbortError'))
      ctx?.signal?.addEventListener('abort', () => xhr.abort(), { once: true })
      xhr.onload = () => {
        let body: unknown = null
        try {
          body = JSON.parse(xhr.responseText)
        } catch {
          /* non-JSON error page */
        }
        resolve({ status: xhr.status, body })
      }
      xhr.send(form)
    })
}
