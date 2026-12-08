import { useState } from 'react'
import { Check, ChevronDown, Clock3, Code2, Copy, Layers, Sparkles } from 'lucide-react'
import Activity from './Activity'
import VisualizationGallery from '../charts/VisualizationGallery'
import ResultChart from '../charts/ResultChart'
import { Table } from '../common/UI'
import { ResultActions } from './Evidence'

export default function Answer({ result, clarify, pending, question, switchDataset }) {
  const [copy, setCopy] = useState('')
  const [clarification, setClarification] = useState('')
  if (!result) return null
  async function copySql() {
    try {
      await navigator.clipboard.writeText(result.sql)
      setCopy('Copied')
    } catch {
      setCopy('Select the SQL to copy')
    }
  }
  return <article className={'answer panel ' + (result.status === 'error' ? 'answer-error' : '')}>
    <div className="answer-label"><Sparkles size={16}/> PitchIQ Analyst</div>
    <p className="answer-text">{result.answer}</p>
    {result.recommended_dataset && switchDataset && <div className="options">
      <button className="secondary" disabled={pending} onClick={() => switchDataset(result.recommended_dataset.id)}>
        Use {result.recommended_dataset.name}
      </button>
    </div>}
    {result.status === 'clarification' && result.clarification_options.length > 0 &&
      <div className="options">{result.clarification_options.map(option => <button className="secondary" disabled={pending} key={option} onClick={() => clarify(option)}>{option}</button>)}</div>}
    {result.status === 'clarification' && !result.clarification_options.length && <form className="options" onSubmit={event => {
      event.preventDefault(); if (clarification.trim()) clarify(clarification.trim())
    }}><input className="snapshot-name" value={clarification} onChange={event => setClarification(event.target.value)}
      aria-label="Clarification answer" maxLength={240} required/><button className="secondary" disabled={pending}>Continue analysis</button></form>}
    <Activity result={result}/>
    {result.insights?.length > 0 && <ul className="insights">{result.insights.map((insight, i) => <li key={i}>{insight}</li>)}</ul>}
    <VisualizationGallery result={result}/>
    {!result.visualizations?.length && <ResultChart spec={result.chart} rows={result.rows ?? []}/>}
    {result.selected_metrics?.length > 0 && <div className="options">{result.selected_metrics.map((metric, i) => <span className="pill" key={i}>{metric}</span>)}</div>}
    {result.rows?.length > 0 && <ResultActions title={result.query_purpose || question} result={result} dataset={result.data_source.id} question={question}/>}
    {result.rows?.length > 0 && <details open={result.chart?.type === 'table'}>
      <summary><Layers size={17}/> Result table <span>{result.row_count} rows</span><ChevronDown size={16}/></summary>
      <Table columns={result.columns} rows={result.rows} caption="Query results"/>
    </details>}
    {result.analysis && <details><summary><Code2 size={17}/> Calculation and executed SQL <ChevronDown size={16}/></summary>
      <p className="muted">{result.analysis.calculation_method}</p>
      {result.analysis.sql_queries?.map((query, index) => <div key={index}>
        <pre tabIndex={0}><code>{query.sql}</code></pre><p className="muted">Parameters · {JSON.stringify(query.parameters)}</p>
      </div>)}
    </details>}
    {result.sql && <details>
      <summary><Code2 size={17}/> Executed SQL <ChevronDown size={16}/></summary>
      <div className="sql-tools"><span>{result.query_purpose}</span><button className="secondary" onClick={copySql}>{copy === 'Copied' ? <Check size={15}/> : <Copy size={15}/>}<span aria-live="polite">{copy || 'Copy SQL'}</span></button></div>
      <pre tabIndex={0} aria-label="Executed read-only SQL"><code>{result.sql}</code></pre>
    </details>}
    {result.limitations?.length > 0 && <ul className="limitations">{result.limitations.map((item, i) => <li key={i}>{item}</li>)}</ul>}
    {Object.keys(result.coverage ?? {}).length > 0 && <details><summary>Dataset coverage <ChevronDown size={16}/></summary>
      <ul className="limitations">{Object.entries(result.coverage).map(([name, item]) => <li key={name}>{name} · {item.recorded} / {item.total} team matches</li>)}</ul></details>}
    {result.workflow_steps?.length > 0 && <details><summary>Workflow <ChevronDown size={16}/></summary>
      <ul className="workflow">{result.workflow_steps.map((step, i) => <li key={i}><Check size={15}/>{step}</li>)}</ul>
    </details>}
    {result.data_source && <footer className="answer-footer"><span>{/^https:\/\//.test(result.data_source.source) ? <a href={result.data_source.source} target="_blank" rel="noreferrer">{result.data_source.name}</a> : result.data_source.name}</span>
      {result.execution_time_ms != null && <span><Clock3 size={14}/>{result.execution_time_ms} ms</span>}</footer>}
  </article>
}
