import { describe, expect, it, vi } from 'vitest'
import { MAX_FILE_BYTES, UploadManager, precheck } from '../features/upload/uploadManager'
import type { SendFn } from '../features/upload/uploadManager'

const jpg = (name = 'a.jpg', size = 10) => new File([new Uint8Array(size)], name, { type: 'image/jpeg' })
const noSleep = () => Promise.resolve()
const ok = (extra: object = {}) => ({ status: 201, body: { id: 'asset-1', ...extra } })

describe('precheck', () => {
  it('accepts jpeg/png/webp', () => {
    for (const t of ['image/jpeg', 'image/png', 'image/webp']) expect(precheck(new File(['x'], 'p', { type: t }))).toBeNull()
  })
  it('falls back to the file extension when the browser gives no type', () => {
    expect(precheck(new File(['x'], 'photo.JPG', { type: '' }))).toBeNull()
  })
  it('rejects other types, empty files and oversized files with a reason', () => {
    expect(precheck(new File(['x'], 'doc.pdf', { type: 'application/pdf' }))).toMatch(/JPEG, PNG and WebP/)
    expect(precheck(new File([], 'a.jpg', { type: 'image/jpeg' }))).toMatch(/empty/)
    const big = { name: 'a.jpg', type: 'image/jpeg', size: MAX_FILE_BYTES + 1 } as File
    expect(precheck(big)).toMatch(/100 MB/)
  })
})

describe('UploadManager', () => {
  it('uploads files and reports done / duplicate', async () => {
    const send: SendFn = vi.fn(async (f) => (f.name === 'dup.jpg' ? { status: 200, body: { id: 'x', duplicate: true } } : ok()))
    const m = new UploadManager({ send, sleep: noSleep })
    m.add([jpg('a.jpg'), jpg('dup.jpg')])
    await m.idle()
    expect(m.getSnapshot().map((i) => i.status)).toEqual(['done', 'duplicate'])
    expect(m.getSnapshot()[0]?.assetId).toBe('asset-1')
  })

  it('never has more than `concurrency` uploads in flight', async () => {
    let active = 0
    let peak = 0
    const send: SendFn = async () => {
      active++
      peak = Math.max(peak, active)
      await new Promise((r) => setTimeout(r, 5))
      active--
      return ok()
    }
    const m = new UploadManager({ send, concurrency: 2, sleep: noSleep })
    m.add(Array.from({ length: 7 }, (_, i) => jpg(`${i}.jpg`)))
    await m.idle()
    expect(peak).toBe(2)
    expect(m.getSnapshot().every((i) => i.status === 'done')).toBe(true)
  })

  it('retries network errors and 5xx, then succeeds', async () => {
    const answers = [() => Promise.reject(new Error('net')), () => Promise.resolve({ status: 503, body: null }), () => Promise.resolve(ok())]
    const send: SendFn = vi.fn(() => answers.shift()!())
    const m = new UploadManager({ send, sleep: noSleep })
    m.add([jpg()])
    await m.idle()
    expect(send).toHaveBeenCalledTimes(3)
    expect(m.getSnapshot()[0]).toMatchObject({ status: 'done', attempts: 3 })
  })

  it('gives up after maxRetries and offers a retry', async () => {
    const send: SendFn = vi.fn(async () => ({ status: 500, body: null }))
    const m = new UploadManager({ send, maxRetries: 2, sleep: noSleep })
    m.add([jpg()])
    await m.idle()
    expect(send).toHaveBeenCalledTimes(3)
    const item = m.getSnapshot()[0]!
    expect(item.status).toBe('error')
    expect(item.permanent).toBeFalsy() // a retry can still help

    ;(send as ReturnType<typeof vi.fn>).mockResolvedValue(ok())
    m.retry(item.id)
    await m.idle()
    expect(m.getSnapshot()[0]?.status).toBe('done')
  })

  it('does not retry refusals that cannot change (415, 413, 409) and marks them permanent', async () => {
    for (const [status, detail] of [[415, 'Only JPEG, PNG and WebP images are supported'], [413, 'File too large'], [409, 'Event is archived']] as const) {
      const send: SendFn = vi.fn(async () => ({ status, body: { detail } }))
      const m = new UploadManager({ send, sleep: noSleep })
      m.add([jpg()])
      await m.idle()
      expect(send).toHaveBeenCalledTimes(1)
      expect(m.getSnapshot()[0]).toMatchObject({ status: 'error', permanent: true, error: detail })
    }
  })

  it('keeps "signed out" retryable (the user can sign in again)', async () => {
    const send: SendFn = async () => ({ status: 401, body: { detail: 'Not authenticated' } })
    const m = new UploadManager({ send, sleep: noSleep })
    m.add([jpg()])
    await m.idle()
    expect(m.getSnapshot()[0]?.permanent).toBeFalsy()
  })

  it('never sends files that fail the precheck', async () => {
    const send = vi.fn<SendFn>(async () => ok())
    const m = new UploadManager({ send, sleep: noSleep })
    m.add([new File(['x'], 'notes.txt', { type: 'text/plain' }), jpg()])
    await m.idle()
    expect(send).toHaveBeenCalledTimes(1)
    expect(m.getSnapshot().map((i) => i.status)).toEqual(['error', 'done'])
    expect(m.getSnapshot()[0]?.permanent).toBe(true)
  })

  it('passes the album/folder target to the sender and reports progress', async () => {
    const seen: unknown[] = []
    const send: SendFn = async (_f, target, onProgress) => {
      seen.push(target)
      onProgress(0.5)
      return ok()
    }
    const m = new UploadManager({ send, sleep: noSleep })
    m.add([jpg()], { albumId: 'alb', folderId: 'fol' })
    await m.idle()
    expect(seen).toEqual([{ albumId: 'alb', folderId: 'fol' }])
  })

  it('tells the owner when each file finishes (to refresh lists)', async () => {
    const onFinished = vi.fn()
    const m = new UploadManager({ send: async () => ok(), sleep: noSleep, onFinished })
    m.add([jpg('a.jpg'), jpg('b.jpg')])
    await m.idle()
    expect(onFinished).toHaveBeenCalledTimes(2)
  })

  it('clearFinished keeps only unfinished items', async () => {
    const m = new UploadManager({ send: async () => ok(), sleep: noSleep })
    m.add([jpg()])
    await m.idle()
    m.clearFinished()
    expect(m.getSnapshot()).toEqual([])
  })
})
