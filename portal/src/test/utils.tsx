import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router'
import { vi } from 'vitest'
import { ToastProvider } from '../components/ui'

export function renderApp(ui: ReactElement, route = '/') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  )
}

type Reply = { status?: number; body?: unknown }
type Handler = Reply | ((req: { url: string; method: string; body: unknown; headers: Record<string, string> }) => Reply)

/** Replace global fetch with a table of "METHOD /path" -> reply. Records every call. */
export function mockFetch(routes: Record<string, Handler>) {
  const calls: { key: string; body: unknown; headers: Record<string, string> }[] = []
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input.toString()
    const method = (init?.method ?? 'GET').toUpperCase()
    const path = url.split('?')[0]
    const key = `${method} ${path}`
    const headers = (init?.headers ?? {}) as Record<string, string>
    calls.push({ key, body: init?.body, headers })
    const h = routes[key]
    if (!h) return new Response(JSON.stringify({ detail: `unmocked ${key}` }), { status: 599 })
    const r = typeof h === 'function' ? h({ url, method, body: init?.body, headers }) : h
    const status = r.status ?? 200
    return new Response(status === 204 ? null : JSON.stringify(r.body ?? {}), { status })
  })
  vi.stubGlobal('fetch', fn)
  return { calls, fn }
}
