import { describe, expect, it, vi } from 'vitest'
import { createDirectUploader, createKeyStore, fingerprint } from '../features/upload/directUpload'
import type { UploadSessionOut } from '../features/upload/directUpload'
import type { SendResult } from '../features/upload/uploadManager'

const photo = (name = 'IMG_0001.jpg', size = 10) =>
  new File([new Uint8Array(size)], name, { type: 'image/jpeg', lastModified: 1_700_000_000_000 })

const session = (over: Partial<UploadSessionOut> = {}): UploadSessionOut => ({
  id: 'sess-1',
  state: 'created',
  mode: 'single',
  size: 10,
  part_size: null,
  part_count: null,
  asset_id: null,
  duplicate: false,
  failure_code: null,
  message: null,
  uploads: [{ number: 1, size: 10, method: 'PUT', url: 'https://storage.invalid/s?sig=SECRET1', headers: { 'Content-Type': 'image/jpeg' } }],
  uploaded_parts: null,
  max_part_urls: 2,
  ...over,
})

const verified = (over: Partial<UploadSessionOut> = {}) => session({ state: 'verified', asset_id: 'asset-9', ...over })
const json = (status: number, body: unknown): SendResult => ({ status, body })

type Call = { method: string; path: string; json?: unknown; headers?: Record<string, string> }

/** A scripted API: answers by path; records every call. */
function fakeApi(handlers: Record<string, (c: Call, n: number) => SendResult>) {
  const calls: Call[] = []
  const counts = new Map<string, number>()
  const call = vi.fn(async (method: 'GET' | 'POST', path: string, body?: unknown, headers?: Record<string, string>) => {
    const c: Call = { method, path, json: body, headers }
    calls.push(c)
    const key = Object.keys(handlers).find((k) => path.endsWith(k))
    if (!key) throw new Error(`unexpected call ${method} ${path}`)
    const n = (counts.get(key) ?? 0) + 1
    counts.set(key, n)
    return handlers[key]!(c, n)
  })
  return { call, calls }
}

const memoryKv = () => {
  const data = new Map<string, string>()
  return {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
    dump: () => [...data.values()].join('\n'),
  }
}

const noSleep = () => Promise.resolve()

function setup(
  handlers: Record<string, (c: Call, n: number) => SendResult>,
  put = vi.fn(async () => ({ status: 200 })),
  extra: Partial<Parameters<typeof createDirectUploader>[1]> = {},
) {
  const api = fakeApi(handlers)
  const kv = memoryKv()
  const uploader = createDirectUploader('ev-1', {
    call: api.call,
    put,
    keys: createKeyStore(kv),
    sleep: noSleep,
    ...extra,
  })
  return { ...api, put, kv, uploader }
}

describe('direct upload: small file', () => {
  it('asks for a session, sends the bytes to storage (not to the API), then completes', async () => {
    const t = setup({
      '/events/ev-1/uploads': () => json(201, session()),
      '/uploads/sess-1/complete': () => json(200, verified()),
    })
    const progress: number[] = []
    const res = await t.uploader.send(photo(), { albumId: 'alb' }, (p) => progress.push(p))

    expect(res).toEqual({ status: 201, body: { id: 'asset-9', duplicate: false } })
    expect(t.calls.map((c) => `${c.method} ${c.path}`)).toEqual([
      'POST /api/events/ev-1/uploads',
      'POST /api/uploads/sess-1/complete',
    ])
    const create = t.calls[0]!
    expect(create.headers?.['Idempotency-Key']).toBeTruthy()
    expect(create.json).toMatchObject({ filename: 'IMG_0001.jpg', size: 10, content_type: 'image/jpeg', album_id: 'alb' })
    // the file went to the signed URL with exactly the headers the server named, and never through the API
    expect(t.put).toHaveBeenCalledTimes(1)
    const [url, headers, body] = t.put.mock.calls[0] as unknown as [string, Record<string, string>, Blob]
    expect(url).toContain('storage.invalid')
    expect(headers).toEqual({ 'Content-Type': 'image/jpeg' })
    expect(body.size).toBe(10)
    expect(t.calls.some((c) => c.json instanceof Blob)).toBe(false)
  })

  it('declares the type implied by the extension when the browser gives none', async () => {
    const t = setup({
      '/events/ev-1/uploads': () => json(201, session()),
      '/uploads/sess-1/complete': () => json(200, verified()),
    })
    const untyped = new File([new Uint8Array(10)], 'DSC_1.JPG', { type: '' })
    await t.uploader.send(untyped, {}, () => {})
    expect(t.calls[0]!.json).toMatchObject({ content_type: 'image/jpeg' })
  })

  it('reports the stages so the queue can show "checking"', async () => {
    const t = setup({
      '/events/ev-1/uploads': () => json(201, session()),
      '/uploads/sess-1/complete': () => json(200, verified()),
    })
    const stages: string[] = []
    const sessions: string[] = []
    await t.uploader.send(photo(), {}, () => {}, { onStage: (s) => stages.push(s), onSession: (s) => sessions.push(s) })
    expect(stages).toEqual(['sending', 'verifying'])
    expect(sessions).toEqual(['sess-1'])
  })

  it('reuses one Idempotency-Key across retries and uses a fresh one after success', async () => {
    let attempt = 0
    const t = setup({
      '/events/ev-1/uploads': () => json(attempt === 0 ? 201 : 200, session()),
      '/uploads/sess-1/complete': () => (attempt++ === 0 ? json(503, null) : json(200, verified())),
    })
    const first = await t.uploader.send(photo(), {}, () => {})
    expect(first.status).toBe(503) // transient: the queue will call send again
    const second = await t.uploader.send(photo(), {}, () => {})
    expect(second.status).toBe(201)
    const keys = t.calls.filter((c) => c.path.endsWith('/uploads')).map((c) => c.headers?.['Idempotency-Key'])
    expect(keys[0]).toBe(keys[1])

    // the same file chosen again later is a new upload, not a replay of the finished one
    const third = await t.uploader.send(photo(), {}, () => {})
    expect(third.status).toBe(201)
    const keys3 = t.calls.filter((c) => c.path.endsWith('/uploads')).map((c) => c.headers?.['Idempotency-Key'])
    expect(keys3[2]).not.toBe(keys3[0])
  })

  it('renews an expired signature and tries again', async () => {
    const put = vi
      .fn()
      .mockResolvedValueOnce({ status: 403 })
      .mockResolvedValueOnce({ status: 200 })
    const t = setup(
      {
        '/events/ev-1/uploads': () => json(201, session()),
        '/uploads/sess-1/urls': () => json(200, session({ uploads: [{ number: 1, size: 10, method: 'PUT', url: 'https://storage.invalid/fresh?sig=SECRET2', headers: {} }] })),
        '/uploads/sess-1/complete': () => json(200, verified()),
      },
      put,
    )
    const res = await t.uploader.send(photo(), {}, () => {})
    expect(res.status).toBe(201)
    expect(put).toHaveBeenCalledTimes(2)
    expect((put.mock.calls[1] as unknown[])[0]).toContain('/fresh')
  })

  it('gives a transient storage failure back to the queue (which retries) without losing the session', async () => {
    const put = vi.fn(async () => ({ status: 0 })) // e.g. a CORS or connection failure
    const t = setup(
      { '/events/ev-1/uploads': () => json(201, session()) },
      put,
    )
    const res = await t.uploader.send(photo(), {}, () => {})
    expect(res.status).toBe(0)
    expect(put).toHaveBeenCalledTimes(4)
  })

  it('treats a replay of an already finished upload as success without sending anything again', async () => {
    const t = setup({ '/events/ev-1/uploads': () => json(200, verified({ duplicate: true })) })
    const res = await t.uploader.send(photo(), {}, () => {})
    expect(res).toEqual({ status: 200, body: { id: 'asset-9', duplicate: true } })
    expect(t.put).not.toHaveBeenCalled()
  })

  it('shows a refusal of the file itself as final, with the server message', async () => {
    const t = setup({
      '/events/ev-1/uploads': () => json(201, session()),
      '/uploads/sess-1/complete': () =>
        json(200, session({ state: 'rejected', failure_code: 'heic_unsupported', message: 'HEIC photos are not supported yet. Export as JPEG.' })),
    })
    const res = await t.uploader.send(photo(), {}, () => {})
    expect(res.status).toBe(415)
    expect((res.body as { detail: { message: string } }).detail.message).toMatch(/HEIC/)
  })

  it('passes quota and limit answers through untouched', async () => {
    const t = setup({
      '/events/ev-1/uploads': () => json(413, { detail: { code: 'quota_exceeded', message: 'Not enough storage left.' } }),
    })
    const res = await t.uploader.send(photo(), {}, () => {})
    expect(res.status).toBe(413)
    expect(t.put).not.toHaveBeenCalled()
  })

  it('falls back to the classic upload when the server has no direct-upload storage', async () => {
    const fallback = vi.fn(async () => json(201, { id: 'legacy-1' }))
    const t = setup(
      { '/events/ev-1/uploads': () => json(409, { detail: { code: 'direct_upload_unavailable', message: 'x' } }) },
      undefined,
      { fallback },
    )
    const res = await t.uploader.send(photo(), {}, () => {})
    expect(fallback).toHaveBeenCalledTimes(1)
    expect(res.body).toEqual({ id: 'legacy-1' })
    expect(t.put).not.toHaveBeenCalled()
  })

  it('waits while another request is committing the same upload', async () => {
    const t = setup({
      '/events/ev-1/uploads': () => json(201, session()),
      '/uploads/sess-1/complete': (_c, n) =>
        n < 3 ? json(409, { detail: { code: 'finalizing', message: 'busy' } }) : json(200, verified()),
    })
    const res = await t.uploader.send(photo(), {}, () => {})
    expect(res.status).toBe(201)
  })

  it('stops promptly when the user pauses or cancels', async () => {
    const controller = new AbortController()
    const put = vi.fn(async (_u: string, _h: unknown, _b: unknown, _p: unknown, signal?: AbortSignal) => {
      controller.abort()
      if (signal?.aborted) throw new DOMException('aborted', 'AbortError')
      return { status: 200 }
    })
    const t = setup({ '/events/ev-1/uploads': () => json(201, session()) }, put as never)
    await expect(t.uploader.send(photo(), {}, () => {}, { signal: controller.signal })).rejects.toThrow()
  })
})

describe('direct upload: large file in parts', () => {
  const multipart = (over: Partial<UploadSessionOut> = {}) =>
    session({
      mode: 'multipart',
      size: 25,
      part_size: 10,
      part_count: 3,
      uploads: [],
      ...over,
    })
  const partUrl = (n: number, size: number) => ({ number: n, size, method: 'PUT', url: `https://storage.invalid/p${n}?sig=SECRET`, headers: {} })

  it('sends every part with the right slice and reports overall progress', async () => {
    const sizes: Record<string, number> = {}
    const put = vi.fn(async (url: string, _h: unknown, blob: Blob) => {
      sizes[url.split('?')[0]!.split('/').pop()!] = blob.size
      return { status: 200 }
    })
    const t = setup(
      {
        '/events/ev-1/uploads': () => json(201, multipart({ uploads: [partUrl(1, 10), partUrl(2, 10)] })),
        '/uploads/sess-1/urls': (c) => json(200, multipart({ uploads: (c.json as { parts: number[] }).parts.map((n) => partUrl(n, n === 3 ? 5 : 10)) })),
        '/uploads/sess-1/complete': () => json(200, verified()),
      },
      put as never,
    )
    const progress: number[] = []
    const res = await t.uploader.send(photo('big.jpg', 25), {}, (p) => progress.push(p))
    expect(res.status).toBe(201)
    expect(sizes).toEqual({ p1: 10, p2: 10, p3: 5 })
    expect(Math.max(...progress)).toBe(1)
    expect(progress.every((p) => p >= 0 && p <= 1)).toBe(true)
  })

  it('resumes: only the parts storage does not hold are sent', async () => {
    const sent: string[] = []
    const put = vi.fn(async (url: string) => {
      sent.push(url.split('?')[0]!.split('/').pop()!)
      return { status: 200 }
    })
    const asked: number[][] = []
    const t = setup(
      {
        '/events/ev-1/uploads': () =>
          json(200, multipart({ state: 'uploading', uploads: [partUrl(1, 10), partUrl(2, 10)], uploaded_parts: [{ number: 1, size: 10 }, { number: 2, size: 10 }] })),
        '/uploads/sess-1/urls': (c) => {
          const parts = (c.json as { parts: number[] }).parts
          asked.push(parts)
          return json(200, multipart({ uploads: parts.map((n) => partUrl(n, 5)) }))
        },
        '/uploads/sess-1/complete': () => json(200, verified()),
      },
      put as never,
    )
    const res = await t.uploader.send(photo('big.jpg', 25), {}, () => {})
    expect(res.status).toBe(201)
    expect(sent).toEqual(['p3'])
    expect(asked).toEqual([[3]])
  })

  it('does not trust a part of the wrong size: it is sent again', async () => {
    const sent: string[] = []
    const put = vi.fn(async (url: string) => {
      sent.push(url.split('?')[0]!.split('/').pop()!)
      return { status: 200 }
    })
    const t = setup(
      {
        '/events/ev-1/uploads': () =>
          json(200, multipart({ state: 'uploading', uploaded_parts: [{ number: 1, size: 10 }, { number: 2, size: 3 }, { number: 3, size: 5 }] })),
        '/uploads/sess-1/urls': (c) => json(200, multipart({ uploads: (c.json as { parts: number[] }).parts.map((n) => partUrl(n, 10)) })),
        '/uploads/sess-1/complete': () => json(200, verified()),
      },
      put as never,
    )
    await t.uploader.send(photo('big.jpg', 25), {}, () => {})
    expect(sent).toEqual(['p2'])
  })

  it('asks the server again when completion says parts are missing', async () => {
    let completes = 0
    const t = setup(
      {
        '/events/ev-1/uploads': () => json(201, multipart({ uploads: [partUrl(1, 10), partUrl(2, 10)] })),
        '/uploads/sess-1/urls': (c) => json(200, multipart({ uploads: (c.json as { parts: number[] }).parts.map((n) => partUrl(n, 10)) })),
        '/uploads/sess-1/complete': () =>
          completes++ === 0 ? json(409, { detail: { code: 'parts_missing', message: 'x' } }) : json(200, verified()),
      },
    )
    const res = await t.uploader.send(photo('big.jpg', 25), {}, () => {})
    expect(res.status).toBe(201)
    expect(completes).toBe(2)
  })
})

describe('the key store', () => {
  it('keeps no file name, signed URL or file content between page loads', async () => {
    const t = setup({
      '/events/ev-1/uploads': () => json(201, session()),
      '/uploads/sess-1/complete': () => json(503, null), // leaves the key behind, as after a crash
    })
    await t.uploader.send(photo('Bride-and-Groom-Private.jpg'), {}, () => {})
    const stored = t.kv.dump()
    expect(stored).not.toMatch(/Bride|Groom|Private|\.jpg/i)
    expect(stored).not.toMatch(/https?:|sig=|SECRET|storage\.invalid/)
  })

  it('forgets keys older than a day', () => {
    const kv = memoryKv()
    kv.setItem('afm.upload-keys.v1', JSON.stringify({ old: { key: 'k', t: Date.now() - 25 * 3600_000 } }))
    const keys = createKeyStore(kv)
    expect(keys.keyFor('old').key).not.toBe('k')
  })

  it('fingerprints differ by target and relative path (so two imports never share a session)', () => {
    const f = photo()
    expect(fingerprint('e', f, {})).toBe(fingerprint('e', f, {}))
    expect(fingerprint('e', f, { albumId: 'a' })).not.toBe(fingerprint('e', f, {}))
    expect(fingerprint('e', f, {}, 'Day 1/IMG.jpg')).not.toBe(fingerprint('e', f, {}))
    expect(fingerprint('e2', f, {})).not.toBe(fingerprint('e', f, {}))
  })
})
