import type { Asset } from '../api/types'

/**
 * Faces the quality gate rejected (too small, blurry, turned away) are detected but not searchable.
 * Showing only "0 faces" on a group shot would hide that, so the gap is stated plainly.
 */
export function faceSummary(asset: Pick<Asset, 'faces_detected' | 'faces_indexed'>) {
  const indexed = asset.faces_indexed ?? 0
  const detected = Math.max(asset.faces_detected ?? indexed, indexed)
  const plural = (n: number) => `${n} face${n === 1 ? '' : 's'}`
  if (detected > indexed) {
    return {
      short: `${indexed} of ${detected} faces`,
      long: `${indexed} of ${detected} faces can be matched; the others are too small or unclear`,
      partial: true,
    }
  }
  return { short: plural(indexed), long: `${plural(indexed)} can be matched`, partial: false }
}
