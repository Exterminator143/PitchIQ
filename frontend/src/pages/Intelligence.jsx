import { useState } from 'react'
import { ArrowUpRight, Compass } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, scoped } from '../services/api'
import { useResource } from '../hooks/useResource'
import { Evidence, ResultActions } from '../components/analyst/Evidence'
import { format, label, Loading, Notice, Stat } from '../components/common/UI'
import ResultChart from '../components/charts/ResultChart'

const pages = {
  discover: ['Explore Stats', 'Investigate league-wide outliers with recorded match data.', 'Discover insights'],
  opposition: ['Next Opponent', 'Prepare an evidence-backed report on a selected opponent.', 'Generate opposition report'],
  trend: ['Form & Trends', 'Track changes over time using recorded fixtures and rolling averages.', 'Analyze trend'],
}
const metrics = ['points', 'goals_for', 'goals_against', 'shots', 'shots_on_target', 'shot_accuracy',
  'conversion_rate', 'clean_sheet', 'yellow_cards', 'red_cards']

export default function Intelligence({ mode, dataset, overview }) {
  const [selectedSeason, setSeason] = useState('')
  const [team, setTeam] = useState('')
  const [own, setOwn] = useState('')
  const [category, setCategory] = useState('all')
  const [metric, setMetric] = useState('points')
  const [window, setWindow] = useState(5)
  const [venue, setVenue] = useState('all')
  const [interpret, setInterpret] = useState(true)
  const [state, setState] = useState({})
  const [chosenCompetition, setCompetition] = useState('')
  const competitions = overview.data?.competitions || []
  const competition = competitions.length > 1 ? chosenCompetition || competitions[0] : undefined
  const seasons = competition ? (overview.data?.competition_seasons || [])
    .filter(pair => pair.competition === competition).map(pair => pair.season) : overview.data?.seasons || []
  const season = selectedSeason || seasons[0]
  const teamList = useResource(dataset?.football && season ? scoped('/analytics/teams', dataset.id, season, competition) : null)
  const teams = teamList.data?.teams || []
  const activeTeam = team || (mode === 'discover' ? '' : teams[0] || '')
  const [heading, introduction, action] = pages[mode]

  async function run(event) {
    event.preventDefault()
    setState({ pending: true })
    const context = { dataset_id: dataset.id, season, competition }
    const request = mode === 'discover' ? { path: '/discover', body: { ...context, team: team || null, category } }
      : mode === 'opposition' ? { path: '/opposition/report', body: { ...context, team: activeTeam, own_team: own || null, interpret } }
      : { path: scoped('/trends/team', dataset.id, season, competition) +
          '&' + new URLSearchParams({ team: activeTeam, metric, window, venue }) }
    try {
      const result = await api(request.path, { body: request.body })
      setState({ result, request })
    } catch (error) {
      setState({ error: error.message })
    }
  }

  const result = state.result
  return <>
    <header className="page-heading"><h1>{heading}<span>.</span></h1><p>{introduction}</p></header>
    {!dataset?.football ? <Notice>Choose or upload a team-match dataset in <Link to="/data">Data Hub</Link>.</Notice> :
      <form className="panel filters" onSubmit={run}>
        {competitions.length > 1 && <label>Competition<select value={competition} onChange={event => {
          setCompetition(event.target.value); setSeason(''); setTeam(''); setOwn(''); setState({})
        }}>{competitions.map(item => <option key={item}>{item}</option>)}</select></label>}
        <label>Season<select value={season || ''} onChange={event => { setSeason(event.target.value); setTeam(''); setOwn(''); setState({}) }}>
          {seasons.map(item => <option key={item}>{item}</option>)}
        </select></label>
        <label>{mode === 'opposition' ? 'Opponent' : 'Team'}<select value={activeTeam} onChange={event => { setTeam(event.target.value); if (event.target.value === own) setOwn('') }}>
          {mode === 'discover' && <option value="">All clubs</option>}
          {teams.map(item => <option key={item}>{item}</option>)}
        </select></label>
        {mode === 'discover' && <label>Category<select value={category} onChange={event => setCategory(event.target.value)}>
          {['all', 'attack', 'defence', 'efficiency', 'form', 'discipline'].map(item => <option value={item} key={item}>{label(item)}</option>)}
        </select></label>}
        {mode === 'opposition' && <>
          <label>Reference team<select value={own} onChange={event => setOwn(event.target.value)}>
            <option value="">None</option>{teams.filter(item => item !== activeTeam).map(item => <option key={item}>{item}</option>)}
          </select></label>
          <label className="inline-check"><input type="checkbox" checked={interpret} onChange={event => setInterpret(event.target.checked)}/> Gemini commentary</label>
        </>}
        {mode === 'trend' && <>
          <label>Metric<select value={metric} onChange={event => setMetric(event.target.value)}>
            {metrics.map(item => <option value={item} key={item}>{label(item)}</option>)}
          </select></label>
          <label>Rolling window<select value={window} onChange={event => setWindow(Number(event.target.value))}>
            {[3, 5, 8, 10, 15].map(item => <option key={item}>{item}</option>)}
          </select></label>
          <label>Venue<select value={venue} onChange={event => setVenue(event.target.value)}>
            {['all', 'home', 'away'].map(item => <option value={item} key={item}>{label(item)}</option>)}
          </select></label>
        </>}
        <button className="primary swap" disabled={!season || state.pending || (mode !== 'discover' && !activeTeam)}><Compass size={16}/>{action}</button>
      </form>}
    {(state.pending || teamList.loading) && <Loading>{state.pending ? 'Analyzing recorded fixtures…' : 'Loading teams…'}</Loading>}
    {(state.error || teamList.error || overview.error) && <Notice error>{state.error || teamList.error || overview.error}</Notice>}
    {result && <section className="panel section-panel">
      <h2>{result.title}</h2><p className="muted">{result.summary}</p>
      {result.insights?.length > 0 && <ul className="insights">{result.insights.map((insight, index) => <li key={index}>{insight}</li>)}</ul>}
      {result.metrics && <dl className="evidence-metrics">{Object.entries(result.metrics).filter(([, value]) => value != null).map(([key, value]) =>
        <div key={key}><dt>{label(key)}</dt><dd>{format(value)}</dd></div>)}</dl>}
      {mode === 'discover' && result.rows.length > 0 && <div className="grid-two discovery-grid">{result.rows.map(row => {
        const question = `Compare ${row.team}'s ${row.finding.toLowerCase()} with other teams in ${result.season}. Explain the recorded differences.`
        const chartRows = [{ label: row.team, value: row.value }, { label: 'League mean', value: row.league_mean }]
        return <article className="stat" key={row.metric}><Stat title={row.finding} value={row.value}
          detail={`${row.team} · ${row.recorded} of ${row.matches} matches · ${row.peer_teams} eligible clubs`}/>
          <ResultChart rows={chartRows} spec={{ type: 'bar', title: row.finding, x_key: 'label', y_keys: ['value'] }}/>
          <Link className="secondary" to="/" state={{ dataset: dataset.id, question }}>Explore with AI Analyst <ArrowUpRight size={14}/></Link>
          <ResultActions title={`${row.team} — ${row.finding}`} dataset={dataset.id} replay={state.request}
            result={{ ...result, rows: [row], chart: null }}/>
        </article>
      })}</div>}
      {mode !== 'discover' && <Link className="secondary" to="/" state={{ dataset: dataset.id,
        analysisContext: { name: mode, arguments: Object.fromEntries(Object.entries({ season: result.season, ...result.filters }).filter(([key]) => key !== 'dataset_id')) },
        question: `${mode === 'trend' ? 'Analyze the performance trend for' : 'Prepare an evidence-based opposition analysis for'} ${result.filters.team} in ${result.season}. ${mode === 'trend' ? 'Focus on ' + label(result.filters.metric) + ' and ' + result.filters.venue + ' fixtures.' : 'Focus on results, shot metrics and recent form.'}` }}>
        Explore with AI Analyst <ArrowUpRight size={14}/></Link>}
      <ResultActions title={result.title} result={result} dataset={dataset.id} replay={state.request}/>
      <Evidence result={result} showRows={mode !== 'discover'}/>
    </section>}
  </>
}

