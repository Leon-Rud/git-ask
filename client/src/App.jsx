import { useState } from 'react'
import Chat from './components/Chat'
import './App.css'

export default function App() {
  const [repoUrl, setRepoUrl] = useState('')
  const [token, setToken] = useState('')
  const [repoName, setRepoName] = useState(null)
  const [ingesting, setIngesting] = useState(false)
  const [ingestError, setIngestError] = useState(null)

  async function handleIngest(e) {
    e.preventDefault()
    setIngesting(true)
    setIngestError(null)

    try {
      const res = await fetch('http://localhost:8000/api/ingest', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repo_url: repoUrl, token: token || null }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Ingest failed')
      setRepoName(data.repo_name)
    } catch (err) {
      setIngestError(err.message)
    } finally {
      setIngesting(false)
    }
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
            <label className="field-label">
              <span className="field-prefix">REPOSITORY URL</span> 
            </label>
            <div className="input-wrap">
              <span className="input-prefix">❯</span>
              <input
                type="url"
                placeholder="https://github.com/owner/repo"
                value={repoUrl}
                onChange={e => setRepoUrl(e.target.value)}
                required
              />
            </div>
          </div>

          <div className="field">
            <label className="field-label">
              <span className="field-prefix">ACCESS TOKEN</span> 
              <span className="field-note">[ OPTIONAL · PRIVATE REPOS ]</span>
            </label>
            <div className="input-wrap">
              <span className="input-prefix">❯</span>
              <input
                type="password"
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
                <span>&nbsp;INDEXING REPOSITORY</span>
              </>
            ) : (
              '→ ANALYZE REPOSITORY'
            )}
          </button>
        </form>
      </div>
    </div>
  )
}
