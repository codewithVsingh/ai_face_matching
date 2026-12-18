/** Tiny fetch wrapper. Cookies are same-origin (Vite proxies /api), so `credentials` is default. */

export class ApiError extends Error {
  status: number
  /** machine-readable code when the server sent one, e.g. "password_required" */
  code?: string
  /** extra machine-readable reason, e.g. a rejected selfie: "multiple_faces" */
  reason?: string
  detail: unknown

  constructor(status: number, message: string, detail: unknown, code?: string, reason?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
    this.code = code
    this.reason = reason
  }
}

/** Turn FastAPI's `detail` (string | {code,message,...} | validation list) into one message. */
export function describeDetail(detail: unknown, fallback: string): { message: string; code?: string; reason?: string } {
  if (typeof detail === 'string') return { message: detail }
  if (Array.isArray(detail)) {
    const first = detail[0] as { msg?: string; loc?: unknown[] } | undefined
    const field = first?.loc?.filter((p) => typeof p === 'string' && p !== 'body').join('.')
    return { message: first?.msg ? (field ? `${field}: ${first.msg}` : first.msg) : fallback }
  }
  if (detail && typeof detail === 'object') {
    const d = detail as { code?: string; message?: string; reason?: string }
    return { message: d.message ?? fallback, code: d.code, reason: d.reason }
  }
  return { message: fallback }
}

/** The workspace the portal is currently showing. Sent as X-Workspace-Id so the server scopes lists to it. */
let activeWorkspaceId: string | null = null
export function setActiveWorkspaceId(id: string | null) {
  activeWorkspaceId = id
}
export function getActiveWorkspaceId() {
  return activeWorkspaceId
}

type Options = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  json?: unknown
  body?: BodyInit
  headers?: Record<string, string>
  signal?: AbortSignal
}

/** Set by a screen that can ask for the password again (the admin console). Resolves true once typed. */
let reauthHandler: (() => Promise<boolean>) | null = null
export function setReauthHandler(handler: (() => Promise<boolean>) | null) {
  reauthHandler = handler
}

export async function api<T = void>(path: string, opts: Options = {}): Promise<T> {
  try {
    return await request<T>(path, opts)
  } catch (e) {
    if (e instanceof ApiError && e.code === 'reauth_required' && reauthHandler && (await reauthHandler())) {
      return request<T>(path, opts)
    }
    throw e
  }
}

async function request<T = void>(path: string, opts: Options = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json', ...opts.headers }
  if (activeWorkspaceId && path.startsWith('/api/') && !path.startsWith('/api/guest') && !path.startsWith('/api/invite')) headers['X-Workspace-Id'] = activeWorkspaceId
  let body = opts.body
  if (opts.json !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(opts.json)
  }
  let res: Response
  try {
    res = await fetch(path, { method: opts.method ?? 'GET', headers, body, signal: opts.signal })
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e
    throw new ApiError(0, 'Cannot reach the server. Check your connection and try again.', null)
  }
  if (res.status === 204) return undefined as T
  const text = await res.text()
  let data: unknown = null
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      data = text
    }
  }
  if (!res.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail ?? data
    const { message, code, reason } = describeDetail(detail, `Request failed (${res.status})`)
    throw new ApiError(res.status, message, detail, code, reason)
  }
  return data as T
}

export const isUnauthorized = (e: unknown) => e instanceof ApiError && e.status === 401
/** the host switched guest access off for a while (Phase 18): 503 with the code `guest_paused` */
export const isPaused = (e: unknown) => e instanceof ApiError && e.status === 503 && e.code === 'guest_paused'
