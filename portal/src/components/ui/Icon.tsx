import type { SVGProps } from 'react'

const paths = {
  grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  activity: 'M3 12h4l3-8 4 16 3-8h4',
  user: 'M20 21v-2a6 6 0 0 0-6-6h-4a6 6 0 0 0-6 6v2 M12 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8',
  storage: 'M4 4h16v16H4z M4 14h16 M8 17h.01 M12 17h.01',
  folder: 'M3 7V5h7l2 2h9v13H3z',
  photo: 'M3 3h18v18H3z M3 17l6-6 5 5 3-3 4 4 M16 7h.01',
  share: 'M12 16V3 M7 8l5-5 5 5 M5 12H3v9h18v-9h-2',
  settings: 'M4 7h16 M4 17h16 M9 4v6 M16 14v6',
  arrow: 'M4 12h16 M14 6l6 6-6 6',
  chevron: 'M6 9l6 6 6-6',
  plus: 'M12 5v14 M5 12h14',
  lock: 'M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3',
  upload: 'M12 16V3 M7 8l5-5 5 5 M4 16v5h16v-5',
  close: 'M6 6l12 12 M18 6 6 18',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12 M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6',
  check: 'M5 12l4 4L19 6',
  qr: 'M3 3h6v6H3z M15 3h6v6h-6z M3 15h6v6H3z M15 15h3v3h3v3h-6z',
  menu: 'M4 6h16 M4 12h16 M4 18h16',
  trash: 'M4 7h16 M9 7V4h6v3 M6 7l1 14h10l1-14 M10 11v6 M14 11v6',
  logout: 'M9 4H3v16h6 M9 12h12 M16 7l5 5-5 5',
} as const
export type IconName = keyof typeof paths
export function Icon({
  name = 'arrow',
  className = '',
  ...props
}: SVGProps<SVGSVGElement> & { name?: IconName }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.65"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={`ui-icon ${className}`}
      aria-hidden="true"
      {...props}
    >
      <path d={paths[name]} />
    </svg>
  )
}
