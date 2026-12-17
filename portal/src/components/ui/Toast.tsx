import { createContext, useCallback, useContext, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { cn } from '../../lib/format'
import { Icon } from './Icon'

type Kind = 'success' | 'error' | 'info'
type Item = { id: number; kind: Kind; message: string }
type Api = { show: (message: string, kind?: Kind) => void }

const ToastContext = createContext<Api | null>(null)
let nextId = 1

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Item[]>([])
  const dismiss = useCallback((id: number) => {
    setItems((xs) => xs.filter((x) => x.id !== id))
  }, [])
  const show = useCallback(
    (message: string, kind: Kind = 'info') => {
      const id = nextId++
      setItems((xs) => [...xs, { id, kind, message }])
      setTimeout(() => dismiss(id), kind === 'error' ? 8000 : 4000)
    },
    [dismiss],
  )
  const api = useMemo(() => ({ show }), [show])

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div
        role="status"
        aria-live="polite"
        className="pointer-events-none fixed right-5 top-5 z-[100] flex max-w-md flex-col items-end gap-2"
      >
        {items.map((t) => (
          <div
            key={t.id}
            className={cn(
              'pointer-events-auto flex items-center gap-2.5 rounded-xl px-4 py-3 text-sm font-medium shadow-lg ring-1 ring-black/10',
              t.kind === 'error' && 'bg-rose-700 text-white',
              t.kind === 'success' && 'bg-[#15803d] text-white',
              t.kind === 'info' && 'bg-ink text-white',
            )}
          >
            {t.kind === 'success' && <Icon name="check" className="size-4 shrink-0 text-emerald-100" />}
            <span>{t.message}</span>
            <button
              type="button"
              aria-label="Dismiss notification"
              onClick={() => dismiss(t.id)}
              className="ml-1 inline-grid size-5 shrink-0 place-items-center rounded text-white/80 hover:bg-white/15 hover:text-white"
            >
              <Icon name="close" className="size-3.5" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast() {
  const ctx = useContext(ToastContext)
  if (!ctx) throw new Error('useToast needs <ToastProvider>')
  return ctx
}
