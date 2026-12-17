import type { CSSProperties } from 'react'
import type { BodyFontId, CoverLayout, GalleryLook, HeadingFontId, ModeId, PhotoLayoutId, ThemeId } from '../../api/types'
import { accentVars } from '../guest/theme'
import { FONTS, type FontId } from './fonts'

/** Every colour a gallery page is painted with. All pairs are checked for contrast in the tests. */
export type Palette = {
  paper: string
  surface: string
  line: string
  lineStrong: string
  ink: string
  muted: string
  brand50: string
  brand100: string
  /** button colour (white text on it must stay readable) */
  accent: string
  accentStrong: string
}

export type ThemeDef = {
  id: ThemeId
  label: string
  blurb: string
  /** what the page looks like when the photographer leaves "light or dark" on "theme default" */
  defaultMode: 'light' | 'dark'
  /** the heading family when the photographer leaves it on "theme default"; null = the built-in serif */
  heading: FontId | null
  light: Palette
  dark: Palette
}

/** The look every gallery had before designs existed. Never changes: classic must stay classic. */
export const DEFAULT_LOOK: GalleryLook = {
  theme: 'classic',
  cover_layout: 'full',
  cover_x: 50,
  cover_y: 50,
  headline: null,
  description: null,
  heading_font: 'theme',
  body_font: 'theme',
  accent: null,
  mode: 'theme',
  photo_layout: 'grid',
  allow_layout_switch: true,
  show_date: true,
  show_location: true,
  slideshow: true,
  slideshow_seconds: 5,
  allow_sharing: true,
  featured_collection_ids: [],
}

/** A restrained conference look: cool slate, a clear teal and plain type, for talks, expos and corporate events. */
const CONFERENCE: ThemeDef = {
  id: 'conference',
  label: 'Conference',
  blurb: 'Slate and teal with plain type: made for talks, expos and corporate events (pairs with the Sessions layout).',
  defaultMode: 'light',
  heading: 'inter',
  light: {
    paper: '#f3f6f7',
    surface: '#ffffff',
    line: '#dde4e7',
    lineStrong: '#c3cfd4',
    ink: '#0e1f26',
    muted: '#46585f',
    brand50: '#e3f0f0',
    brand100: '#c5e1e1',
    accent: '#0f6666',
    accentStrong: '#0a4f4f',
  },
  dark: {
    paper: '#0b1418',
    surface: '#111d22',
    line: '#1f2f36',
    lineStrong: '#2f434c',
    ink: '#e8f1f3',
    muted: '#9db3b9',
    brand50: '#14282c',
    brand100: '#1c3a40',
    accent: '#1b7f80',
    accentStrong: '#146465',
  },
}

export const THEMES: ThemeDef[] = [
  {
    id: 'classic',
    label: 'Classic',
    blurb: 'Warm paper and a quiet serif. How every gallery looked before designs.',
    defaultMode: 'light',
    heading: null,
    light: {
      paper: '#faf7f2',
      surface: '#fffdf9',
      line: '#e8e1d6',
      lineStrong: '#d6ccbd',
      ink: '#1f1b16',
      muted: '#675f55',
      brand50: '#f3ebe1',
      brand100: '#e8d8c4',
      accent: '#7a4b2a',
      accentStrong: '#5e3820',
    },
    dark: {
      paper: '#14110e',
      surface: '#1d1914',
      line: '#2e2820',
      lineStrong: '#40382d',
      ink: '#f3ede4',
      muted: '#b5aa9b',
      brand50: '#2a2118',
      brand100: '#3a2d20',
      accent: '#a9623a',
      accentStrong: '#8a4c2a',
    },
  },
  {
    id: 'fine_art',
    label: 'Fine Art',
    blurb: 'A white gallery wall: airy, quiet, with a fine light serif.',
    defaultMode: 'light',
    heading: 'cormorant',
    light: {
      paper: '#fbfaf8',
      surface: '#ffffff',
      line: '#e7e5e0',
      lineStrong: '#d2cfc8',
      ink: '#1a1a1a',
      muted: '#5c5a56',
      brand50: '#f1efea',
      brand100: '#e2dfd7',
      accent: '#7a5c1e',
      accentStrong: '#5f4614',
    },
    dark: {
      paper: '#111111',
      surface: '#1a1a1a',
      line: '#2b2a28',
      lineStrong: '#3c3a37',
      ink: '#f1efe9',
      muted: '#aeaaa2',
      brand50: '#262522',
      brand100: '#34322d',
      accent: '#8f6d22',
      accentStrong: '#735717',
    },
  },
  {
    id: 'cinematic',
    label: 'Cinematic',
    blurb: 'A dark screening room: deep black, warm highlights, bold capitals.',
    defaultMode: 'dark',
    heading: 'oswald',
    light: {
      paper: '#f1efec',
      surface: '#fbfaf8',
      line: '#dfdbd3',
      lineStrong: '#c9c4ba',
      ink: '#18171a',
      muted: '#5a5750',
      brand50: '#e6e2db',
      brand100: '#d6d0c5',
      accent: '#9a5410',
      accentStrong: '#7a420c',
    },
    dark: {
      paper: '#0b0b0d',
      surface: '#151518',
      line: '#26262b',
      lineStrong: '#3a3a41',
      ink: '#f4f1ea',
      muted: '#aaa59b',
      brand50: '#1d1a14',
      brand100: '#2b2518',
      accent: '#a85d17',
      accentStrong: '#8a4a11',
    },
  },
  {
    id: 'modern_corporate',
    label: 'Modern Corporate',
    blurb: 'Clean and confident: cool greys, a clear blue, plain sans-serif type.',
    defaultMode: 'light',
    heading: 'inter',
    light: {
      paper: '#f5f7fa',
      surface: '#ffffff',
      line: '#e1e6ee',
      lineStrong: '#c9d1de',
      ink: '#0f1b2d',
      muted: '#4d5b72',
      brand50: '#e8eef8',
      brand100: '#cfdcf2',
      accent: '#1f5fbf',
      accentStrong: '#174a96',
    },
    dark: {
      paper: '#0d1522',
      surface: '#142033',
      line: '#233149',
      lineStrong: '#344562',
      ink: '#eaf0fa',
      muted: '#9fb0c9',
      brand50: '#1a2a44',
      brand100: '#243a5c',
      accent: '#2f6fd0',
      accentStrong: '#2358a8',
    },
  },
  {
    id: 'wedding_editorial',
    label: 'Wedding Editorial',
    blurb: 'A magazine spread: ivory, dusty rose and an elegant display serif.',
    defaultMode: 'light',
    heading: 'playfair',
    light: {
      paper: '#fbf6ef',
      surface: '#fffcf7',
      line: '#eadfd1',
      lineStrong: '#d9c9b6',
      ink: '#2a211c',
      muted: '#6f6055',
      brand50: '#f5e9e1',
      brand100: '#ead3c6',
      accent: '#9c4f43',
      accentStrong: '#7a3b32',
    },
    dark: {
      paper: '#1a1412',
      surface: '#241b18',
      line: '#382b26',
      lineStrong: '#4b3b34',
      ink: '#f6eee6',
      muted: '#bba99a',
      brand50: '#33231e',
      brand100: '#463028',
      accent: '#a85a4c',
      accentStrong: '#8a463a',
    },
  },
  CONFERENCE,
]

export const themeById = (id: ThemeId): ThemeDef => THEMES.find((t) => t.id === id) ?? THEMES[0]!

export const COVER_LAYOUTS: { id: CoverLayout; label: string; blurb: string }[] = [
  { id: 'full', label: 'Full photo', blurb: 'The cover fills the top, the title sits over it.' },
  { id: 'split', label: 'Split', blurb: 'Title on one side, the cover photo on the other.' },
  { id: 'centered', label: 'Centred', blurb: 'A framed cover photo with the title centred beneath.' },
  { id: 'minimal', label: 'Minimal', blurb: 'No cover photo: just the title, large and calm.' },
]

export const PHOTO_LAYOUTS: { id: PhotoLayoutId; label: string; blurb: string }[] = [
  { id: 'grid', label: 'Grid', blurb: 'Even square tiles.' },
  { id: 'masonry', label: 'Masonry', blurb: 'Photos keep their own shape.' },
  { id: 'editorial', label: 'Editorial', blurb: 'A magazine rhythm: some large, some small (photos are cropped).' },
  { id: 'sessions', label: 'Sessions', blurb: 'Photos grouped under a heading for each album, such as a talk, a stage or a day.' },
]

export const MODES: { id: ModeId; label: string }[] = [
  { id: 'theme', label: 'Theme default' },
  { id: 'light', label: 'Light' },
  { id: 'dark', label: 'Dark' },
]

export const HEADING_LABEL: Record<HeadingFontId, string> = {
  theme: 'Theme default',
  playfair: FONTS.playfair.label,
  cormorant: FONTS.cormorant.label,
  oswald: FONTS.oswald.label,
  source_serif: FONTS.source_serif.label,
  inter: FONTS.inter.label,
}
export const BODY_LABEL: Record<BodyFontId, string> = {
  theme: 'Theme default',
  inter: FONTS.inter.label,
  source_serif: FONTS.source_serif.label,
}

export function resolveMode(look: GalleryLook): 'light' | 'dark' {
  return look.mode === 'theme' ? themeById(look.theme).defaultMode : look.mode
}

export function resolveHeading(look: GalleryLook): FontId | null {
  return look.heading_font === 'theme' ? themeById(look.theme).heading : look.heading_font
}

export function resolveBody(look: GalleryLook): FontId | null {
  return look.body_font === 'theme' ? null : look.body_font
}

const paletteVars = (p: Palette): Record<string, string> => ({
  '--color-paper': p.paper,
  '--color-surface': p.surface,
  '--color-line': p.line,
  '--color-line-strong': p.lineStrong,
  '--color-ink': p.ink,
  '--color-muted': p.muted,
  '--color-brand-50': p.brand50,
  '--color-brand-100': p.brand100,
})

export type GalleryStyle = { attrs: { 'data-theme': ThemeId; 'data-mode': 'light' | 'dark' }; style: CSSProperties }

/**
 * Turn a look into the attributes and CSS variables of `.guest-root`. Classic in light mode paints
 * nothing but the accent (the stylesheet's own values ARE the classic palette), so a gallery nobody
 * designed renders exactly as it did before designs existed. The accent is the photographer's pick,
 * else the workspace brand colour, else the theme's own, and is always darkened until white text on
 * it is readable.
 */
export function galleryStyle(look: GalleryLook | undefined, brandColor: string | null | undefined): GalleryStyle {
  const l = look ?? DEFAULT_LOOK
  const theme = themeById(l.theme)
  const mode = resolveMode(l)
  const vars: Record<string, string> = {}
  if (!(theme.id === 'classic' && mode === 'light')) Object.assign(vars, paletteVars(theme[mode]))
  const custom = l.accent ?? brandColor ?? null
  if (custom) Object.assign(vars, accentVars(custom))
  else if (!(theme.id === 'classic' && mode === 'light')) {
    vars['--g-accent'] = theme[mode].accent
    vars['--g-accent-strong'] = theme[mode].accentStrong
  }
  const heading = resolveHeading(l)
  if (heading) vars['--g-serif'] = FONTS[heading].stack
  const body = resolveBody(l)
  if (body) vars['--g-body'] = FONTS[body].stack
  if (mode === 'dark') {
    vars.colorScheme = 'dark' // native controls and scrollbars follow
    vars['--g-on-ink'] = theme.dark.paper // text on an ink-coloured chip
  }
  return { attrs: { 'data-theme': theme.id, 'data-mode': mode }, style: vars as CSSProperties }
}
