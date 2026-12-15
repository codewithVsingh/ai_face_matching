/** The studio's brand colour, made safe to use as a button colour (white text must stay readable). */
function lum(r: number, g: number, b: number) {
  const f = (c: number) => {
    const s = c / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  }
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
}
const HEX = /^#([0-9a-f]{6})$/i

export function accentVars(hex: string | null | undefined): Record<string, string> {
  if (!hex || !HEX.test(hex)) return {}
  const n = parseInt(hex.slice(1), 16)
  let r = (n >> 16) & 255
  let g = (n >> 8) & 255
  let b = n & 255
  // contrast against white must be at least 4.5:1: darken until it is
  for (let i = 0; i < 20 && 1.05 / (lum(r, g, b) + 0.05) < 4.5; i++) {
    r = Math.round(r * 0.9)
    g = Math.round(g * 0.9)
    b = Math.round(b * 0.9)
  }
  const to = (x: number) => x.toString(16).padStart(2, '0')
  const dark = (x: number) => Math.round(x * 0.78)
  return { '--g-accent': `#${to(r)}${to(g)}${to(b)}`, '--g-accent-strong': `#${to(dark(r))}${to(dark(g))}${to(dark(b))}` }
}
