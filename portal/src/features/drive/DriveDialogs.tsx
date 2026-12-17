import { useState } from 'react'
import type { Asset, BulkResult, Collection as GalleryCollection } from '../../api/types'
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

type CollectProps = {
  open: boolean
  count: number
  collections: GalleryCollection[]
  busy?: boolean
  error?: string | null
  onClose: () => void
  onSubmit: (collectionId: string, op: 'add' | 'remove') => void
}

/** Put photos into a hand-picked collection, or take them out. Tag collections fill themselves, so they are not offered. */
export function CollectDialog(p: CollectProps) {
  return (
    <Dialog open={p.open} onClose={p.onClose} title={`Collection: ${p.count} photo${p.count === 1 ? '' : 's'}`} size="sm">
      <CollectForm {...p} />
    </Dialog>
  )
}

function CollectForm({ collections, busy, error, onClose, onSubmit }: CollectProps) {
  const pickable = collections.filter((c) => c.kind === 'manual')
  const [id, setId] = useState(pickable[0]?.id ?? '')
  const [op, setOp] = useState<'add' | 'remove'>('add')
  if (pickable.length === 0)
    return (
      <div className="space-y-3 text-sm">
        <p>There is no collection you can add photos to yet. Create one under Collections first (a tag collection fills itself from tags).</p>
        <div className="flex justify-end">
          <Button onClick={onClose}>Close</Button>
        </div>
      </div>
    )
  const chosen = pickable.find((c) => c.id === id)
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault()
        if (id) onSubmit(id, op)
      }}
    >
      <div role="radiogroup" aria-label="What to do" className="flex gap-3 text-sm">
        {(['add', 'remove'] as const).map((o) => (
          <label key={o} className="flex items-center gap-1.5">
            <input type="radio" name="coll-op" checked={op === o} onChange={() => setOp(o)} /> {o === 'add' ? 'Add to' : 'Remove from'}
          </label>
        ))}
      </div>
      <label className="block text-sm font-medium">
        Collection
        <select value={id} onChange={(e) => setId(e.target.value)} className="select-control mt-1 h-11 w-full rounded-lg border border-line-strong bg-surface pl-3 pr-9 text-[15px] font-normal">
          {pickable.map((c) => (
            <option key={c.id} value={c.id}>
              {c.title}
              {c.private ? ' (private)' : ''}
            </option>
          ))}
        </select>
      </label>
      {chosen?.private && (
        <p className="rounded-lg bg-amber-50 p-2 text-xs text-amber-900">
          This collection is private: photos added to it disappear from every link except one made for this collection.
        </p>
      )}
      {error && <Alert>{error}</Alert>}
      <div className="flex justify-end gap-2 pt-2">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" loading={busy} disabled={!id}>
          {op === 'add' ? 'Add photos' : 'Remove photos'}
        </Button>
      </div>
    </form>
  )
}
