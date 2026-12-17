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
  chevronLeft: 'M15 6l-6 6 6 6',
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
  home: 'M3 11l9-8 9 8 M5 10v10h5v-6h4v6h5V10',
  bell: 'M6 16V11a6 6 0 0 1 12 0v5l2 2H4z M10 21h4',
  users: 'M16 21v-2a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v2 M9.5 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M21 21v-2a4 4 0 0 0-3-3.9 M16 3.1a4 4 0 0 1 0 7.8',
  brand: 'M12 3a9 9 0 1 0 0 18c1.2 0 2-.8 2-1.8 0-1.4-1.2-1.7-1.2-2.8 0-.9.8-1.6 1.8-1.6H17a4 4 0 0 0 4-4C21 6.8 17 3 12 3z M7.5 11h.01 M10 7.5h.01 M14.5 7.5h.01',
  card: 'M3 6h18v12H3z M3 10h18 M7 15h3',
  help: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .8-1 1.5 M12 17h.01',
  copy: 'M9 9h11v11H9z M5 15H4V4h11v1',
  mail: 'M3 5h18v14H3z M3 6l9 7 9-7',
  panel: 'M3 4h18v16H3z M9 4v16',
  calendar: 'M4 6h16v14H4z M4 10h16 M8 3v4 M16 3v4',
  clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 7v5l3 2',
  star: 'M12 3l2.7 5.6 6.1.8-4.5 4.2 1.1 6.1L12 16.8 6.6 19.7l1.1-6.1L3.2 9.4l6.1-.8z',
  heart: 'M12 20.5s-7-4.5-9.2-8.4C1.1 9.1 2.7 5 6.5 4.4c2.1-.3 4.2.6 5.5 2.4 1.3-1.8 3.4-2.7 5.5-2.4 3.8.6 5.4 4.7 3.7 7.7C19 16 12 20.5 12 20.5z',
  search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14z M21 21l-5-5',
  list: 'M8 6h13 M8 12h13 M8 18h13 M3 6h.01 M3 12h.01 M3 18h.01',
  download: 'M12 3v13 M7 11l5 5 5-5 M4 20h16',
  tag: 'M3 12V3h9l9 9-9 9z M7.5 7.5h.01',
  info: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 11v5 M12 8h.01',
  zoom: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14z M21 21l-5-5 M11 8v6 M8 11h6',
  expand: 'M4 9V4h5 M20 9V4h-5 M4 15v5h5 M20 15v5h-5',
  filter: 'M3 5h18l-7 8v6l-4 2v-8z',
  edit: 'M4 20h4L19 9l-4-4L4 16z M14 6l4 4',
  more: 'M5 12h.01 M12 12h.01 M19 12h.01',
  restore: 'M4 12a8 8 0 1 0 3-6.2 M4 4v5h5',
  eyeoff: 'M3 3l18 18 M10.6 5.1A10 10 0 0 1 12 5c6 0 10 7 10 7a17 17 0 0 1-3 3.7 M6.3 6.4A16 16 0 0 0 2 12s4 7 10 7a9.7 9.7 0 0 0 4-.9',
  move: 'M5 9l-3 3 3 3 M9 5l3-3 3 3 M15 19l-3 3-3-3 M19 9l3 3-3 3 M2 12h20 M12 2v20',
  masonry: 'M3 3h8v10H3z M13 3h8v6h-8z M13 11h8v10h-8z M3 15h8v6H3z',
  alert: 'M12 3l10 18H2z M12 10v5 M12 18h.01',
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
