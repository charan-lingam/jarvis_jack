import type { ReactNode } from 'react'

type P = { size?: number }

const svg = (size: number, children: ReactNode) => (
  <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="square" aria-hidden="true">
    {children}
  </svg>
)

export const PlusIcon = ({ size = 22 }: P) => svg(size, <path d="M12 4v16M4 12h16" strokeWidth="3.2" />)
export const CloseIcon = ({ size = 22 }: P) => svg(size, <path d="M6 6l12 12M18 6L6 18" />)
export const HistoryIcon = ({ size = 22 }: P) =>
  svg(
    size,
    <>
      <path d="M4 12a8 8 0 1 0 2.4-5.7L4 8.6" />
      <path d="M4 4v4.6h4.6M12 8v4.5l3 2" />
    </>,
  )
export const MicIcon = ({ size = 22 }: P) =>
  svg(
    size,
    <>
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21" />
    </>,
  )
export const SendIcon = ({ size = 22 }: P) => (
  <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true">
    <path d="M5 4l15 8-15 8 3.5-8z" fill="currentColor" />
  </svg>
)
