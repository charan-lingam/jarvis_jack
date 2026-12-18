import { useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { MicIcon, SendIcon } from './icons'
import './Composer.css'

const MAX_HEIGHT = 200

type Props = {
  onSend: (text: string) => boolean
  onMic: () => void
  canSend: boolean
  micAvailable: boolean
  listening: boolean
}

export default function Composer({ onSend, onMic, canSend: ready, micAvailable, listening }: Props) {
  const [text, setText] = useState('')
  const formRef = useRef<HTMLFormElement>(null)
  const boxRef = useRef<HTMLTextAreaElement>(null)
  const canSend = ready && text.trim().length > 0

  function grow() {
    const box = boxRef.current
    if (!box) return
    box.style.height = 'auto'
    box.style.height = `${Math.min(box.scrollHeight, MAX_HEIGHT)}px`
    box.style.overflowY = box.scrollHeight > MAX_HEIGHT ? 'auto' : 'hidden'
  }

  function submit(e?: FormEvent) {
    e?.preventDefault()
    if (!canSend || !onSend(text.trim())) return
    setText('')
    requestAnimationFrame(grow)
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit(e)
  }

  return (
    <div className="dock">
      <form
        ref={formRef}
        className="composer"
        onSubmit={submit}
        onMouseDown={(e) => {
          const target = e.target as HTMLElement
          if (!target.closest('textarea, button')) {
            e.preventDefault()
            boxRef.current?.focus()
          }
        }}
      >
        <textarea
          ref={boxRef}
          className="composer__input"
          rows={1}
          value={text}
          placeholder="Ask Jack"
          aria-label="Message Jack"
          onChange={(e) => {
            setText(e.target.value)
            grow()
          }}
          onKeyDown={onKeyDown}
          autoFocus
        />
        <button
          className="composer__mic"
          type="button"
          aria-label="Talk to Jack"
          aria-pressed={listening}
          title={micAvailable ? 'Talk: Jack listens until you pause' : 'Mic is off'}
          disabled={!micAvailable || !ready}
          onClick={onMic}
        >
          <MicIcon size={22} />
        </button>
        <button className="composer__send" type="submit" disabled={!canSend} aria-label="Send">
          <SendIcon size={20} />
        </button>
      </form>
    </div>
  )
}
