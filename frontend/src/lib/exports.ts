import type { ExportItem } from '../api/types'

/** A ZIP that is still being built: the page keeps polling while any is. */
export const isBusy = (e: ExportItem) => e.state === 'queued' || e.state === 'running'
