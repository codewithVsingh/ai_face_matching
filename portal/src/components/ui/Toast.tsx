import { createContext, useCallback, useContext, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { cn } from '../../lib/format'

type Kind = 'success' | 'error' | 'info'
type Item = { id: number; kind: Kind; message: string }
type Api = { show: (message: string, kind?: Kind) => void }

const ToastContext = createContext<Api | null>(null)
let nextId = 1

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Item[]>([])
  const show = useCallback((message: string, kind: Kind = 'info') => {
    const id = nextId++
    setItems((xs) => [...xs, { id, kind, message }])
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), kind === 'error' ? 8000 : 4000)
  }, [])
  const api = useMemo(() => ({ show }), [show])

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div
        role="status"
        aria-live="polite"
        className="pointer-events-none fixed inset-x-0 bottom-4 z-[100] flex flex-col items-center gap-2 px-4"
      >
        {items.map((t) => (
          <div
            key={t.id}
            className={cn(
              'pointer-events-auto max-w-md rounded-lg px-4 py-3 text-sm shadow-lg',
              t.kind === 'error' && 'bg-rose-700 text-white',
              t.kind === 'success' && 'bg-sage-700 text-white',
              t.kind === 'info' && 'bg-ink text-white',
            )}
          >
            {t.message}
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
