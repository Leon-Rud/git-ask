import { useState, useRef, useEffect } from 'react'
import { API_URL } from '../api'

const SUGGESTIONS = [
  'How do I use this library?',
  'What are the main features?',
  'Explain the core logic',
]

export default function Chat({ repoName, onReset }) {
  const [messages, setMessages] = useState([
    { role: 'assistant', text: `Repository indexed. Ask me anything about ${repoName}.` },
  ])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const bottomRef = useRef(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  async function askQuestion(question) {
    setMessages(prev => [...prev, { role: 'user', text: question }])
    setLoading(true)

    try {
      const res = await fetch(`${API_URL}/api/query`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repo_name: repoName, question }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Query failed')

      setMessages(prev => [
        ...prev,
        { role: 'assistant', text: data.answer, sources: data.sources },
      ])
    } catch (err) {
      const errorMsg = err.name === 'TypeError'
        ? 'Could not connect to backend. Make sure the server is running on port 8000.'
        : err.message
      setMessages(prev => [
        ...prev,
        { role: 'assistant', text: errorMsg, isError: true },
      ])
    } finally {
      setLoading(false)
    }
  }

  function sendMessage(e) {
    e.preventDefault()
    if (!input.trim() || loading) return
    const question = input.trim()
    setInput('')
    askQuestion(question)
  }

  const showSuggestions = messages.length === 1 && !loading

  return (
    <div className="terminal">
      <div className="terminal-bar">
        <div className="terminal-dots">
          <span /><span /><span />
        </div>
        <div className="terminal-title" title={repoName}>
          <span className="session-label">session://</span>{repoName}
        </div>
        <button onClick={onReset} className="back-btn">[ × close ]</button>
      </div>

      <div className="messages">
        {messages.map((msg, i) => (
          <div key={i} className={`msg msg-${msg.role}${msg.isError ? ' msg-error' : ''}`}>
            <div className="msg-prefix">
              {msg.role === 'user'
                ? <span className="user-prompt">❯</span>
                : <span className="ai-prompt">◈</span>
              }
            </div>
            <div className="msg-body">
              <p className="msg-text">{msg.text}</p>
              {msg.sources && msg.sources.length > 0 && (
                <div className="sources">
                  <div className="sources-header">SOURCES ──────────────────────────────</div>
                  {msg.sources.map((src, j) => (
                    <div key={j} className="source-line">
                      <span className="tree-char">{j === msg.sources.length - 1 ? '└' : '├'}</span>
                      <span className="src-path">{src.file_path}</span>
                      <span className="src-meta">L{src.start_line}–{src.end_line}</span>
                      <span className="src-score">▪ {(1 - src.distance).toFixed(2)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        ))}

        {showSuggestions && (
          <div className="suggestions">
            {SUGGESTIONS.map(text => (
              <button key={text} className="suggestion-chip" onClick={() => askQuestion(text)}>
                {text}
              </button>
            ))}
          </div>
        )}

        {loading && (
          <div className="msg msg-assistant">
            <div className="msg-prefix"><span className="ai-prompt">◈</span></div>
            <div className="msg-body">
              <span className="thinking">
                <span className="loading-dot">▪</span>
                <span className="loading-dot">▪</span>
                <span className="loading-dot">▪</span>
                &nbsp;thinking
              </span>
            </div>
          </div>
        )}

        <div ref={bottomRef} />
      </div>

      <form onSubmit={sendMessage} className="prompt-row">
        <span className="prompt-indicator">❯</span>
        <input
          type="text"
          aria-label="Question"
          maxLength={4000}
          placeholder="ask a question about the codebase…"
          value={input}
          onChange={e => setInput(e.target.value)}
          disabled={loading}
          autoFocus
        />
        <button type="submit" disabled={loading || !input.trim()} className="send-btn" aria-label="Send question">↵</button>
      </form>
    </div>
  )
}
