/**
 * Direct-to-storage upload (Phase 6.2). The browser asks the API for an upload session, sends the
 * bytes straight to PRIVATE storage with short-lived signed URL(s), then asks the API to verify and
 * commit. The API never sees the file bytes; storage never sees the user's login.
 *
 *   POST /api/events/{id}/uploads            -> session (+ URL for small files / first parts)
 *   PUT  <signed url>                        -> staging object (or one part at a time, 8 MiB each)
 *   POST /api/uploads/{id}/complete          -> the server checks the real bytes, then commits
 *
 * Resuming needs nothing stored in the browser except a random Idempotency-Key per file: asking
 * for the same session again returns it together with the parts storage already holds, so only the
 * missing parts are sent. The key store holds no file names, signed URLs or contents.
 * If the server has no direct-upload storage (409 direct_upload_unavailable) the classic POST is used.
 */
import { declaredType } from './uploadManager'
import type { SendContext, SendFn, SendResult, Target } from './uploadManager'

export type UploadSessionOut = {
  id: string
  state: 'created' | 'uploading' | 'finalizing' | 'verified' | 'rejected' | 'canceled' | 'expired'
  mode: 'single' | 'multipart'
  size: number
  part_size: number | null
  part_count: number | null
  asset_id: string | null
  duplicate: boolean
  failure_code: string | null
  message: string | null
  uploads: { number: number; size: number; method: string; url: string; headers: Record<string, string> }[]
  uploaded_parts: { number: number; size: number }[] | null
  max_part_urls: number
}

type PutResult = { status: number }
type PutFn = (
  url: string,
  headers: Record<string, string>,
  body: Blob,
  onProgress: (loaded: number) => void,
  signal?: AbortSignal,
) => Promise<PutResult>
type CallFn = (
  method: 'GET' | 'POST',
  path: string,
  json?: unknown,
  headers?: Record<string, string>,
  signal?: AbortSignal,
) => Promise<SendResult>

// ---- the idempotency-key store (the only thing kept between page loads) ---------------------------
type KeyEntry = { key: string; session?: string; t: number }
const STORE_NAME = 'afm.upload-keys.v1'
const KEY_TTL_MS = 24 * 3600 * 1000
type KV = Pick<Storage, 'getItem' | 'setItem'>

/** A non-cryptographic 53-bit hash (cyrb53): only used so that no file name is kept in storage. */
function hash53(text: string): string {
  let h1 = 0xdeadbeef
  let h2 = 0x41c6ce57
  for (let i = 0; i < text.length; i++) {
    const ch = text.charCodeAt(i)
    h1 = Math.imul(h1 ^ ch, 2654435761)
    h2 = Math.imul(h2 ^ ch, 1597334677)
  }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909)
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909)
  return (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(36)
}

export function fingerprint(eventId: string, file: File, target: Target, relativePath?: string): string {
  return hash53(
    JSON.stringify([eventId, file.name, file.size, file.lastModified, target.albumId ?? '', target.folderId ?? '', relativePath ?? '']),
  )
}

function newKey(): string {
  const c = globalThis.crypto
  if (c && typeof c.randomUUID === 'function') return c.randomUUID()
  const bytes = new Uint8Array(16)
  c?.getRandomValues?.(bytes)
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
}

export function createKeyStore(kv: KV | null = browserStorage()) {
  const read = (): Record<string, KeyEntry> => {
    try {
      const data = JSON.parse(kv?.getItem(STORE_NAME) ?? '{}') as Record<string, KeyEntry>
      const now = Date.now()
      return Object.fromEntries(Object.entries(data).filter(([, e]) => now - e.t < KEY_TTL_MS))
    } catch {
      return {}
    }
  }
  const write = (data: Record<string, KeyEntry>) => {
    try {
      kv?.setItem(STORE_NAME, JSON.stringify(data))
    } catch {
      /* private mode / quota: resuming after a reload just will not be offered */
    }
  }
  const memory = new Map<string, KeyEntry>()
  return {
    /** the key for this file, creating (and remembering) one the first time */
    keyFor(fp: string): KeyEntry {
      const stored = read()[fp] ?? memory.get(fp)
      if (stored) return stored
      const entry = { key: newKey(), t: Date.now() }
      this.save(fp, entry)
      return entry
    },
    save(fp: string, entry: KeyEntry) {
      memory.set(fp, entry)
      write({ ...read(), [fp]: entry })
    },
    forget(fp: string) {
      memory.delete(fp)
      const data = read()
      delete data[fp]
      write(data)
    },
    forgetSession(sessionId: string) {
      const data = read()
      for (const [fp, e] of Object.entries(data)) if (e.session === sessionId) delete data[fp]
      for (const [fp, e] of memory) if (e.session === sessionId) memory.delete(fp)
      write(data)
    },
  }
}

function browserStorage(): KV | null {
  try {
    return globalThis.localStorage ?? null
  } catch {
    return null
  }
}

// ---- real network helpers ---------------------------------------------------------------------------
const aborted = () => new DOMException('aborted', 'AbortError')

export const callApi: CallFn = async (method, path, json, headers = {}, signal) => {
  let res: Response
  try {
    res = await fetch(path, {
      method,
      headers: { Accept: 'application/json', ...(json !== undefined ? { 'Content-Type': 'application/json' } : {}), ...headers },
      body: json !== undefined ? JSON.stringify(json) : undefined,
      signal,
    })
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e
    throw new Error('network')
  }
  const text = await res.text()
  let body: unknown = null
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      body = null
    }
  }
  return { status: res.status, body }
}

/** PUT to a signed URL. XMLHttpRequest for upload progress; no cookies are attached to storage. */
export const putToStorage: PutFn = (url, headers, body, onProgress, signal) =>
  new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('PUT', url)
    for (const [k, v] of Object.entries(headers)) xhr.setRequestHeader(k, v)
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded)
    // a CORS or connection failure reports status 0, which callers treat as transient
    xhr.onerror = () => resolve({ status: 0 })
    xhr.ontimeout = () => resolve({ status: 0 })
    xhr.onabort = () => reject(aborted())
    xhr.onload = () => resolve({ status: xhr.status })
    if (signal?.aborted) return reject(aborted())
    signal?.addEventListener('abort', () => xhr.abort(), { once: true })
    xhr.send(body)
  })

// ---- the sender -------------------------------------------------------------------------------------
type Deps = {
  call?: CallFn
  put?: PutFn
  keys?: ReturnType<typeof createKeyStore>
  sleep?: (ms: number) => Promise<void>
  /** used when the server has no direct-upload storage */
  fallback?: SendFn
  partConcurrency?: number
}

const detailOf = (res: SendResult) => (res.body as { detail?: { code?: string } | string } | null)?.detail
const codeOf = (res: SendResult): string | undefined => {
  const d = detailOf(res)
  return typeof d === 'object' && d ? d.code : undefined
}
const transient = (status: number) => status === 0 || status === 408 || status === 429 || status >= 500

export function createDirectUploader(eventId: string, deps: Deps = {}) {
  const call = deps.call ?? callApi
  const put = deps.put ?? putToStorage
  const keys = deps.keys ?? createKeyStore()
  const sleep = deps.sleep ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)))
  const partConcurrency = deps.partConcurrency ?? 3

  const refused = (session: UploadSessionOut): SendResult => ({
    // a refusal of the file itself: retrying cannot change it
    status: session.failure_code && /unsupported|heic|raw/.test(session.failure_code) ? 415 : 422,
    body: { detail: { code: session.failure_code, message: session.message ?? 'This file cannot be used.' } },
  })

  const succeeded = (session: UploadSessionOut): SendResult => ({
    status: session.duplicate ? 200 : 201,
    body: { id: session.asset_id, duplicate: session.duplicate },
  })

  /** Signed URL(s) can expire while a long upload is paused or slow: ask for fresh ones. */
  type Renewed = { ok: true; urls: UploadSessionOut['uploads'] } | { ok: false; error: SendResult }
  async function renew(sessionId: string, parts: number[], signal?: AbortSignal): Promise<Renewed> {
    const res = await call('POST', `/api/uploads/${sessionId}/urls`, { parts }, {}, signal)
    if (res.status !== 200) return { ok: false, error: res }
    return { ok: true, urls: (res.body as UploadSessionOut).uploads }
  }

  /** One PUT with its own small retry loop (transient storage hiccups, expired signature). */
  async function putWithRetry(
    sessionId: string,
    number: number,
    first: UploadSessionOut['uploads'][number] | undefined,
    blob: Blob,
    onProgress: (loaded: number) => void,
    signal?: AbortSignal,
  ): Promise<SendResult | null> {
    let target = first
    for (let attempt = 0; attempt < 4; attempt++) {
      if (!target) {
        const fresh = await renew(sessionId, [number], signal)
        if (!fresh.ok) return fresh.error
        target = fresh.urls.find((u) => u.number === number)
        if (!target) return { status: 500, body: null }
      }
      const r = await put(target.url, target.headers, blob, onProgress, signal)
      if (r.status >= 200 && r.status < 300) return null
      onProgress(0)
      if (r.status === 403 || r.status === 400) target = undefined // expired or not-yet-valid signature
      else if (transient(r.status)) await sleep(500 * 2 ** attempt)
      else return { status: r.status, body: null }
    }
    return { status: 0, body: null } // storage kept failing: the queue's own retry takes over
  }

  async function sendBytes(
    session: UploadSessionOut,
    file: File,
    onProgress: (fraction: number) => void,
    signal?: AbortSignal,
  ): Promise<SendResult | null> {
    if (session.mode === 'single') {
      return putWithRetry(session.id, 1, session.uploads[0], file, (loaded) => onProgress(loaded / file.size), signal)
    }
    const partSize = session.part_size ?? 0
    const count = session.part_count ?? 0
    const have = new Map((session.uploaded_parts ?? []).map((p) => [p.number, p.size]))
    const sizeOf = (n: number) => (n === count ? file.size - partSize * (count - 1) : partSize)
    const missing: number[] = []
    let sent = 0
    for (let n = 1; n <= count; n++) {
      if (have.get(n) === sizeOf(n)) sent += sizeOf(n)
      else missing.push(n)
    }
    const inflight = new Map<number, number>()
    const report = () => onProgress((sent + [...inflight.values()].reduce((a, b) => a + b, 0)) / file.size)
    report()
    const urlFor = new Map(session.uploads.map((u) => [u.number, u]))
    const queue = [...missing]
    let failure: SendResult | null = null
    async function worker() {
      while (queue.length && !failure) {
        const n = queue.shift()!
        if (!urlFor.has(n)) {
          // ask for the next few part URLs at once (bounded by what the server allows per call)
          const batch = [n, ...queue.filter((q) => !urlFor.has(q)).slice(0, Math.max(session.max_part_urls - 1, 0))]
          const fresh = await renew(session.id, batch, signal)
          if (!fresh.ok) {
            failure = fresh.error
            return
          }
          for (const u of fresh.urls) urlFor.set(u.number, u)
        }
        const info = urlFor.get(n)
        urlFor.delete(n) // a URL is used once; a retry asks again
        const blob = file.slice((n - 1) * partSize, (n - 1) * partSize + sizeOf(n))
        const failed = await putWithRetry(
          session.id,
          n,
          info,
          blob,
          (loaded) => {
            inflight.set(n, loaded)
            report()
          },
          signal,
        )
        inflight.delete(n)
        if (failed) {
          failure = failed
          return
        }
        sent += sizeOf(n)
        report()
      }
    }
    await Promise.all(Array.from({ length: Math.min(partConcurrency, queue.length) }, worker))
    return failure
  }

  async function complete(sessionId: string, signal?: AbortSignal): Promise<SendResult> {
    for (let i = 0; i < 6; i++) {
      const res = await call('POST', `/api/uploads/${sessionId}/complete`, undefined, {}, signal)
      // another request is already committing this same upload: wait for it, then ask again
      if (res.status === 409 && codeOf(res) === 'finalizing') {
        await sleep(500 * (i + 1))
        continue
      }
      return res
    }
    return { status: 0, body: null }
  }

  const send: SendFn = async (file, target, onProgress, ctx: SendContext = {}) => {
    const { signal } = ctx
    const fp = fingerprint(eventId, file, target, ctx.relativePath)
    let restarts = 0
    for (;;) {
      if (signal?.aborted) throw aborted()
      const entry = keys.keyFor(fp)
      const created = await call(
        'POST',
        `/api/events/${eventId}/uploads`,
        {
          filename: file.name,
          size: file.size,
          content_type: declaredType(file),
          album_id: target.albumId ?? null,
          folder_id: target.albumId ? (target.folderId ?? null) : null,
          relative_path: ctx.relativePath ?? null,
        },
        { 'Idempotency-Key': entry.key },
        signal,
      )
      if (created.status === 404 || created.status === 405 || codeOf(created) === 'direct_upload_unavailable') {
        // an older server, or storage without signed uploads: the classic POST still works
        if (deps.fallback) return deps.fallback(file, target, onProgress, ctx)
      }
      if (codeOf(created) === 'idempotency_conflict' && restarts++ < 1) {
        keys.forget(fp) // same key, different request (the file changed): start a fresh session
        continue
      }
      if (created.status !== 200 && created.status !== 201) {
        if (!transient(created.status) && created.status !== 401) keys.forget(fp)
        return created
      }
      const session = created.body as UploadSessionOut
      ctx.onSession?.(session.id)
      keys.save(fp, { ...entry, session: session.id })

      if (session.state === 'verified') {
        keys.forget(fp)
        return succeeded(session)
      }
      if (session.state === 'rejected') {
        keys.forget(fp)
        return refused(session)
      }
      if (session.state === 'canceled' || session.state === 'expired') {
        keys.forget(fp) // that session is over; a new one with a new key
        if (restarts++ < 1) continue
        return { status: 409, body: { detail: { code: 'upload_expired', message: 'This upload expired. Retry it.' } } }
      }

      // the bytes (skipped when a replay shows the server is already finalizing)
      if (session.state !== 'finalizing') {
        ctx.onStage?.('sending')
        const failed = await sendBytes(session, file, onProgress, signal)
        if (failed) {
          if (!transient(failed.status) && failed.status !== 401) keys.forget(fp)
          return failed
        }
      }
      onProgress(1)
      ctx.onStage?.('verifying')
      let done = await complete(session.id, signal)
      if (done.status === 409 && codeOf(done) === 'parts_missing' && restarts++ < 2) {
        continue // storage lost a part: asking again returns the authoritative list and resumes
      }
      if (done.status === 200) {
        const out = done.body as UploadSessionOut
        done = out.state === 'rejected' ? refused(out) : succeeded(out)
      }
      if (done.status === 200 || done.status === 201 || (done.status >= 400 && done.status < 500 && done.status !== 401 && done.status !== 429)) {
        keys.forget(fp)
      }
      return done
    }
  }

  const cancel = async (sessionId: string) => {
    keys.forgetSession(sessionId)
    await call('POST', `/api/uploads/${sessionId}/cancel`)
  }

  return { send, cancel }
}
