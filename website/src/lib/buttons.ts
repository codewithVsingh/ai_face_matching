/** Button looks for plain <a> links. Same variants as portal/src/components/ui/Button.tsx. */
const base = 'inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors select-none whitespace-nowrap'
const variants = {
  primary: 'bg-ember-600 text-white hover:bg-ember-700',
  secondary: 'bg-surface text-ink border border-line-strong hover:bg-paper',
  ghost: 'text-ink hover:bg-ink/5',
  onDark: 'bg-white text-ink hover:bg-white/90',
} as const
const sizes = { sm: 'h-9 px-3 text-sm', md: 'h-11 px-4 text-[15px]', lg: 'h-12 px-6 text-base' } as const

export function btn(variant: keyof typeof variants = 'primary', size: keyof typeof sizes = 'md'): string {
  return `${base} ${variants[variant]} ${sizes[size]}`
}
