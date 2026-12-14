import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, describeDetail } from '../api/http'
import { mockFetch } from './utils'

afterEach(() => vi.unstubAllGlobals())

describe('describeDetail', () => {
  it('handles plain strings', () => {
    expect(describeDetail('Nope', 'x')).toEqual({ message: 'Nope' })
  })
  it('keeps machine-readable code and reason from object details', () => {
    expect(describeDetail({ code: 'selfie_rejected', reason: 'no_face', message: 'No face found' }, 'x')).toEqual({
      message: 'No face found',
      code: 'selfie_rejected',
      reason: 'no_face',
    })
  })
  it('summarises FastAPI validation lists with the field name', () => {
    const d = [{ loc: ['body', 'password'], msg: 'String should have at least 10 characters' }]
    expect(describeDetail(d, 'x').message).toBe('password: String should have at least 10 characters')
  })
  it('falls back for unknown shapes', () => {
    expect(describeDetail(null, 'fallback').message).toBe('fallback')
  })
})

describe('api()', () => {
  it('returns parsed JSON and sends JSON bodies', async () => {
    const m = mockFetch({ 'POST /api/x': { status: 201, body: { id: '1' } } })
    const out = await api<{ id: string }>('/api/x', { method: 'POST', json: { a: 1 } })
    expect(out).toEqual({ id: '1' })
    expect(m.calls[0]?.body).toBe('{"a":1}')
    expect(m.calls[0]?.headers['Content-Type']).toBe('application/json')
  })
  it('returns undefined for 204', async () => {
    mockFetch({ 'DELETE /api/x': { status: 204 } })
    expect(await api('/api/x', { method: 'DELETE' })).toBeUndefined()
  })
  it('turns error responses into ApiError with status, code and reason', async () => {
    mockFetch({ 'POST /api/s': { status: 422, body: { detail: { code: 'selfie_rejected', reason: 'multiple_faces', message: 'More than one face' } } } })
    const err = await api('/api/s', { method: 'POST' }).catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 422, code: 'selfie_rejected', reason: 'multiple_faces', message: 'More than one face' })
  })
  it('reports a network failure as status 0 with a human message', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    const err = await api('/api/x').catch((e) => e)
    expect(err).toMatchObject({ status: 0 })
    expect(err.message).toMatch(/reach the server/i)
  })
})
