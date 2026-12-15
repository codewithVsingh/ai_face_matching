import { useState } from 'react'
import type { Asset, BulkResult } from '../../api/types'
import { Alert, Button, Dialog } from '../../components/ui'
import { cn } from '../../lib/format'

const TAG_HELP = 'Letters, numbers, spaces, - & . and apostrophes; up to 30 characters. Tags are lower-cased.'
const norm = (t: string) => t.trim().toLowerCase().replace(/\s+/g, ' ')

type TagProps = {
  open: boolean
  /** "edit": the complete tag list of one photo. "bulk": add or remove tags on many photos. */
  mode: 'edit' | 'bulk'
  count: number
  initial?: string[]
  suggestions: string[]
  known: string[]
  busy?: boolean
  error?: string | null
  onClose: () => void
  onSubmit: (tags: string[], op: 'add' | 'remove') => void
}

export function TagDialog(p: TagProps) {
  return (
    <Dialog open={p.open} onClose={p.onClose} title={p.mode === 'edit' ? 'Tags' : `Tag ${p.count} photo${p.count === 1 ? '' : 's'}`} size="sm">
      <TagForm {...p} />
    </Dialog>
  )
}

// mounted only while open, so every opening starts from the photo's current tags
function TagForm({ mode, initial = [], suggestions, known, busy, error, onClose, onSubmit }: TagProps) {
  const [tags, setTags] = useState<string[]>(initial)
  const [text, setText] = useState('')
  const [op, setOp] = useState<'add' | 'remove'>('add')
  const add = (raw: string) => {
    const t = norm(raw)
    if (t && !tags.includes(t)) setTags([...tags, t])
    setText('')
  }
  const pending = norm(text)
  const submit = () => onSubmit(pending && !tags.includes(pending) ? [...tags, pending] : tags, op)
  const offered = [...new Set([...suggestions, ...known])].filter((t) => !tags.includes(t)).slice(0, 12)
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      {mode === 'bulk' && (
        <div role="radiogroup" aria-label="What to do" className="flex gap-3 text-sm">
          {(['add', 'remove'] as const).map((o) => (
            <label key={o} className="flex items-center gap-1.5">
              <input type="radio" name="tag-op" checked={op === o} onChange={() => setOp(o)} /> {o === 'add' ? 'Add these tags' : 'Remove these tags'}
            </label>
          ))}
        </div>
      )}
      <label className="block text-sm font-medium">
        {mode === 'edit' ? 'Add a tag' : 'Tags'}
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ',') {
              e.preventDefault()
              add(text)
            }
          }}
          maxLength={30}
          autoFocus
          className="mt-1 h-11 w-full rounded-lg border border-line-strong bg-surface px-3 text-[15px] font-normal"
          placeholder="e.g. ceremony"
        />
      </label>
      <p className="text-xs text-muted">{TAG_HELP}</p>
      {tags.length > 0 && (
        <ul className="flex flex-wrap gap-1.5" aria-label="Tags">
          {tags.map((t) => (
            <li key={t}>
              <button type="button" onClick={() => setTags(tags.filter((x) => x !== t))} aria-label={`Remove tag ${t}`} className="rounded-full bg-brand-50 px-2.5 py-1 text-xs text-brand-700 hover:bg-brand-100">
                {t} ✕
              </button>
            </li>
          ))}
        </ul>
      )}
      {offered.length > 0 && (
        <div>
          <p className="mb-1 text-xs font-medium text-muted">Ideas</p>
          <ul className="flex flex-wrap gap-1.5">
            {offered.map((t) => (
              <li key={t}>
                <button type="button" onClick={() => add(t)} className="rounded-full border border-line-strong px-2.5 py-1 text-xs hover:bg-ink/5">
                  + {t}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {error && <Alert>{error}</Alert>}
      <div className="flex justify-end gap-2 pt-2">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" loading={busy} disabled={mode === 'bulk' && tags.length === 0 && !pending}>
          {mode === 'edit' ? 'Save tags' : op === 'add' ? 'Add tags' : 'Remove tags'}
        </Button>
      </div>
    </form>
  )
}

/** What happened to each photo when an action did not work for all of them. */
export function OutcomeDialog({ result, names, onClose }: { result: BulkResult | null; names: Map<string, Asset>; onClose: () => void }) {
  return (
    <Dialog open={result !== null} onClose={onClose} title="Some photos were not changed" size="md">
      {result && (
        <div className="space-y-3">
          <p className="text-sm">
            {result.succeeded} of {result.matched} photo{result.matched === 1 ? '' : 's'} done; {result.failed_total} not changed.
          </p>
          <ul className="max-h-64 divide-y divide-line overflow-y-auto rounded-lg border border-line text-sm">
            {result.failed.map((f) => (
              <li key={f.id} className="flex items-start justify-between gap-3 px-3 py-2">
                <span className="min-w-0 truncate font-medium">{names.get(f.id)?.original_filename ?? 'A photo'}</span>
                <span className={cn('shrink-0 text-right text-muted')}>{f.reason}</span>
              </li>
            ))}
          </ul>
          {result.failed_total > result.failed.length && <p className="text-xs text-muted">Showing the first {result.failed.length}.</p>}
          <div className="flex justify-end">
            <Button onClick={onClose}>Close</Button>
          </div>
        </div>
      )}
    </Dialog>
  )
}
