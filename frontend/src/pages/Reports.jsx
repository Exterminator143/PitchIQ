import { useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { api, scoped } from '../services/api'
import { useResource } from '../hooks/useResource'
import { Evidence } from '../components/analyst/Evidence'
import { Notice, Loading } from '../components/common/UI'

const base = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api').replace(/\/$/, '')

export default function Reports({ dataset, overview }) {
  const { state } = useLocation()
  const preset = state?.analysis?.dataset_id === dataset?.id ? state?.analysis : null
  const [kind, setKind] = useState(preset ? 'preset' : dataset?.football ? 'season' : 'question')
  const [chosenSeason, setSeason] = useState('')
  const [team, setTeam] = useState('')
  const [question, setQuestion] = useState('')
  const [report, setReport] = useState(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const season = chosenSeason || overview.data?.seasons[0]
  const teams = useResource(dataset?.football && season ? scoped('/analytics/teams', dataset.id, season) : null)
  const activeTeam = team || teams.data?.teams[0] || ''
  async function generate(event) {
    event.preventDefault()
    setPending(true)
    setError('')
    setReport(null)
    const analysis = kind === 'preset' ? preset : kind === 'question' ? { kind, dataset_id: dataset.id, question }
      : { kind, dataset_id: dataset.id, season, ...(kind === 'opposition' ? { team: activeTeam } : {}) }
    try {
      setReport(await api('/reports/generate', { body: { analysis } }))
    } catch (failure) {
      setError(failure.message)
    } finally {
      setPending(false)
    }
  }
  const url = report && base + '/reports/' + report.report_id + '/download'
  return <>
    <header className="page-heading"><h1>My Reports<span>.</span></h1><p>Preview and download attributed evidence from the selected dataset.</p></header>
    {!dataset ? <Notice>Choose a dataset in <Link to="/data">Data Hub</Link>.</Notice> :
      <form className="panel filters" onSubmit={generate}>
        <label>Report type<select value={kind} onChange={event => setKind(event.target.value)}>
          {preset && <option value="preset">Transferred analysis</option>}
          {dataset.football && <><option value="season">Season summary</option><option value="opposition">Team / opposition report</option><option value="discover">Discovery report</option></>}
          <option value="question">Custom question</option>
        </select></label>
        {kind === 'question' && <label>Question<input required maxLength={1400} value={question} onChange={event => setQuestion(event.target.value)}/></label>}
        {!['question', 'preset'].includes(kind) && <label>Season<select value={season || ''} onChange={event => { setSeason(event.target.value); setTeam('') }}>
          {(overview.data?.seasons || []).map(item => <option key={item}>{item}</option>)}</select></label>}
        {kind === 'opposition' && <label>Team<select value={activeTeam} onChange={event => setTeam(event.target.value)}>
          {(teams.data?.teams || []).map(item => <option key={item}>{item}</option>)}</select></label>}
        <button className="primary swap" disabled={pending || (kind === 'opposition' && !activeTeam)}>Generate report</button>
      </form>}
    {pending && <Loading>Generating report from recorded evidence…</Loading>}
    {error && <Notice error>{error}</Notice>}
    {report && <section className="panel section-panel">
      <h2>{report.result.title}</h2><p className="muted">{new Date(report.created).toLocaleDateString()}</p>
      <div className="options"><a className="primary" href={url}>Download PDF</a>
        <a className="secondary" href={url + '?inline=true'} target="_blank" rel="noreferrer">Preview PDF</a></div>
      <p>{report.result.summary || report.result.answer}</p>
      <Evidence result={report.result}/>
    </section>}
  </>
}

