import { useState } from 'react'
import { ArrowUpRight, Plus, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, scoped } from '../services/api'
import { useResource } from '../hooks/useResource'
import { Evidence, ResultActions } from '../components/analyst/Evidence'
import { format, label, Loading, Notice } from '../components/common/UI'

export default function MatchTools({ mode, dataset, overview }) {
  const scenario = mode === 'scenario'
  const [chosenSeason, setSeason] = useState('')
  const [chosenCompetition, setCompetition] = useState('')
  const competitions = overview.data?.competitions || []
  const competition = competitions.length > 1 ? chosenCompetition || competitions[0] : undefined
  const seasons = competition ? (overview.data?.competition_seasons || [])
    .filter(pair => pair.competition === competition).map(pair => pair.season) : overview.data?.seasons || []
  const season = chosenSeason || seasons[0]
  const [homeTeam, setHomeTeam] = useState('')
  const [awayTeam, setAwayTeam] = useState('')
  const [trainingEnd, setTrainingEnd] = useState('')
  const [recentWeight, setRecentWeight] = useState(0)
  const [fixture, setFixture] = useState('')
  const [homeGoals, setHomeGoals] = useState('')
  const [awayGoals, setAwayGoals] = useState('')
  const [changes, setChanges] = useState([])
  const [state, setState] = useState({})
  const resource = useResource(dataset?.football && season ? scoped(scenario ? '/scenarios/fixtures' : '/analytics/teams', dataset.id, season, competition) : null)
  const fixtures = resource.data?.fixtures || []
  const teams = resource.data?.teams || []
  const home = homeTeam || teams[0] || ''
  const away = awayTeam || teams.find(team => team !== home) || ''
  const ready = home && away && home !== away
  const result = state.result
  const matrix = result?.scoreline_matrix?.filter(row => row.home_goals < 7 && row.away_goals < 7) ?? []

  function selectFixture(id) {
    setFixture(id)
    const match = fixtures.find(row => row.match_id === Number(id))
    setHomeGoals(match?.home_goals ?? '')
    setAwayGoals(match?.away_goals ?? '')
  }
  function add(event) {
    event.preventDefault()
    const matchId = Number(fixture)
    setChanges(current => [...current.filter(item => item.match_id !== matchId),
      { match_id: matchId, home_goals: Number(homeGoals), away_goals: Number(awayGoals) }])
    setState({})
  }
  async function run(backtest = false) {
    const scope = { dataset_id: dataset.id, season, competition }
    const request = scenario ? { path: '/scenarios/simulate', body: { ...scope, changes } }
      : backtest ? { path: '/predictions/backtest', body: { ...scope, recent_weight: recentWeight } }
      : { path: '/predictions/match', body: { ...scope, home_team: home, away_team: away,
        training_end: trainingEnd || null, recent_weight: recentWeight } }
    setState({ pending: true })
    try {
      const result = await api(request.path, { body: request.body })
      setState({ result, request })
    } catch (error) {
      setState({ error: error.message })
    }
  }

  return <>
    <header className="page-heading"><h1>{scenario ? 'What-If Tool' : 'Match Hub'}<span>.</span></h1>
      <p>{scenario ? 'Change historical scores and see how the table would move.' : 'Explore modelled outcome probabilities and chronological validation.'}</p></header>
    {!dataset?.football ? <Notice>Choose a match dataset in <Link to="/data">Data Hub</Link>.</Notice> : <>
      <div className="panel filters">{competitions.length > 1 && <label>Competition<select value={competition} onChange={event => {
          setCompetition(event.target.value); setSeason(''); setFixture(''); setHomeTeam(''); setAwayTeam(''); setChanges([]); setState({})
        }}>{competitions.map(item => <option key={item}>{item}</option>)}</select></label>}
        <label>Season<select value={season || ''} disabled={state.pending}
        onChange={event => { setSeason(event.target.value); setHomeTeam(''); setAwayTeam(''); setFixture(''); setChanges([]); setTrainingEnd(''); setState({}) }}>
        {seasons.map(item => <option key={item}>{item}</option>)}</select></label>
        {!scenario && <>
          <label>Home team<select value={home} onChange={event => setHomeTeam(event.target.value)}>{teams.map(team => <option key={team}>{team}</option>)}</select></label>
          <label>Away team<select value={away} onChange={event => setAwayTeam(event.target.value)}>{teams.map(team => <option key={team}>{team}</option>)}</select></label>
          <label>Train through<input type="date" value={trainingEnd} onChange={event => setTrainingEnd(event.target.value)}/></label>
          <label>Recent weighting ({format(recentWeight)})<input type="range" min="0" max="1" step=".1" value={recentWeight} onChange={event => setRecentWeight(Number(event.target.value))}/></label>
          <button className="primary swap" disabled={!ready || state.pending} onClick={() => run()}>Predict match</button>
          <button className="secondary swap" disabled={!season || state.pending} onClick={() => run(true)}>Backtest season</button>
        </>}</div>
      {!scenario && teams.length > 1 && home === away && <Notice>Choose two different teams.</Notice>}
      {scenario && <section className="panel section-panel">
        <h2>Hypothetical fixture changes</h2>
        <form className="filters scenario-form" onSubmit={add}>
          <label>Fixture<select aria-label="Fixture" required value={fixture} onChange={event => selectFixture(event.target.value)}>
            <option value="">Select a fixture</option>{fixtures.map(match => <option key={match.match_id} value={match.match_id}>
              {match.match_date} · {match.home_team} {match.home_goals}–{match.away_goals} {match.away_team}</option>)}
          </select></label>
          <label>Home goals<input type="number" required min="0" max="30" value={homeGoals} onChange={event => setHomeGoals(event.target.value)}/></label>
          <label>Away goals<input type="number" required min="0" max="30" value={awayGoals} onChange={event => setAwayGoals(event.target.value)}/></label>
          <button className="secondary swap" disabled={!fixture || state.pending || (changes.length >= 50 && !changes.some(item => item.match_id === Number(fixture)))}><Plus size={15}/> Add or update</button>
        </form>
        {changes.map(change => {
          const match = fixtures.find(row => row.match_id === change.match_id)
          return <div className="scenario-change" key={change.match_id}><span>{match?.home_team} {change.home_goals}–{change.away_goals} {match?.away_team}</span>
            <button className="icon-button" aria-label={'Remove fixture ' + change.match_id} onClick={() => { setChanges(current => current.filter(item => item !== change)); setState({}) }}><X size={16}/></button></div>
        })}
        <div className="options"><button className="primary" onClick={() => run()} disabled={!changes.length || state.pending}>Simulate standings</button>
          <button className="secondary" onClick={() => { setChanges([]); setFixture(''); setState({}) }} disabled={!changes.length || state.pending}>Reset scenario</button></div>
      </section>}
    </>}
    {(resource.loading || state.pending) && <Loading>{state.pending ? 'Calculating from recorded fixtures…' : 'Loading recorded fixtures…'}</Loading>}
    {(resource.error || state.error) && <Notice error>{state.error || resource.error}</Notice>}
    {result && <section className="panel section-panel">
      <h2>{result.title}</h2><p>{result.summary}</p>
      {result.metrics && <dl className="evidence-metrics">{Object.entries(result.metrics).map(([key, value]) => <div key={key}><dt>{label(key)}</dt><dd>{format(value)}</dd></div>)}</dl>}
      {matrix.length > 0 && <div className="table-scroll">
        <table className="heatmap"><caption>Scoreline probabilities (%) · Home goals down, away goals across</caption>
          <thead><tr><th scope="col">Home / Away</th>{Array.from({length: 7}, (_, i) => <th key={i} scope="col">{i}</th>)}</tr></thead>
          <tbody>{Array.from({length: 7}, (_, h) => <tr key={h}><th scope="row">{h}</th>{Array.from({length: 7}, (_, a) => {
            const probability = matrix.find(cell => cell.home_goals === h && cell.away_goals === a)?.probability
            return <td key={a} style={probability == null ? {} : {background: `rgb(21 137 255 / ${Math.min(0.6, probability * 4)})`}}>{format(probability == null ? 0 : probability * 100)}</td>
          })}</tr>)}</tbody></table></div>}
      {result.analysis_type !== 'backtest' && <Link className="secondary" to="/" state={{ dataset: dataset.id,
        analysisContext: { name: result.analysis_type, arguments: Object.fromEntries(Object.entries(state.request.body).filter(([key]) => key !== 'dataset_id')) },
        question: result.analysis_type === 'simulation' ? 'How do these hypothetical fixtures change the standings?' : `Explain the model inputs and limitations for ${result.title}.` }}>
        Explore with AI Analyst <ArrowUpRight size={14}/></Link>}
      <ResultActions title={result.title} dataset={dataset.id} result={result} replay={state.request}/>
      <Evidence result={result}/>
    </section>}
  </>
}

