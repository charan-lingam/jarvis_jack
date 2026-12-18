import { useCallback, useEffect, useReducer, useRef } from 'react'

export type TokenUsage = {
  input_tokens: number
  output_tokens: number
  thinking_tokens: number
  cache_read_tokens: number
  total_tokens: number
}

export type Item =
  | { id: number; role: 'user'; text: string; spoken: boolean }
  | { id: number; role: 'jack'; text: string }
  | { id: number; role: 'tools'; names: string[] }
  | { id: number; role: 'error'; text: string }
  | { id: number; role: 'confirm'; qid: string; action: string; status: 'pending' | 'allowed' | 'denied' }

export type ChatSummary = { id: string; title: string; started: string; updated: string; turns: number }

export type Activity = 'starting' | 'ready' | 'thinking' | 'listening'

export type JackState = {
  connected: boolean
  activity: Activity
  voice: boolean
  mic: boolean
  items: Item[]
  nextId: number
  chats: ChatSummary[] | null
  chatId: string | null
  tokens: number
}

type ServerMsg =
  | { type: 'hello'; voice: boolean; mic: boolean; busy: boolean; starting: boolean }
  | { type: 'state'; state: Activity }
  | { type: 'user'; text: string; spoken: boolean }
  | { type: 'text'; text: string }
  | { type: 'tool'; name: string }
  | { type: 'done'; seconds: number; error: string | null; usage?: TokenUsage }
  | { type: 'confirm'; id: string; action: string }
  | { type: 'confirm_end'; id: string; allow: boolean }
  | { type: 'error'; message: string }
  | { type: 'reset' }
  | { type: 'history'; chats: ChatSummary[]; current: string | null }
  | { type: 'load'; id: string; messages: ServerMsg[] }

type Action = ServerMsg | { type: 'closed' }

const initial: JackState = {
  connected: false,
  activity: 'ready',
  voice: false,
  mic: false,
  items: [],
  nextId: 0,
  chats: null,
  chatId: null,
  tokens: 0,
}

type NewItem = Item extends infer I ? (I extends Item ? Omit<I, 'id'> : never) : never

function push(s: JackState, item: NewItem): JackState {
  return { ...s, items: [...s.items, { ...item, id: s.nextId } as Item], nextId: s.nextId + 1 }
}

export function reduce(s: JackState, m: Action): JackState {
  switch (m.type) {
    case 'hello':
      return { ...s, connected: true, voice: m.voice, mic: m.mic, activity: m.starting ? 'starting' : m.busy ? 'thinking' : 'ready' }
    case 'closed':
      return { ...s, connected: false, activity: 'ready' }
    case 'state':
      return s.activity === 'starting' ? s : { ...s, activity: m.state }
    case 'user':
      return push(s, { role: 'user', text: m.text, spoken: m.spoken })
    case 'text':
      return push(s, { role: 'jack', text: m.text })
    case 'tool': {
      const last = s.items.at(-1)
      if (last?.role === 'tools') {
        return { ...s, items: [...s.items.slice(0, -1), { ...last, names: [...last.names, m.name] }] }
      }
      return push(s, { role: 'tools', names: [m.name] })
    }
    case 'done': {
      const added = m.usage?.total_tokens ?? 0
      const next = { ...s, tokens: s.tokens + added }
      return m.error ? push(next, { role: 'error', text: m.error }) : next
    }
    case 'confirm':
      return push(s, { role: 'confirm', qid: m.id, action: m.action, status: 'pending' })
    case 'confirm_end':
      return {
        ...s,
        items: s.items.map((it) =>
          it.role === 'confirm' && it.qid === m.id ? { ...it, status: m.allow ? 'allowed' : 'denied' } : it,
        ),
      }
    case 'error':
      return push(s, { role: 'error', text: m.message })
    case 'reset':
      return { ...s, items: [], chatId: null, tokens: 0 }
    case 'history':
      return { ...s, chats: m.chats, chatId: m.current }
    case 'load': {
      const fresh: JackState = { ...s, items: [], nextId: 0, chatId: m.id, tokens: 0 }
      return m.messages.reduce((acc, msg) => (msg.type === 'load' ? acc : reduce(acc, msg)), fresh)
    }
    default:
      return s
  }
}

const RETRY_MS = 2000

export function useJack() {
  const [state, dispatch] = useReducer(reduce, initial)
  const wsRef = useRef<WebSocket | null>(null)

  useEffect(() => {
    let stopped = false
    let retry = 0
    const url = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`

    const open = () => {
      const ws = new WebSocket(url)
      wsRef.current = ws
      ws.onmessage = (e) => {
        try {
          dispatch(JSON.parse(e.data) as ServerMsg)
        } catch {
          /* ignore non-JSON */
        }
      }
      ws.onclose = () => {
        if (wsRef.current === ws) wsRef.current = null
        dispatch({ type: 'closed' })
        if (!stopped) retry = window.setTimeout(open, RETRY_MS)
      }
    }
    open()

    return () => {
      stopped = true
      clearTimeout(retry)
      wsRef.current?.close()
    }
  }, [])

  const send = useCallback((msg: object) => {
    const ws = wsRef.current
    if (ws?.readyState !== WebSocket.OPEN) return false
    ws.send(JSON.stringify(msg))
    return true
  }, [])

  return {
    state,
    ask: (text: string) => send({ type: 'ask', text }),
    listen: () => send({ type: 'listen' }),
    answer: (qid: string, allow: boolean) => send({ type: 'confirm', id: qid, allow }),
    reset: () => send({ type: 'reset' }),
    listChats: () => send({ type: 'history' }),
    openChat: (id: string) => send({ type: 'open', id }),
    deleteChat: (id: string) => send({ type: 'delete', id }),
  }
}
