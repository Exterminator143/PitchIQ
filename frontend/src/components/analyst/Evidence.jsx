import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Bookmark, Download } from 'lucide-react'
import { exportCsv, saveAnalysis } from '../../services/analyses'
import { Table } from '../common/UI'
import ResultChart from '../charts/ResultChart'

export function ResultActions({ title, result, dataset, question, replay, allowSave = true }) {
  const [status, setStatus] = useState('')
  const [working, setWorking] = useState(false)
  const kind = { '/discover': 'discover', '/opposition/report': 'opposition', '/predictions/match': 'prediction', '/scenarios/simulate': 'simulation',
    '/scouting/similar': 'similar', '/scouting/hidden-gems': 'gems', '/lineups/optimize': 'lineup' }[replay?.path]
  const shotReport = result.analysis_type === 'shots' ? { ...result.filters, kind: 'shots' } : null
  const report = kind ? { ...replay.body, kind } : question ? { dataset_id: dataset, question, kind: 'question' } : shotReport
  async function download() {
    setWorking(true)
    setStatus('')
    try {
      await exportCsv(title, result.columns, result.rows)
      setStatus('CSV downloaded.')
    } catch (error) {
      setStatus(error.message)
    } finally {
      setWorking(false)
    }
  }
  function save() {
    try {
      saveAnalysis({ title, result, dataset, question, replay })
      setStatus('Saved to Saved Analyses.')
    } catch {
      setStatus('Could not save the snapshot. Remove an older analysis and try again.')
    }
  }
  return <div className="options">
    {result.rows?.length > 0 && <button className="secondary" disabled={working} onClick={download}><Download size={15}/> Export CSV</button>}
    {allowSave && <button className="secondary" onClick={save}><Bookmark size={15}/> Save analysis</button>}
    {allowSave && report && <Link className="secondary" to="/reports" state={{ analysis: report }}>Generate report</Link>}
    {status && <span className="muted" role="status">{status}</span>}
  </div>
}

export function Evidence({ result, showRows = true }) {
  return <>
    {result.chart && <ResultChart spec={result.chart} rows={result.rows}/>}
    {showRows && result.rows?.length > 0 && <Table columns={result.columns} rows={result.rows} caption={result.title}/>}
    {Object.entries(result.tables || {}).map(([title, rows]) => rows.length > 0 && <details key={title}>
      <summary>{title} <span>{rows.length} rows</span></summary><Table columns={Object.keys(rows[0])} rows={rows} caption={title}/>
    </details>)}
    {(result.calculation_method || result.sql_queries?.length || result.sql) && <details>
      <summary>SQL and methodology</summary>
      {result.calculation_method && <p className="muted">{result.calculation_method}</p>}
      {(result.sql_queries || (result.sql ? [{ sql: result.sql }] : [])).map((query, index) =>
        <div key={index}><pre tabIndex={0}><code>{query.sql}</code></pre>
          {query.parameters && <p className="muted">Bound parameters · {JSON.stringify(query.parameters)}</p>}</div>)}
    </details>}
    {result.limitations?.length > 0 && <ul className="limitations">{result.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul>}
    {result.workflow_steps?.length > 0 && <details><summary>Completed steps</summary>
      <ul className="limitations">{result.workflow_steps.map((item, index) => <li key={index}>{item}</li>)}</ul></details>}
    <footer className="answer-footer"><span>{result.data_source?.name} {result.season && ' · ' + result.season}</span>
      {result.execution_time_ms != null && <span>{result.execution_time_ms} ms</span>}</footer>
  </>
}

