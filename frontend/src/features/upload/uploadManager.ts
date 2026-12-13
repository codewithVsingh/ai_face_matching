/**
 * Multi-file upload queue: a few files in flight at once, per-file progress, automatic retry for
 * network/server hiccups, clear messages for files the server refuses.
 *
 * Framework-free on purpose: the network call is injected (`send`), so the logic is unit-tested
 * without a browser. (Resumable chunked uploads via tus are a later step - docs/OPEN_DECISIONS.md D5.)
 */

export const ACCEPTED_TYPES = ['image/jpeg', 'image/png', 'image/webp']
export const MAX_FILE_BYTES = 100 * 1024 * 1024 // mirrors the server's AFM_MAX_UPLOAD_BYTES default

export type UploadStatus = 'queued' | 'uploading' | 'done' | 'duplicate' | 'error'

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
}

export type Target = { albumId?: string | null; folderId?: string | null }
export type SendResult = { status: number; body: unknown }
export type SendFn = (file: File, target: Target, onProgress: (fraction: number) => void) => Promise<SendResult>

type Options = {
  send: SendFn
  concurrency?: number
  maxRetries?: number
  /** wait before retry n (1-based); injectable so tests do not sleep */
  sleep?: (ms: number) => Promise<void>
  onFinished?: (item: UploadItem) => void
}

const extType = (name: string): string | null => {
  const ext = name.split('.').pop()?.toLowerCase()
  if (ext === 'jpg' || ext === 'jpeg') return 'image/jpeg'
  if (ext === 'png') return 'image/png'
  if (ext === 'webp') return 'image/webp'
  return null
}

/** The user-facing reason a file cannot even be tried, or null if it looks fine. */
export function precheck(file: File): string | null {
  const type = file.type || extType(file.name)
  if (!type || !ACCEPTED_TYPES.includes(type)) return 'Only JPEG, PNG and WebP photos are supported.'
  if (file.size === 0) return 'The file is empty.'
  if (file.size > MAX_FILE_BYTES) return 'The file is larger than 100 MB.'
  return null
}

function serverMessage(res: SendResult): string {
  const detail = (res.body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (res.status === 413) return 'The file is too large.'
  if (res.status === 415) return 'Only JPEG, PNG and WebP photos are supported.'
  if (res.status === 401) return 'You were signed out. Sign in again and retry.'
  if (res.status === 409) return 'This event is archived and no longer accepts photos.'
  return `The server refused this file (${res.status}).`
}

export class UploadManager {
  private items: UploadItem[] = []
  private listeners = new Set<() => void>()
  private nextId = 1
  private running = 0
  private target: Target = {}
  private readonly opts: Required<Omit<Options, 'onFinished'>> & Pick<Options, 'onFinished'>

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

  // ---- commands ----
  add(files: File[], target: Target = {}) {
    this.target = target
    for (const file of files) {
      const problem = precheck(file)
      this.items.push({
        id: this.nextId++,
        file,
        name: file.name,
        size: file.size,
        status: problem ? 'error' : 'queued',
        progress: 0,
        attempts: 0,
        error: problem ?? undefined,
        permanent: problem ? true : undefined,
      })
    }
    this.emit()
    this.pump()
  }

  retry(id: number) {
    this.update(id, { status: 'queued', progress: 0, error: undefined, permanent: undefined, attempts: 0 })
    this.pump()
  }

  clearFinished() {
    this.items = this.items.filter((i) => i.status === 'queued' || i.status === 'uploading')
    this.emit()
  }

  /** Resolves when nothing is queued or uploading (used by tests and "leave page?" guards). */
  async idle(): Promise<void> {
    while (this.items.some((i) => i.status === 'queued' || i.status === 'uploading')) {
      await new Promise((r) => setTimeout(r, 0))
    }
  }

  get busy() {
    return this.items.some((i) => i.status === 'queued' || i.status === 'uploading')
  }

  // ---- engine ----
  private pump() {
    while (this.running < this.opts.concurrency) {
      const next = this.items.find((i) => i.status === 'queued')
      if (!next) return
      this.running++
      this.update(next.id, { status: 'uploading', progress: 0 })
      void this.run(next.id, next.file, this.target).finally(() => {
        this.running--
        this.pump()
      })
    }
  }

  private async run(id: number, file: File, target: Target) {
    let attempts = 0
    for (;;) {
      attempts++
      this.update(id, { attempts, progress: 0 })
      let res: SendResult
      try {
        res = await this.opts.send(file, target, (p) => this.update(id, { progress: p }))
      } catch {
        res = { status: 0, body: null } // network failure
      }
      const transient = res.status === 0 || res.status >= 500
      if (transient && attempts <= this.opts.maxRetries) {
        await this.opts.sleep(1000 * attempts)
        continue
      }
      this.finish(id, res)
      return
    }
  }

  private finish(id: number, res: SendResult) {
    if (res.status === 200 || res.status === 201) {
      const body = res.body as { id?: string; duplicate?: boolean } | null
      this.update(id, {
        status: body?.duplicate ? 'duplicate' : 'done',
        progress: 1,
        assetId: body?.id,
        error: undefined,
      })
    } else {
      const message = res.status === 0 ? 'Network problem. Check your connection and retry.' : serverMessage(res)
      // 4xx answers other than "signed out" / "slow down" will not change on a retry
      const permanent = res.status >= 400 && res.status < 500 && res.status !== 401 && res.status !== 429
      this.update(id, { status: 'error', error: message, permanent })
    }
    const item = this.items.find((i) => i.id === id)
    if (item) this.opts.onFinished?.(item)
  }
}

/** Browser sender: XMLHttpRequest because fetch cannot report upload progress. */
export function xhrSender(eventId: string): SendFn {
  return (file, target, onProgress) =>
    new Promise((resolve, reject) => {
      const form = new FormData()
      form.append('file', file, file.name)
      if (target.albumId) form.append('album_id', target.albumId)
      if (target.albumId && target.folderId) form.append('folder_id', target.folderId)
      const xhr = new XMLHttpRequest()
      xhr.open('POST', `/api/events/${eventId}/assets`)
      xhr.setRequestHeader('Accept', 'application/json')
      xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total)
      xhr.onerror = () => reject(new Error('network'))
      xhr.ontimeout = () => reject(new Error('timeout'))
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
