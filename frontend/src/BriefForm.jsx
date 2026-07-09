import { useState } from 'react'
import { api } from './api.js'

const EMPTY = {
  topic: 'Indexing in PostgreSQL',
  agenda: ['Why queries get slow', 'B-tree indexes and how they work',
           'Reading query plans with EXPLAIN ANALYZE',
           'When indexes hurt: write costs and unused indexes'],
  beginner: 80,
  code: 40,
  duration_minutes: 90,
  topics_covered: ['Basic SELECT and WHERE queries', 'JOINs'],
}

export default function BriefForm({ generating, setGenerating, onScript }) {
  const [form, setForm] = useState(EMPTY)
  const [warnings, setWarnings] = useState(null) // null = not validated yet
  const [briefId, setBriefId] = useState(null)
  const [error, setError] = useState('')

  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value })

  const toBrief = () => ({
    topic: form.topic,
    agenda: form.agenda.filter((a) => a.trim()),
    audience_split: { beginner: +form.beginner, advanced: 100 - form.beginner },
    duration_minutes: +form.duration_minutes,
    content_code_ratio: { content: 100 - form.code, code: +form.code },
    topics_covered: form.topics_covered.filter((t) => t.trim()),
  })

  async function submit() {
    setError('')
    try {
      const brief = await api.createBrief(toBrief())
      setBriefId(brief.id)
      setWarnings(brief.warnings)
      if (brief.warnings.length === 0) await generate(brief.id)
    } catch (err) {
      setError(err.message)
    }
  }

  async function generate(id) {
    setGenerating(true)
    try {
      onScript(await api.generate(id || briefId))
    } catch (err) {
      setError(err.message)
    } finally {
      setGenerating(false)
    }
  }

  if (generating) {
    return (
      <div className="card center">
        <div className="spinner" />
        <p>Generating the script — planning, drafting {' '}
           candidates per segment, and running the quality gate. ~1–2 min.</p>
      </div>
    )
  }

  return (
    <div className="card">
      <label>Topic
        <input value={form.topic} onChange={set('topic')} />
      </label>

      <label>Agenda (one item per line, ordered)
        <textarea
          rows={5}
          value={form.agenda.join('\n')}
          onChange={(e) => setForm({ ...form, agenda: e.target.value.split('\n') })}
        />
      </label>

      <label>
        Audience: {form.beginner}% beginner / {100 - form.beginner}% advanced
        <input type="range" min="0" max="100" step="10"
               value={form.beginner} onChange={set('beginner')} />
      </label>

      <label>
        Session: {100 - form.code}% content / {form.code}% live code
        <input type="range" min="0" max="100" step="10"
               value={form.code} onChange={set('code')} />
      </label>

      <label>Duration (minutes)
        <input type="number" value={form.duration_minutes}
               onChange={set('duration_minutes')} />
      </label>

      <label>Topics already covered (optional, one per line)
        <textarea
          rows={3}
          value={form.topics_covered.join('\n')}
          onChange={(e) =>
            setForm({ ...form, topics_covered: e.target.value.split('\n') })}
        />
      </label>

      {error && <p className="error">{error}</p>}

      {warnings && warnings.length > 0 ? (
        <div className="warnings">
          <strong>Before we generate — the brief is strained:</strong>
          {warnings.map((w) => (
            <p key={w.code}>⚠️ {w.message}</p>
          ))}
          <div className="row">
            <button onClick={() => setWarnings(null)}>Let me fix the brief</button>
            <button className="primary" onClick={() => generate()}>
              Proceed anyway
            </button>
          </div>
        </div>
      ) : (
        <button className="primary" onClick={submit}>
          Validate & generate script
        </button>
      )}
    </div>
  )
}
