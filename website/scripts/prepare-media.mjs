// Rebuilds public/media/*.webp from the full-resolution originals in assets/source/.
//
// Every tile on the site is a crop of one of three synthetic scenes. The crop windows below were
// matched against the EventLens V4 design's small crops, so the framing is identical but the pixels
// come from the originals (the design shipped them at 111-514px wide, which looked soft and, for the
// celebration tile, had a UI heart icon baked into the pixels).
//
// Run from website/:  node scripts/prepare-media.mjs
// Uses the Sharp copy that Astro already depends on; adds no dependency and calls no service.
// Sharp drops source metadata (EXIF/GPS) by default.
import fs from 'node:fs/promises'
import path from 'node:path'
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const sharp = require(require.resolve('sharp', { paths: [path.dirname(require.resolve('astro'))] }))
const root = path.resolve('.')

// source scene -> { output name: crop window in source pixels, longest output edge }
const CROPS = {
  conference: {
    'conference-1': { x: 132, y: 3, w: 1272, h: 1009, max: 900 },
    'conference-2': { x: 129, y: 92, w: 531, h: 865, max: 700 },
    'conference-3': { x: 528, y: 0, w: 510, h: 725, max: 700 },
    'conference-4': { x: 962, y: 43, w: 442, h: 753, max: 700 },
    'conference-5': { x: 258, y: 329, w: 1010, h: 641, max: 800 },
    'portrait-a': { x: 187, y: 114, w: 267, h: 267, max: 288 },
    'portrait-b': { x: 706, y: 114, w: 234, h: 234, max: 288 },
    'portrait-c': { x: 1164, y: 154, w: 243, h: 243, max: 288 },
  },
  photographer: {
    'photographer-1': { x: 126, y: 0, w: 1278, h: 1019, max: 900 },
    'photographer-2': { x: 288, y: 0, w: 845, h: 907, max: 700 },
    'photographer-3': { x: 427, y: 335, w: 857, h: 683, max: 800 },
  },
  celebration: {
    'celebration-1': { x: 0, y: 153, w: 1122, h: 1092, max: 900 },
  },
}
// the design also references the uncropped-looking "hero" files; they are the same framing as the -1 files
const ALIASES = { conference: 'conference-1', photographer: 'photographer-1', celebration: 'celebration-1' }

const outDir = path.join(root, 'public/media')
await fs.mkdir(outDir, { recursive: true })
const report = []
for (const [scene, crops] of Object.entries(CROPS)) {
  const source = path.join(root, 'assets/source', `${scene}.png`)
  for (const [name, c] of Object.entries(crops)) {
    const scale = Math.min(1, c.max / Math.max(c.w, c.h))
    const w = Math.round(c.w * scale), h = Math.round(c.h * scale)
    const file = path.join(outDir, `${name}.webp`)
    await sharp(source).extract({ left: c.x, top: c.y, width: c.w, height: c.h }).resize(w, h, { kernel: 'lanczos3' }).webp({ quality: 80, effort: 5 }).toFile(file)
    report.push({ file: `public/media/${name}.webp`, width: w, height: h, bytes: (await fs.stat(file)).size })
  }
}
for (const [alias, target] of Object.entries(ALIASES)) await fs.copyFile(path.join(outDir, `${target}.webp`), path.join(outDir, `${alias}.webp`))
console.table(report)
console.log('total bytes', report.reduce((n, r) => n + r.bytes, 0))
