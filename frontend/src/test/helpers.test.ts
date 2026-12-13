import { describe, expect, it } from 'vitest'
import { fitWithin, selfieAdvice } from '../features/selfie/imageUtils'
import { buildTree, flattenTree } from '../lib/folders'
import { gridLayout } from '../components/PhotoGrid'
import { faceSummary } from '../lib/faces'
import { formatBytes } from '../lib/format'
import type { Folder } from '../api/types'

describe('gridLayout', () => {
  it('fits as many columns as the width allows and keeps tiles square-sized', () => {
    const { cols, tile } = gridLayout(1000, 168, 8)
    expect(cols).toBe(5)
    expect(tile).toBeCloseTo((1000 - 8 * 4) / 5)
  })
  it('never goes below two columns, even on a tiny screen', () => {
    expect(gridLayout(200, 168, 8).cols).toBe(2)
  })
  it('is safe for a zero-width container', () => {
    expect(gridLayout(0, 168, 8).tile).toBeGreaterThanOrEqual(0)
  })
})

describe('fitWithin', () => {
  it('shrinks the long side to the limit and keeps the aspect ratio', () => {
    expect(fitWithin(4000, 3000, 1280)).toEqual({ width: 1280, height: 960 })
    expect(fitWithin(3000, 4000, 1280)).toEqual({ width: 960, height: 1280 })
  })
  it('never upscales', () => {
    expect(fitWithin(640, 480, 1280)).toEqual({ width: 640, height: 480 })
  })
})

describe('selfieAdvice', () => {
  it.each(['no_face', 'multiple_faces', 'low_quality', 'bad_image'])('has guidance for %s', (reason) => {
    expect(selfieAdvice(reason, 'Server said so.').length).toBeGreaterThan(20)
  })
  it('passes unknown messages through', () => {
    expect(selfieAdvice('weird', 'Server said so.')).toBe('Server said so.')
  })
})

const f = (id: string, name: string, parent: string | null, depth = 1): Folder => ({ id, album_id: 'a', parent_id: parent, name, depth })

describe('folder tree', () => {
  const flat = [f('3', 'Zebra', null), f('1', 'Rings', null), f('2', 'Vows', '1', 2), f('4', 'Alpha', '1', 2)]
  it('nests children under parents and sorts siblings by name', () => {
    const tree = buildTree(flat)
    expect(tree.map((n) => n.name)).toEqual(['Rings', 'Zebra'])
    expect(tree[0]?.children.map((n) => n.name)).toEqual(['Alpha', 'Vows'])
  })
  it('flattens depth-first with indentation levels', () => {
    expect(flattenTree(buildTree(flat)).map((x) => `${x.depth}:${x.folder.name}`)).toEqual(['0:Rings', '1:Alpha', '1:Vows', '0:Zebra'])
  })
})

describe('formatBytes', () => {
  it('uses sensible units', () => {
    expect(formatBytes(500)).toBe('500 B')
    expect(formatBytes(2048)).toBe('2 KB')
    expect(formatBytes(5 * 1024 * 1024)).toBe('5.0 MB')
  })
})

describe('faceSummary', () => {
  it('states the gap when faces were detected but could not be indexed', () => {
    const s = faceSummary({ faces_detected: 4, faces_indexed: 0 })
    expect(s.short).toBe('0 of 4 faces')
    expect(s.partial).toBe(true)
    expect(s.long).toContain('too small or unclear')
  })
  it('stays a plain count when everything detected was indexed', () => {
    expect(faceSummary({ faces_detected: 1, faces_indexed: 1 })).toMatchObject({ short: '1 face', partial: false })
    expect(faceSummary({ faces_detected: 0, faces_indexed: 0 })).toMatchObject({ short: '0 faces', partial: false })
  })
  it('tolerates a missing detected count', () => {
    expect(faceSummary({ faces_detected: null, faces_indexed: 3 })).toMatchObject({ short: '3 faces', partial: false })
  })
})
