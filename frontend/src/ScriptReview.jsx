import { useState } from 'react'
import { api } from './api.js'
import SegmentCard from './SegmentCard.jsx'

export default function ScriptReview({ script, setScript }) {
  const [error, setError] = useState('')
  const [markdown, setMarkdown] = useState('')

  const allApproved = script.segments.every((s) => s.status === 'approved')
  const signedOff = script.status === 'approved'
  const report = script.quality_report

  async function refresh() {
    setScript(await api.getScript(script.id))
  }

  async function signOff() {
    setError('')
    try {
      setScript(await api.approveScript(script.id))
    } catch (err) {
      setError(err.message)
    }
  }

  async function exportMd() {
    const res = await api.exportScript(script.id)
    setMarkdown(res.markdown)
  }

  return (
    <div>
      {report && (
        <div className={`gate-banner ${report.verdict}`}>
          <strong>Quality gate: {report.verdict}</strong>
          {' — '}
          {report.checks.filter((c) => c.passed).length}/{report.checks.length} structural
          checks passed · {report.defects_found} defect(s) found ·{' '}
          {report.code_blocks_changed} code block(s) fixed/flagged
        </div>
      )}

      {script.segments.map((seg) => (
        <SegmentCard
          key={seg.id}
          scriptId={script.id}
          segment={seg}
          locked={signedOff}
          onChange={refresh}
          onError={setError}
        />
      ))}

      {error && <p className="error">{error}</p>}

      <div className="signoff card">
        {signedOff ? (
          <>
            <p>✅ Signed off. This script is final.</p>
            <button className="primary" onClick={exportMd}>Export markdown</button>
            {markdown && <textarea readOnly rows={16} value={markdown} />}
          </>
        ) : (
          <>
            <p>
              {allApproved
                ? 'Every segment is approved — ready to sign off.'
                : 'Approve every segment to enable sign-off. The system proposes; you dispose.'}
            </p>
            <button className="primary" disabled={!allApproved} onClick={signOff}>
              Sign off final script
            </button>
          </>
        )}
      </div>
    </div>
  )
}
