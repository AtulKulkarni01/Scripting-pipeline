import { useState } from 'react'
import BriefForm from './BriefForm.jsx'
import ScriptReview from './ScriptReview.jsx'

// Two views, one state machine: fill the brief -> review the script.
export default function App() {
  const [script, setScript] = useState(null)
  const [generating, setGenerating] = useState(false)

  return (
    <div className="app">
      <header>
        <h1>Class Script Authoring</h1>
        {script && (
          <button className="link" onClick={() => setScript(null)}>
            ← new brief
          </button>
        )}
      </header>

      {!script ? (
        <BriefForm
          generating={generating}
          setGenerating={setGenerating}
          onScript={setScript}
        />
      ) : (
        <ScriptReview script={script} setScript={setScript} />
      )}
    </div>
  )
}
