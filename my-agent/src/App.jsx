import { useEffect, useRef, useState } from 'react'

// Sends one message to our own server, which runs the agent. The server streams
// back one JSON event per line, and we pass each one to onEvent as it arrives.
// history is the conversation so far, so the agent can remember it.
async function askAgent(message, history, onEvent) {
  const response = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, history }),
  })
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    throw new Error(body.error ?? 'The server did not answer. Is it running?')
  }

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = '' // the start of a line whose end hasn't arrived yet
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += value
    const lines = buffer.split('\n')
    buffer = lines.pop()
    for (const line of lines) {
      if (line) onEvent(JSON.parse(line))
    }
  }
}

function ApprovalCard({ approval }) {
  const card = useRef(null)
  const [submission, setSubmission] = useState('idle')
  const [error, setError] = useState('')

  useEffect(() => {
    card.current?.scrollIntoView({ block: 'nearest' })
  }, [])

  async function sendApproval(approved) {
    setSubmission('sending')
    setError('')
    try {
      const response = await fetch(`/api/approvals/${approval.id}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ approved }),
      })
      if (response.status === 404) {
        setSubmission('closed')
        return
      }
      if (!response.ok) throw new Error()
      setSubmission('submitted')
    } catch {
      setError('Could not send your decision. Try again.')
      setSubmission('idle')
    }
  }

  const status = {
    allowed: 'Allowed',
    denied: 'Denied',
    expired: 'Expired without approval',
    closed: 'Approval window closed',
  }[approval.status] ?? (submission === 'closed' ? 'This approval is no longer pending.' : null)

  return (
    <section className="message approval" ref={card} aria-label="Tool approval">
      <h2>Approve <code>{approval.name}</code>?</h2>
      <pre>{JSON.stringify(approval.args, null, 2)}</pre>
      {status ? <p>{status}</p> : (
        <div className="approval-actions">
          <button type="button" className="deny" disabled={submission !== 'idle'} onClick={() => sendApproval(false)}>
            Deny
          </button>
          <button type="button" disabled={submission !== 'idle'} onClick={() => sendApproval(true)}>
            Allow
          </button>
        </div>
      )}
      {!status && error && <p className="approval-error" role="alert">{error}</p>}
    </section>
  )
}

export default function App() {
  const [messages, setMessages] = useState([]) // what the page shows
  const [draft, setDraft] = useState('') // what is typed in the box
  const [waiting, setWaiting] = useState(false)

  function addMessage(role, text) {
    setMessages((current) => [...current, { role, text }])
  }

  // A piece of the answer: add it to the agent's last message, or start a new one.
  function addText(text) {
    setMessages((current) => {
      const last = current.at(-1)
      if (last?.role !== 'agent') return [...current, { role: 'agent', text }]
      return [...current.slice(0, -1), { ...last, text: last.text + text }]
    })
  }

  function handleEvent(event) {
    if (event.type === 'token') addText(event.text)
    if (event.type === 'tool_start') addMessage('tool', `Using ${event.name}`)
    if (event.type === 'error') addMessage('error', event.error)
    if (event.type === 'approval') {
      setMessages((current) => [...current, { ...event, role: 'approval', status: 'pending' }])
    }
    if (event.type === 'approval_resolved') {
      setMessages((current) => current.map((message) =>
        message.id === event.id ? { ...message, status: event.status } : message
      ))
    }
  }

  async function handleSubmit(event) {
    event.preventDefault()
    const message = draft.trim()
    if (!message || waiting) return

    // Only what was said goes in the history: not tool lines or errors.
    const history = messages
      .filter((m) => m.role === 'user' || m.role === 'agent')
      .map(({ role, text }) => ({ role, text }))

    addMessage('user', message)
    setDraft('')
    setWaiting(true)
    try {
      await askAgent(message, history, handleEvent)
    } catch (error) {
      addMessage('error', error.message)
    } finally {
      setMessages((current) => current.map((message) =>
        message.status === 'pending' ? { ...message, status: 'closed' } : message
      ))
      setWaiting(false)
    }
  }

  const writing = messages.at(-1)?.role === 'agent'
  const approvalPending = messages.some((message) => message.status === 'pending')

  return (
    <main>
      <h1>AI agent</h1>

      <div className="messages" aria-live="polite">
        {messages.length === 0 && <p className="hint">Send a message to start.</p>}
        {messages.map((message, index) => (
          message.role === 'approval' ? <ApprovalCard key={message.id} approval={message} /> : (
            <p key={index} className={`message ${message.role}`}>
              {message.text}
            </p>
          )
        ))}
        {waiting && !writing && !approvalPending && <p className="hint">Waiting for the model…</p>}
      </div>

      <form onSubmit={handleSubmit}>
        <input
          aria-label="Your message"
          placeholder="Type a message"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          autoFocus
        />
        <button disabled={waiting}>Send</button>
      </form>
    </main>
  )
}
