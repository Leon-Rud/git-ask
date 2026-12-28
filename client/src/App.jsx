import { useState } from 'react'
import Chat from './components/Chat'
import { API_URL } from './api'
import './App.css'

function loadSessions() {
  try {
    return JSON.parse(localStorage.getItem('git-ask-sessions')) || []
  } catch { return [] }
}

function saveSessions(sessions) {
  localStorage.setItem('git-ask-sessions', JSON.stringify(sessions))
}

export default function App() {
  const [repoUrl, setRepoUrl] = useState('')
  const [token, setToken] = useState('')
  const [repoName, setRepoName] = useState(null)
  const [ingesting, setIngesting] = useState(false)
  const [ingestError, setIngestError] = useState(null)
  const [ingestStep, setIngestStep] = useState(0)
  const [sessions, setSessions] = useState(loadSessions)
  const [resumeError, setResumeError] = useState(null)

  const INGEST_STEPS = [
    'Cloning repository',
    'Scanning files',
    'Chunking code',
    'Embedding & storing',
  ]

  async function handleIngest(e) {
    e.preventDefault()
    setIngesting(true)
    setIngestError(null)
    setIngestStep(0)

    // advance through steps on a timer to show progress
    let step = 0
    const stepTimer = setInterval(() => {
      step += 1
      if (step < INGEST_STEPS.length) setIngestStep(step)
    }, 4000)

    try {
      const res = await fetch(`${API_URL}/api/ingest`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repo_url: repoUrl, token: token || null }),
      })
      const data = await res.json()
      if (!res.ok) {
        const msg = typeof data.detail === 'string' ? data.detail : 'Ingest failed'
        if (res.status === 500 && msg === 'Not Found') {
          throw new Error('Repository not found. Check the URL and make sure the repo exists. For private repos, provide an access token.')
        }
        throw new Error(msg)
      }
      const name = data.repo_name
      setRepoName(name)
      setToken('')
      const updated = [name, ...sessions.filter(s => s !== name)]
      setSessions(updated)
      saveSessions(updated)
    } catch (err) {
      if (err.name === 'TypeError') {
        setIngestError('Could not connect to backend. Make sure the server is running on port 8000.')
      } else {
        setIngestError(err.message)
      }
    } finally {
      clearInterval(stepTimer)
      setIngesting(false)
    }
  }

  async function resumeSession(name) {
    setResumeError(null)
    try {
      const res = await fetch(`${API_URL}/api/status/${encodeURIComponent(name)}`)
      if (!res.ok) {
        setResumeError('Could not check this session. Try again.')
        return
      }
      const data = await res.json()
      if (data.ingested) {
        setRepoName(name)
      } else {
        removeSession(name)
        setResumeError('Session data no longer available. Re-analyze the repo.')
      }
    } catch {
      setResumeError('Could not connect to backend.')
    }
  }

  function removeSession(name) {
    const updated = sessions.filter(s => s !== name)
    setSessions(updated)
    saveSessions(updated)
  }

  if (repoName) {
    return <Chat repoName={repoName} onReset={() => setRepoName(null)} />
  }

  return (
    <div className="setup">
      <div className="setup-card">
        <div className="setup-header">
          <h1 className="brand">git<span className="brand-accent">-ask</span></h1>
          <p className="tagline">Paste a GitHub repo URL, the system will analyze the codebase and let you ask questions about it using AI.</p>
        </div>

        <form onSubmit={handleIngest} className="ingest-form">
          <div className="field">
            <label className="field-label" htmlFor="repo-url">
              <span className="field-prefix">REPOSITORY URL</span> 
            </label>
            <div className="input-wrap">
              <span className="input-prefix">❯</span>
              <input
                id="repo-url"
                type="url"
                placeholder="https://github.com/owner/repo"
                value={repoUrl}
                onChange={e => setRepoUrl(e.target.value)}
                required
              />
            </div>
          </div>

          <div className="field">
            <label className="field-label" htmlFor="access-token">
              <span className="field-prefix">ACCESS TOKEN</span> 
              <span className="field-note">[ OPTIONAL · PRIVATE REPOS ]</span>
            </label>
            <div className="input-wrap">
              <span className="input-prefix">❯</span>
              <input
                id="access-token"
                type="password"
                autoComplete="off"
                placeholder="ghp_XXX"
                value={token}
                onChange={e => setToken(e.target.value)}
              />
            </div>
          </div>

          {ingestError && (
            <div className="ingest-error">
              <span className="error-prefix">ERR</span> {ingestError}
            </div>
          )}

          <button type="submit" className="submit-btn" disabled={ingesting}>
            {ingesting ? (
              <>
                <span className="loading-dot">▪</span>
                <span className="loading-dot">▪</span>
                <span className="loading-dot">▪</span>
                <span>&nbsp;{INGEST_STEPS[ingestStep].toUpperCase()}</span>
              </>
            ) : (
              '→ ANALYZE REPOSITORY'
            )}
          </button>
          {ingesting && ingestStep >= 3 && (
            <p className="ingest-hint">This may take a minute depending on repo size.</p>
          )}
        </form>

        {sessions.length > 0 && (
          <div className="sessions">
            <div className="sessions-header">RECENT SESSIONS</div>
            {resumeError && (
              <div className="ingest-error" style={{ marginBottom: '0.5rem' }}>
                <span className="error-prefix">ERR</span> {resumeError}
              </div>
            )}
            {sessions.map(name => (
              <div key={name} className="session-item">
                <button className="session-name" onClick={() => resumeSession(name)}>
                  <span className="tree-char">├</span> {name}
                </button>
                <button className="session-remove" aria-label={`Remove ${name}`} onClick={() => removeSession(name)}>×</button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
