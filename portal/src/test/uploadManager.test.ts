import { describe, expect, it, vi } from 'vitest'
import { MAX_FILE_BYTES, UploadManager, looksLikePhoto, precheck } from '../features/upload/uploadManager'
import type { SendFn } from '../features/upload/uploadManager'

const jpg = (name = 'a.jpg', size = 10) => new File([new Uint8Array(size)], name, { type: 'image/jpeg' })
const noSleep = () => Promise.resolve()
const ok = (extra: object = {}) => ({ status: 201, body: { id: 'asset-1', ...extra } })

describe('precheck', () => {
  it('accepts jpeg/png/webp', () => {
    for (const t of ['image/jpeg', 'image/png', 'image/webp'])
      expect(precheck(new File(['x'], 'p', { type: t }))).toBeNull()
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

describe('UploadManager: the same file twice', () => {
  const stamped = (name: string, lastModified: number, size = 10) =>
    new File([new Uint8Array(size)], name, { type: 'image/jpeg', lastModified })

  it('does not add a second row for a file that is already waiting, and says how many it skipped', async () => {
    let release: () => void = () => {}
    const gate = new Promise<void>((r) => {
      release = r
    })
    const sent: string[] = []
    const send: SendFn = async (file) => {
      sent.push(file.name)
      await gate
      return ok()
    }
    const m = new UploadManager({ send, concurrency: 1, sleep: noSleep })
    expect(m.add([stamped('a.jpg', 1), stamped('b.jpg', 1)], { albumId: 'x' })).toEqual({ added: 2, skipped: 0 })
    // the same two files chosen again while the first is uploading and the second is waiting
    expect(m.add([stamped('a.jpg', 1), stamped('b.jpg', 1)], { albumId: 'x' })).toEqual({ added: 0, skipped: 2 })
    expect(m.getSnapshot()).toHaveLength(2)
    // a different place, a different timestamp or another size are different files
    expect(m.add([stamped('a.jpg', 1)], { albumId: 'y' })).toEqual({ added: 1, skipped: 0 })
    expect(m.add([stamped('a.jpg', 2)], { albumId: 'x' })).toEqual({ added: 1, skipped: 0 })
    expect(m.add([stamped('a.jpg', 1, 11)], { albumId: 'x' })).toEqual({ added: 1, skipped: 0 })
    release()
    await m.idle()
    expect(m.getSnapshot()).toHaveLength(5)
    expect(sent.filter((n) => n === 'a.jpg').length).toBe(4)
  })

  it('lets a finished or cancelled file be added again, and cancelling one row never cancels another', async () => {
    let release: () => void = () => {}
    const gate = new Promise<void>((r) => {
      release = r
    })
    const send: SendFn = async (file, _target, _progress, ctx) => {
      if (file.name === 'slow.jpg' && !ctx?.signal?.aborted) {
        await Promise.race([
          gate,
          new Promise((_, reject) => ctx?.signal?.addEventListener('abort', () => reject(new Error('aborted')))),
        ])
      }
      return ok()
    }
    const m = new UploadManager({ send, concurrency: 1, sleep: noSleep })
    m.add([stamped('done.jpg', 1)])
    await m.idle()
    expect(m.add([stamped('done.jpg', 1)])).toEqual({ added: 1, skipped: 0 }) // finished: allowed again
    await m.idle()
    m.add([stamped('slow.jpg', 1)])
    const slow = m.getSnapshot().find((i) => i.name === 'slow.jpg')!
    m.cancel(slow.id)
    expect(m.add([stamped('slow.jpg', 1)])).toEqual({ added: 1, skipped: 0 }) // cancelled: allowed again
    release()
    await m.idle()
    const rows = m.getSnapshot().filter((i) => i.name === 'slow.jpg')
    expect(rows.map((r) => r.status).sort()).toEqual(['canceled', 'done'])
  })
})

describe('UploadManager', () => {
  it('keeps each queued batch in its chosen album even after the dropdown changes', async () => {
    let release: () => void = () => {}
    const first = new Promise<void>((resolve) => {
      release = resolve
    })
    const destinations: { name: string; albumId?: string | null }[] = []
    const send: SendFn = async (file, target) => {
      destinations.push({ name: file.name, albumId: target.albumId })
      if (file.name === 'first.jpg') await first
      return ok()
    }
    const manager = new UploadManager({ send, concurrency: 1, sleep: noSleep })
    const target = { albumId: 'ceremony' }
    manager.add([jpg('first.jpg'), jpg('queued.jpg')], target)
    target.albumId = 'changed-outside'
    manager.add([jpg('later.jpg')], { albumId: 'reception' })
    release()
    await manager.idle()
    expect(destinations).toEqual([
      { name: 'first.jpg', albumId: 'ceremony' },
      { name: 'queued.jpg', albumId: 'ceremony' },
      { name: 'later.jpg', albumId: 'reception' },
    ])
  })
  it('uploads files and reports done / duplicate', async () => {
    const send: SendFn = vi.fn(async (f) =>
      f.name === 'dup.jpg' ? { status: 200, body: { id: 'x', duplicate: true } } : ok(),
    )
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
    const answers = [
      () => Promise.reject(new Error('net')),
      () => Promise.resolve({ status: 503, body: null }),
      () => Promise.resolve(ok()),
    ]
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
    for (const [status, detail] of [
      [415, 'Only JPEG, PNG and WebP images are supported'],
      [413, 'File too large'],
      [409, 'Event is archived'],
    ] as const) {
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

describe('UploadManager: pause, resume, cancel', () => {
  /** A sender that stays "in flight" until released, and obeys the abort signal like the real one. */
  function blockingSender() {
    const releases: Array<() => void> = []
    const send: SendFn = (_f, _t, onProgress, ctx) =>
      new Promise((resolve, reject) => {
        ctx?.onSession?.('sess-' + (releases.length + 1))
        onProgress(0.4)
        releases.push(() => resolve(ok()))
        ctx?.signal?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')))
      })
    return { send: vi.fn(send), release: (i = releases.length - 1) => releases[i]?.() }
  }
  const tick = () => new Promise((r) => setTimeout(r, 0))

  it('pausing a waiting file keeps it out of the queue until resumed', async () => {
    const send = vi.fn<SendFn>(async () => ok())
    const m = new UploadManager({ send, concurrency: 1, sleep: noSleep })
    m.add([jpg('a.jpg'), jpg('b.jpg')])
    m.pause(m.getSnapshot()[1]!.id) // b is still queued behind a
    await tick()
    await m.idle()
    expect(m.getSnapshot().map((i) => i.status)).toEqual(['done', 'paused'])
    m.resume(m.getSnapshot()[1]!.id)
    await m.idle()
    expect(m.getSnapshot().map((i) => i.status)).toEqual(['done', 'done'])
  })

  it('pausing a file in flight aborts the transfer, does not retry it, and resume sends it again', async () => {
    const b = blockingSender()
    const m = new UploadManager({ send: b.send, sleep: noSleep })
    m.add([jpg()])
    await tick()
    const id = m.getSnapshot()[0]!.id
    expect(m.getSnapshot()[0]).toMatchObject({ status: 'uploading', sessionId: 'sess-1', progress: 0.4 })
    m.pause(id)
    await tick()
    expect(m.getSnapshot()[0]).toMatchObject({ status: 'paused', sessionId: 'sess-1' })
    expect(b.send).toHaveBeenCalledTimes(1) // an abort is not a failure to retry
    m.resume(id)
    await tick()
    expect(b.send).toHaveBeenCalledTimes(2)
    b.release()
    await m.idle()
    expect(m.getSnapshot()[0]?.status).toBe('done')
  })

  it('a paused file does not count as busy (leaving the page does not lose it: it resumes server-side)', async () => {
    const b = blockingSender()
    const m = new UploadManager({ send: b.send, sleep: noSleep })
    m.add([jpg()])
    await tick()
    expect(m.busy).toBe(true)
    m.pause(m.getSnapshot()[0]!.id)
    await tick()
    expect(m.busy).toBe(false)
  })

  it('cancelling tells the server to free the upload', async () => {
    const b = blockingSender()
    const cancel = vi.fn(async () => {})
    const m = new UploadManager({ send: b.send, cancel, sleep: noSleep })
    m.add([jpg()])
    await tick()
    m.cancel(m.getSnapshot()[0]!.id)
    await tick()
    expect(m.getSnapshot()[0]?.status).toBe('canceled')
    expect(cancel).toHaveBeenCalledWith('sess-1')
    expect(b.send).toHaveBeenCalledTimes(1)
  })

  it('cancelling a file that has not started needs no server call', async () => {
    const cancel = vi.fn(async () => {})
    const b = blockingSender()
    const m = new UploadManager({ send: b.send, cancel, concurrency: 1, sleep: noSleep })
    m.add([jpg('a.jpg'), jpg('b.jpg')])
    await tick()
    m.cancel(m.getSnapshot()[1]!.id)
    expect(m.getSnapshot()[1]?.status).toBe('canceled')
    expect(cancel).not.toHaveBeenCalled()
    b.release()
    await m.idle()
    expect(b.send).toHaveBeenCalledTimes(1)
  })

  it('does not interrupt a file the server is already committing', async () => {
    let finish: () => void = () => {}
    const send: SendFn = (_f, _t, _p, ctx) =>
      new Promise((resolve) => {
        ctx?.onStage?.('verifying')
        finish = () => resolve(ok())
      })
    const m = new UploadManager({ send, sleep: noSleep })
    m.add([jpg()])
    await tick()
    expect(m.getSnapshot()[0]?.status).toBe('verifying')
    m.pause(m.getSnapshot()[0]!.id)
    expect(m.getSnapshot()[0]?.status).toBe('verifying')
    expect(m.busy).toBe(true)
    finish()
    await m.idle()
    expect(m.getSnapshot()[0]?.status).toBe('done')
  })

  it('pauseAll / resumeAll act on every file', async () => {
    const b = blockingSender()
    const m = new UploadManager({ send: b.send, concurrency: 1, sleep: noSleep })
    m.add([jpg('a.jpg'), jpg('b.jpg')])
    await tick()
    m.pauseAll()
    await tick()
    expect(m.getSnapshot().map((i) => i.status)).toEqual(['paused', 'paused'])
    m.resumeAll()
    await tick()
    b.release()
    await tick()
    b.release()
    await m.idle()
    expect(m.getSnapshot().map((i) => i.status)).toEqual(['done', 'done'])
  })
})

describe('UploadManager: messages and folders', () => {
  it('shows the message of an object-shaped error (quota, limits)', async () => {
    const send: SendFn = async () => ({
      status: 413,
      body: { detail: { code: 'quota_exceeded', message: 'Not enough storage left in this workspace.' } },
    })
    const m = new UploadManager({ send, sleep: noSleep })
    m.add([jpg()])
    await m.idle()
    expect(m.getSnapshot()[0]).toMatchObject({
      status: 'error',
      permanent: true,
      error: 'Not enough storage left in this workspace.',
    })
  })

  it('a 429 is retryable (slow down), not permanent', async () => {
    const send: SendFn = async () => ({ status: 429, body: { detail: { code: 'too_many_pending_uploads', message: 'Wait.' } } })
    const m = new UploadManager({ send, sleep: noSleep })
    m.add([jpg()])
    await m.idle()
    expect(m.getSnapshot()[0]?.permanent).toBeFalsy()
  })

  it('hands the folder path of a folder import to the sender, and marks uploaded photos as processing', async () => {
    const seen: (string | undefined)[] = []
    const send: SendFn = async (_f, _t, _p, ctx) => {
      seen.push(ctx?.relativePath)
      return ok()
    }
    const m = new UploadManager({ send, sleep: noSleep })
    const f = jpg('IMG_1.jpg')
    Object.defineProperty(f, 'webkitRelativePath', { value: 'Day 1/Stage/IMG_1.jpg' })
    m.add([f, jpg('loose.jpg')])
    await m.idle()
    expect(seen).toEqual(['Day 1/Stage/IMG_1.jpg', undefined])
    expect(m.getSnapshot()[0]).toMatchObject({ relativePath: 'Day 1/Stage/IMG_1.jpg', processing: 'pending' })
    m.setProcessing('asset-1', 'ready')
    expect(m.getSnapshot().find((i) => i.assetId === 'asset-1')?.processing).toBe('ready')
  })

  it('a folder import skips clutter silently but still reports unsupported photos', () => {
    expect(looksLikePhoto(new File(['x'], 'IMG.jpg', { type: 'image/jpeg' }))).toBe(true)
    expect(looksLikePhoto(new File(['x'], 'IMG.HEIC', { type: '' }))).toBe(true)
    expect(looksLikePhoto(new File(['x'], 'IMG.CR3', { type: '' }))).toBe(true)
    expect(looksLikePhoto(new File(['x'], '.DS_Store', { type: '' }))).toBe(false)
    expect(looksLikePhoto(new File(['x'], 'Thumbs.db', { type: '' }))).toBe(false)
    expect(looksLikePhoto(new File(['x'], 'notes.txt', { type: 'text/plain' }))).toBe(false)
  })
})
