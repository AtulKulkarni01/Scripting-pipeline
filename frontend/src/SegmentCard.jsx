import { useState } from 'react'
import { api } from './api.js'

// One reviewable segment: content blocks, rationale, gate annotations,
// alternatives, and the three reviewer actions (edit / regenerate / approve).
export default function SegmentCard({ scriptId, segment, locked, onChange, onError }) {
  const [mode, setMode] = useState('view')       // view | edit | regen
  const [draft, setDraft] = useState('')
  const [feedback, setFeedback] = useState('')
  const [scope, setScope] = useState('segment')
  const [busy, setBusy] = useState(false)
  const [showAlts, setShowAlts] = useState(false)

  const approved = segment.status === 'approved'
  const title = segment.agenda_item ||
    segment.kind.replace('_', ' ').replace(/^\w/, (c) => c.toUpperCase())

  async function act(fn) {
    setBusy(true)
    onError('')
    try {
      await fn()
      await onChange()
      setMode('view')
    } catch (err) {
      onError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const startEdit = () => {
    setDraft(JSON.stringify(segment.blocks, null, 2))
    setMode('edit')
  }

  const saveEdit = () =>
    act(() => api.editSegment(scriptId, segment.id, JSON.parse(draft)))

  const regenerate = () =>
    act(() => api.regenerate(scriptId, segment.id, feedback, scope))

  const approve = () =>
    act(() => api.approveSegment(scriptId, segment.id))

  return (
    <div className={`card segment ${approved ? 'approved' : ''}`}>
      <div className="seg-header">
        <h2>{title}</h2>
        <span className="badge time">{segment.time_minutes} min</span>
        <span className={`badge status ${segment.status}`}>{segment.status}</span>
      </div>

      {segment.annotations.length > 0 && (
        <div className="annotations">
          {segment.annotations.map((a, i) => (
            <p key={i}>
              📌 <strong>{a.severity}:</strong> {a.issue}
              {a.quote && <em> — “{a.quote.slice(0, 120)}”</em>}
            </p>
          ))}
        </div>
      )}

      {mode === 'edit' ? (
        <>
          <textarea rows={14} value={draft} onChange={(e) => setDraft(e.target.value)} />
          <div className="row">
            <button onClick={() => setMode('view')}>Cancel</button>
            <button className="primary" disabled={busy} onClick={saveEdit}>Save edit</button>
          </div>
        </>
      ) : (
        segment.blocks.map((b, i) => <Block key={i} block={b} />)
      )}

      <details className="rationale">
        <summary>Why this depth / these examples</summary>
        <p>{segment.rationale}</p>
      </details>

      {segment.candidates.length > 0 && (
        <details open={showAlts} onToggle={(e) => setShowAlts(e.target.open)}>
          <summary>
            View alternatives ({segment.candidates.length} losing candidate
            {segment.candidates.length > 1 ? 's' : ''} from best-of-N)
          </summary>
          {segment.candidates.map((c, i) => (
            <div key={i} className="alt">
              <p><strong>score {c.score.toFixed(1)}</strong>
                {c.score === 0 && c.score_detail.disqualified &&
                  ` — disqualified: ${c.score_detail.disqualified}`}
              </p>
              {c.blocks.map((b, j) => <Block key={j} block={b} compact />)}
            </div>
          ))}
        </details>
      )}

      {mode === 'regen' && (
        <div className="regen-form">
          <textarea
            rows={2}
            placeholder="What's wrong, and what did you expect instead?"
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
          />
          <label>
            <input type="radio" checked={scope === 'segment'}
                   onChange={() => setScope('segment')} />
            this segment only
          </label>
          <label>
            <input type="radio" checked={scope === 'all_unapproved'}
                   onChange={() => setScope('all_unapproved')} />
            this + all unapproved, unedited segments
          </label>
          <div className="row">
            <button onClick={() => setMode('view')}>Cancel</button>
            <button className="primary" disabled={busy} onClick={regenerate}>
              {busy ? 'Regenerating…' : 'Regenerate'}
            </button>
          </div>
        </div>
      )}

      {!locked && !approved && mode === 'view' && (
        <div className="row actions">
          <button onClick={startEdit}>✏️ Edit</button>
          <button onClick={() => setMode('regen')}>🔄 Regenerate</button>
          <button className="primary" disabled={busy} onClick={approve}>✓ Approve</button>
        </div>
      )}
    </div>
  )
}

function Block({ block, compact }) {
  const badge = {
    narration: null,
    code_walkthrough: block.verification
      ? { passed: '✅ code verified', fixed: '🔧 code fixed by reviewer',
          flagged: '⚠️ code flagged' }[block.verification.status]
      : null,
    checkpoint: '❓ checkpoint',
    transition: '→ transition',
  }[block.type]

  return (
    <div className={`block ${block.type} ${compact ? 'compact' : ''}`}>
      {badge && (
        <span className="badge block-badge" title={block.verification?.notes || ''}>
          {badge} · {block.est_minutes} min
        </span>
      )}
      {block.type === 'code_walkthrough'
        ? <pre>{block.content}</pre>
        : <p>{block.content}</p>}
      {block.choices && (
        <ul className="choices">
          {block.choices.map((c, i) => (
            <li key={i} className={c.startsWith('[x] ') ? 'correct' : ''}>
              {c.replace('[x] ', '')}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
