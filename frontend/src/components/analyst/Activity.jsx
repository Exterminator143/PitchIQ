import { useState } from 'react'
import { Activity as ActivityIcon, Copy } from 'lucide-react'
import { Table } from '../common/UI'

function QueryCopy({ statement }) {
  const [message, setMessage] = useState('')
  async function copy() {
    try {
      await navigator.clipboard.writeText(statement.sql)
      setMessage('Copied')
    } catch {
      setMessage('Select and copy the SQL')
    }
  }
  return <div className="activity-query">
    <button className="secondary" onClick={copy}><Copy size={14}/><span aria-live="polite">{message || 'Copy executed SQL'}</span></button>
    <pre tabIndex={0}><code>{statement.sql}</code></pre>
    {statement.parameters && <p className="muted">Bound parameters · {JSON.stringify(statement.parameters)}</p>}
  </div>
}

export default function Activity({ result }) {
  if (!result.activity?.length) return null
  return <details className="agent-activity">
    <summary><ActivityIcon size={16}/> Agent Activity <span>{result.activity.length} recorded steps</span></summary>
    {result.goal && <p className="activity-goal"><strong>Goal</strong> · {result.goal}</p>}
    {result.query_purpose && <p className="muted">Plan objective · {result.query_purpose}</p>}
    <ol className="activity-steps">
      {result.activity.map(step => {
        const observation = step.observation || {}
        return <li key={step.number} className="activity-step">
          <div className="activity-heading">
            <span className="pill">Step {step.number}</span>
            <strong>{step.objective}</strong><span className="pill">{step.status}</span>
          </div>
          <p className="muted">{step.tool.replaceAll('_', ' ')}{step.duration_ms != null && ' · ' + step.duration_ms + ' ms'}</p>
          {observation.proposed_steps?.length > 0 && <ol className="activity-plan">{observation.proposed_steps.map((item, index) =>
            <li key={index}>{item.objective} · {item.tool.replaceAll('_', ' ')}</li>)}</ol>}
          {Object.keys(step.arguments || {}).length > 0 && <p className="muted activity-arguments">Parameters · {JSON.stringify(step.arguments)}</p>}
          {step.error && <p className="activity-error">{step.error}</p>}
          {step.fallback && <p className="muted">Recovery · {step.fallback}</p>}
          {observation.summary && <p>{observation.summary}</p>}
          {observation.generated_artifacts?.length > 0 && <p className="muted">Generated · {observation.generated_artifacts.join(', ')}</p>}
          {observation.tables && <p className="muted">Available tables · {observation.tables.join(', ')}</p>}
          {observation.row_count != null && <p className="muted">Observations returned · {observation.row_count}</p>}
          {observation.method && <p className="muted">{observation.method}</p>}
          {observation.sample?.length > 0 && <Table columns={Object.keys(observation.sample[0])}
            rows={observation.sample} caption={`Observed rows from step ${step.number}`}/>}
          {observation.sql_queries?.map((statement, index) => <QueryCopy key={index} statement={statement}/>)}
        </li>
      })}
    </ol>
    <p className="activity-goal"><strong>Outcome</strong> · {result.status}</p>
  </details>
}

