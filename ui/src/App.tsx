import { useCallback, useState } from 'react'
import Backdrop from './components/Backdrop'
import Composer from './components/Composer'
import Conversation from './components/Conversation'
import History from './components/History'
import JackStage from './components/JackStage'
import { HistoryIcon, PlusIcon } from './components/icons'
import { useJack } from './jack'
import './App.css'

const STATUS = { starting: 'Warming up', ready: 'Ready', thinking: 'Working', listening: 'Listening' } as const

function fmtTokens(n: number): string {
  return n >= 1000 ? `${(n / 1000).toFixed(1)}k tok` : `${n} tok`
}

export default function App() {
  const { state, ask, listen, answer, reset, listChats, openChat, deleteChat } = useJack()
  const busy = state.activity !== 'ready'
  const [showHistory, setShowHistory] = useState(false)
  const closeHistory = useCallback(() => setShowHistory(false), [])
  const status = state.connected ? STATUS[state.activity] : 'Offline'

  return (
    <div className="app">
      <Backdrop />
      <JackStage busy={state.activity === 'thinking'} />
      <Conversation state={state} onAnswer={answer} />

      <nav className="bar" aria-label="Jack">
        <span className="bar__status" data-state={state.connected ? state.activity : 'offline'} role="status">
          <i aria-hidden="true" />
          {status}
        </span>
        <button
          className="bar__btn"
          type="button"
          onClick={reset}
          disabled={!state.connected || busy || state.items.length === 0}
          title="Start over with a fresh brain"
        >
          <PlusIcon size={16} />
          New chat
        </button>
        <button
          className="bar__btn"
          type="button"
          data-history-toggle
          aria-expanded={showHistory}
          aria-pressed={showHistory}
          disabled={!state.connected}
          onClick={() => {
            if (!showHistory) listChats()
            setShowHistory(!showHistory)
          }}
          title="Saved chats"
        >
          <HistoryIcon size={16} />
          History
        </button>
        {state.tokens > 0 && (
          <span className="bar__tokens" title="Total tokens used in this chat">
            {fmtTokens(state.tokens)}
          </span>
        )}
      </nav>

      {showHistory && state.connected && (
        <History
          chats={state.chats}
          current={state.chatId}
          canOpen={state.connected && !busy}
          onOpen={(id) => {
            openChat(id)
            setShowHistory(false)
          }}
          onDelete={deleteChat}
          onClose={closeHistory}
        />
      )}

      <Composer
        onSend={ask}
        onMic={listen}
        canSend={state.connected && !busy}
        micAvailable={state.connected && state.mic}
        listening={state.activity === 'listening'}
      />
    </div>
  )
}
