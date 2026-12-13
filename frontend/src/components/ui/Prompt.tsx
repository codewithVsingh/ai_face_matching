import { useState } from 'react'
import type { ReactNode } from 'react'
import { Button } from './Button'
import { Dialog } from './Dialog'
import { TextField } from './Field'
import { Alert } from './Bits'

type PromptProps = {
  open: boolean
  title: string
  label: string
  initial?: string
  confirmLabel?: string
  busy?: boolean
  error?: string | null
  onSubmit: (value: string) => void
  onClose: () => void
}

/** One text box in a dialog: new album, rename folder, ... (the form remounts on every open, so it starts fresh). */
export function PromptDialog({ open, title, label, initial = '', confirmLabel = 'Save', busy, error, onSubmit, onClose }: PromptProps) {
  return (
    <Dialog open={open} onClose={onClose} title={title} size="sm">
      <PromptForm label={label} initial={initial} confirmLabel={confirmLabel} busy={busy} error={error} onSubmit={onSubmit} onClose={onClose} />
    </Dialog>
  )
}

function PromptForm({ label, initial, confirmLabel, busy, error, onSubmit, onClose }: Omit<PromptProps, 'open' | 'title'> & { initial: string; confirmLabel: string }) {
  const [value, setValue] = useState(initial)
  const trimmed = value.trim()
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        if (trimmed) onSubmit(trimmed)
      }}
      className="space-y-3"
    >
      <TextField label={label} value={value} onChange={(e) => setValue(e.target.value)} maxLength={200} autoFocus required />
      {error && <Alert>{error}</Alert>}
      <div className="flex justify-end gap-2 pt-2">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" loading={busy} disabled={!trimmed}>
          {confirmLabel}
        </Button>
      </div>
    </form>
  )
}

type ConfirmProps = {
  open: boolean
  title: string
  children: ReactNode
  confirmLabel: string
  danger?: boolean
  busy?: boolean
  error?: string | null
  onConfirm: () => void
  onClose: () => void
}

export function ConfirmDialog({ open, title, children, confirmLabel, danger, busy, error, onConfirm, onClose }: ConfirmProps) {
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      size="sm"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant={danger ? 'danger' : 'primary'} loading={busy} onClick={onConfirm}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      <div className="space-y-3 text-[15px] text-muted">
        {children}
        {error && <Alert>{error}</Alert>}
      </div>
    </Dialog>
  )
}
