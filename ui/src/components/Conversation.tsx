import { useEffect, useRef } from 'react'
import type { Item, JackState } from '../jack'
import './Conversation.css'

const TOOLS_SHOWN = 4

export default function Conversation({ state, onAnswer }: { state: JackState; onAnswer: (qid: string, allow: boolean) => void }) {
  const listRef = useRef<HTMLOListElement>(null)
  const { items, activity, connected } = state

  useEffect(() => {
    const list = listRef.current
    if (list) list.scrollTo({ top: list.scrollHeight, behavior: 'smooth' })
  }, [items, activity])

  return (
    <section className="convo" aria-label="Conversation">
      <ol ref={listRef} className="convo__list" role="log" aria-live="polite">
        {items.length === 0 && (
          <li className="convo__msg convo__msg--jack">
            <span className="convo__who">Jack</span>
            {connected && activity === 'starting' ? (
              <p>Warming up: loading voice and Antigravity brain.</p>
            ) : connected ? (
              <p>Jack here. What do you need?</p>
            ) : (
              <p className="convo__offline">
                Can't reach Jack. Start it with <code>uv run python -m jack --ui</code>.
              </p>
            )}
          </li>
        )}
        {items.map((it, i) => (
          <Line key={it.id} item={it} drift={i} onAnswer={onAnswer} />
        ))}
        {activity !== 'ready' && (
          <li className="convo__msg convo__msg--busy" aria-label={activity === 'listening' ? 'Listening' : 'Jack is working'}>
            <span className="convo__who">{activity === 'listening' ? 'Listening' : activity === 'starting' ? 'Warming up' : 'Jack'}</span>
            <p className="convo__dots" aria-hidden="true">
              <i />
              <i />
              <i />
            </p>
          </li>
        )}
      </ol>
    </section>
  )
}

function Line({ item, drift, onAnswer }: { item: Item; drift: number; onAnswer: (qid: string, allow: boolean) => void }) {
  const style = { animationDelay: `0s, ${(drift % 5) * -1.1}s` }
  switch (item.role) {
    case 'user':
      return (
        <li className="convo__msg convo__msg--user" style={style}>
          <span className="convo__who">{item.spoken ? 'You said' : 'You'}</span>
          <p>{item.text}</p>
        </li>
      )
    case 'jack':
      return (
        <li className="convo__msg convo__msg--jack" style={style}>
          <span className="convo__who">Jack</span>
          <p>{item.text}</p>
        </li>
      )
    case 'tools': {
      const hidden = item.names.length - TOOLS_SHOWN
      return (
        <li className="convo__msg convo__msg--tools" style={style}>
          <p>
            {hidden > 0 && `+${hidden} · `}
            {item.names.slice(-TOOLS_SHOWN).join(' · ')}
          </p>
        </li>
      )
    }
    case 'error':
      return (
        <li className="convo__msg convo__msg--error" style={style}>
          <p>{item.text}</p>
        </li>
      )
    case 'confirm':
      return (
        <li className="convo__msg convo__msg--confirm" style={style}>
          <span className="convo__who">Jack wants to</span>
          <p>{item.action}</p>
          {item.status === 'pending' ? (
            <div className="convo__choices">
              <button type="button" className="convo__allow" onClick={() => onAnswer(item.qid, true)}>
                Allow
              </button>
              <button type="button" className="convo__deny" onClick={() => onAnswer(item.qid, false)}>
                Deny
              </button>
            </div>
          ) : (
            <span className={`convo__verdict convo__verdict--${item.status}`}>
              {item.status === 'allowed' ? 'Allowed' : 'Denied'}
            </span>
          )}
        </li>
      )
  }
}
