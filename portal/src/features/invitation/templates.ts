import type { CSSProperties } from 'react'
import type { InvitationContent, InvitationCoverLayout, InvitationTemplate, ModeId } from '../../api/types'
import { FONTS, type FontId } from '../gallery/fonts'
import { accentVars } from '../guest/theme'

/** Every colour an invitation page is painted with. All pairs that carry text are checked for contrast in the tests. */
export type InvitationPalette = {
  paper: string
  surface: string
  line: string
  ink: string
  muted: string
  /** a tinted band behind the schedule and the details */
  soft: string
  /** button colour: white text on it stays readable, and it is at least 3:1 against the paper (large display text) */
  accent: string
  accentStrong: string
}

export type InvitationTemplateDef = {
  id: InvitationTemplate
  label: string
  blurb: string
  defaultMode: 'light' | 'dark'
  /** the heading family when the host leaves it on "template default" */
  heading: FontId
  light: InvitationPalette
  dark: InvitationPalette
}

export const TEMPLATES: InvitationTemplateDef[] = [
  {
    id: 'wedding',
    label: 'Wedding',
    blurb: 'Ivory paper, dusty rose and a fine, light serif.',
    defaultMode: 'light',
    heading: 'cormorant',
    light: {
      paper: '#fbf6ef',
      surface: '#fffdf8',
      line: '#e6d9c8',
      ink: '#2b2320',
      muted: '#675a51',
      soft: '#f3e8dc',
      accent: '#9c4f43',
      accentStrong: '#7a3b32',
    },
    dark: {
      paper: '#1a1412',
      surface: '#241b18',
      line: '#3b2d27',
      ink: '#f6eee6',
      muted: '#c2b1a3',
      soft: '#2e211d',
      accent: '#a5584b',
      accentStrong: '#8a4539',
    },
  },
  {
    id: 'celebration',
    label: 'Birthday and celebration',
    blurb: 'Warm and festive: cream, coral and a friendly display serif.',
    defaultMode: 'light',
    heading: 'playfair',
    light: {
      paper: '#fff8ee',
      surface: '#fffefb',
      line: '#f0dfc6',
      ink: '#2d1f33',
      muted: '#645269',
      soft: '#fdeccd',
      accent: '#bf3f2c',
      accentStrong: '#992f20',
    },
    dark: {
      paper: '#1e1424',
      surface: '#2a1c32',
      line: '#44304f',
      ink: '#faf1e6',
      muted: '#cbb8d2',
      soft: '#36233f',
      accent: '#c4432f',
      accentStrong: '#a03323',
    },
  },
  {
    id: 'corporate',
    label: 'Corporate',
    blurb: 'Clean and confident: cool greys, a clear blue, plain sans-serif type.',
    defaultMode: 'light',
    heading: 'inter',
    light: {
      paper: '#f5f7fa',
      surface: '#ffffff',
      line: '#dce2ec',
      ink: '#0f1b2d',
      muted: '#475670',
      soft: '#e8eef8',
      accent: '#1f5fbf',
      accentStrong: '#174a96',
    },
    dark: {
      paper: '#0d1522',
      surface: '#142033',
      line: '#26344c',
      ink: '#eaf0fa',
      muted: '#a3b3cb',
      soft: '#1a2a44',
      accent: '#2f6fd0',
      accentStrong: '#2358a8',
    },
  },
  {
    id: 'conference',
    label: 'Conference',
    blurb: 'A dark programme: deep navy, teal highlights and bold capitals.',
    defaultMode: 'dark',
    heading: 'oswald',
    light: {
      paper: '#eef3f5',
      surface: '#fbfdfd',
      line: '#d3dde1',
      ink: '#0c1a22',
      muted: '#44585f',
      soft: '#dcebee',
      accent: '#0b6b7a',
      accentStrong: '#08515d',
    },
    dark: {
      paper: '#0a1620',
      surface: '#112331',
      line: '#1f3a4c',
      ink: '#e9f3f6',
      muted: '#9fb9c4',
      soft: '#0f2a38',
      accent: '#0e7c8c',
      accentStrong: '#0a6573',
    },
  },
]

export const templateById = (id: InvitationTemplate): InvitationTemplateDef => TEMPLATES.find((t) => t.id === id) ?? TEMPLATES[0]!

export const COVER_LAYOUTS: { id: InvitationCoverLayout; label: string; blurb: string }[] = [
  { id: 'full', label: 'Full photo', blurb: 'The cover photo fills the top and the title sits over it.' },
  { id: 'split', label: 'Split', blurb: 'The title on one side, the cover photo on the other.' },
  { id: 'minimal', label: 'Minimal', blurb: 'No photo at the top: just the title, large and calm.' },
]

export const MODES: { id: ModeId; label: string }[] = [
  { id: 'theme', label: 'Template default' },
  { id: 'light', label: 'Light' },
  { id: 'dark', label: 'Dark' },
]

export type LookInput = Pick<InvitationContent, 'template' | 'mode' | 'heading_font' | 'accent'>

export function resolveMode(look: Pick<InvitationContent, 'template' | 'mode'>): 'light' | 'dark' {
  return look.mode === 'theme' ? templateById(look.template).defaultMode : look.mode
}

export function resolveHeading(look: Pick<InvitationContent, 'template' | 'heading_font'>): FontId {
  return look.heading_font === 'theme' ? templateById(look.template).heading : look.heading_font
}

/**
 * The attributes and CSS variables of `.iv-root` for a look. The host's accent colour (if any) is darkened
 * until white text on it is readable; everything else comes from the template's own palette.
 */
export function invitationStyle(look: LookInput): { attrs: { 'data-template': InvitationTemplate; 'data-mode': 'light' | 'dark' }; style: CSSProperties } {
  const t = templateById(look.template)
  const mode = resolveMode(look)
  const p = t[mode]
  const custom = accentVars(look.accent)
  const vars: Record<string, string> = {
    '--iv-paper': p.paper,
    '--iv-surface': p.surface,
    '--iv-line': p.line,
    '--iv-ink': p.ink,
    '--iv-muted': p.muted,
    '--iv-soft': p.soft,
    '--iv-accent': custom['--g-accent'] ?? p.accent,
    '--iv-accent-strong': custom['--g-accent-strong'] ?? p.accentStrong,
    '--iv-heading': FONTS[resolveHeading(look)].stack,
    colorScheme: mode,
  }
  return { attrs: { 'data-template': t.id, 'data-mode': mode }, style: vars as CSSProperties }
}
