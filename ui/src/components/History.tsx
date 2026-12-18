import { useEffect, useRef, useState } from 'react'
import type { ChatSummary } from '../jack'
import { CloseIcon } from './icons'
import './History.css'

type Props = {
  chats: ChatSummary[] | null
  current: string | null
  canOpen: boolean
  onOpen: (id: string) => void
  onDelete: (id: string) => void
  onClose: () => void
}

const CONFIRM_MS = 3000

function when(iso: string): string {
  const t = new Date(iso)
  if (Number.isNaN(t.getTime())) return ''
  const mins = Math.round((Date.now() - t.getTime()) / 60000)
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins} min ago`
  const today = new Date()
  const sameDay = t.toDateString() === today.toDateString()
  const time = t.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
  if (sameDay) return time
  const yesterday = new Date(today)
  yesterday.setDate(today.getDate() - 1)
  if (t.toDateString() === yesterday.toDateString()) return `Yesterday ${time}`
  return t.toLocaleDateString([], { day: 'numeric', month: 'short', year: t.getFullYear() === today.getFullYear() ? undefined : 'numeric' })
}

export default function History({ chats, current, canOpen, onOpen, onDelete, onClose }: Props) {
  const [armed, setArmed] = useState<string | null>(null)
  const panelRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    panelRef.current?.focus()
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    const onDown = (e: MouseEvent) => {
      const t = e.target as HTMLElement
      if (!panelRef.current?.contains(t) && !t.closest('[data-history-toggle]')) onClose()
    }
    window.addEventListener('keydown', onKey)
    window.addEventListener('mousedown', onDown)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('mousedown', onDown)
    }
  }, [onClose])

  useEffect(() => {
    if (!armed) return
    const t = window.setTimeout(() => setArmed(null), CONFIRM_MS)
    return () => clearTimeout(t)
  }, [armed])

  return (
    <div ref={panelRef} className="history" role="dialog" aria-label="Chat history" tabIndex={-1}>
      <header className="history__head">
        <h2>History</h2>
        <button type="button" className="history__close" onClick={onClose} aria-label="Close history">
          <CloseIcon size={16} />
        </button>
      </header>

      {chats === null ? (
        <p className="history__empty">Loading…</p>
      ) : chats.length === 0 ? (
        <p className="history__empty">No saved chats yet. Say something and it lands here.</p>
      ) : (
        <ul className="history__list">
          {chats.map((c) => {
            const isCurrent = c.id === current
            return (
              <li key={c.id} className="history__row" data-current={isCurrent || undefined}>
                <button
                  type="button"
                  className="history__open"
                  disabled={!canOpen || isCurrent}
                  onClick={() => onOpen(c.id)}
                  title={isCurrent ? 'This chat is on screen' : 'Open and carry on'}
                >
                  <span className="history__title">{c.title || 'Untitled'}</span>
                  <span className="history__meta">
                    {isCurrent ? 'On screen' : when(c.updated)} · {c.turns} {c.turns === 1 ? 'turn' : 'turns'}
                  </span>
                </button>
                <button
                  type="button"
                  className="history__delete"
                  data-armed={armed === c.id || undefined}
                  onClick={() => (armed === c.id ? (setArmed(null), onDelete(c.id)) : setArmed(c.id))}
                  aria-label={armed === c.id ? `Really delete "${c.title}"` : `Delete "${c.title}"`}
                  title={armed === c.id ? 'Click again to delete' : 'Delete'}
                >
                  {armed === c.id ? 'Sure?' : <CloseIcon size={14} />}
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
