import { useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useResource } from '../hooks/useResource'
import { api } from '../services/api'
import { Evidence, ResultActions } from '../components/analyst/Evidence'
import FootballPitch from '../components/charts/FootballPitch'
import ResultChart from '../components/charts/ResultChart'
import { format, label, Loading, Notice } from '../components/common/UI'

const forms = ['4-3-3', '4-2-3-1', '4-4-2', '3-5-2', '3-4-3']
const profiles = { GK: ['saves', 'clean_sheets', 'goals_conceded'], DEF: ['tackles', 'interceptions', 'clearances', 'aerial_success', 'passing_accuracy'],
  MID: ['key_passes', 'progressive_passes', 'progressive_carries', 'assists', 'tackles', 'interceptions'],
  FWD: ['goals', 'expected_goals', 'shots', 'shot_accuracy', 'assists', 'key_passes'] }

function TeamPitch({ rows }) {
  const [player, setPlayer] = useState(null)
  return <>
    <FootballPitch title="Optimized lineup on the pitch">
      {['GK', 'DEF', 'MID', 'FWD'].flatMap((group, tier) => {
        const players = rows.filter(row => row.slot.startsWith(group))
        return players.map((row, i) => {
          const x = [13, 39, 66, 96][tier]
          const y = (i + 1) * 80 / (players.length + 1)
          return <g key={row.slot} tabIndex={0} aria-label={row.player_name + ' ' + row.slot}
            onFocus={() => setPlayer(row)} onClick={() => setPlayer(row)}>
            <title>{row.player_name}</title><circle cx={x} cy={y} r="2.6" fill="#1589ff"/>
            <text x={x} y={y + 6} textAnchor="middle" fill="#edf6ff" fontSize="2.8">{row.player_name.split(' ').at(-1).slice(0, 15)}</text>
          </g>
        })
      })}
    </FootballPitch>
    {player && <p className="shot-detail">{player.player_name} · {player.slot} · Score {format(player.performance_score)}</p>}
  </>
}

export default function Scouting({ mode, dataset }) {
  const location = useLocation()
  const capability = useResource(dataset ? `/datasets/${dataset.id}/capabilities` : null)
  const data = capability.data
  const supported = data?.dataset_type === 'player_stats'
  const [choice, setChoice] = useState({})
  const [criteria, setCriteria] = useState({ minimum_minutes: 450 })
  const [position, setPosition] = useState('MID')
  const [metric, setMetric] = useState('')
  const [formation, setFormation] = useState('4-3-3')
  const [locks, setLocks] = useState({})
  const [state, setState] = useState({})
  const [candidate, setCandidate] = useState('')
  const fallback = location.state?.dataset === dataset?.id ? location.state : null
  const competition = choice.competition || fallback?.competition || data?.competitions[0] || ''
  const availableSeasons = data?.pairs?.filter(pair => pair.competition === competition).map(pair => pair.season) || []
  const preferredSeason = choice.season || fallback?.season
  const season = availableSeasons.includes(preferredSeason) ? preferredSeason : availableSeasons[0] || ''
  const scope = { dataset_id: dataset?.id, competition, season }
  const roster = useResource(supported ? '/players?' + new URLSearchParams(scope) : null)
  const players = roster.data?.rows ?? []
  const ref = choice.reference ?? JSON.stringify([fallback?.player_id || '', fallback?.team || ''])
  const [id, club] = JSON.parse(ref)
  const headings = { similar: 'AI Player Scout', gems: 'Hidden Gems', lineup: 'Starting XI' }

  function criterion(key, value) {
    setCriteria(current => ({ ...current, [key]: value }))
  }
  function chooseScope(key, value) {
    setChoice(current => ({ ...current, [key]: value, reference: JSON.stringify(['', '']) }))
    setState({})
    setLocks({})
  }
  async function run(event) {
    event.preventDefault()
    const body = { ...scope, ...Object.fromEntries(Object.entries(criteria).filter(([, value]) => value !== '')) }
    const path = mode === 'lineup' ? '/lineups/optimize' : mode === 'similar' ? '/scouting/similar' : '/scouting/hidden-gems'
    if (mode === 'similar') Object.assign(body, { player_id: id, reference_team: club })
    if (mode === 'gems') Object.assign(body, { position, metric: metric || null })
    if (mode === 'lineup') Object.assign(body, { formation, locks })
    setState({ pending: true })
    setCandidate('')
    try {
      setState({ result: await api(path, { body }), replay: { path, body } })
    } catch (error) {
      setState({ error: error.message })
    }
  }
  const result = state.result
  const pair = result?.comparisons?.[candidate || result.rows[0]?.player_id]
  return <>
    <header className="page-heading"><h1>{headings[mode]}<span>.</span></h1>
      <p>{mode === 'similar' ? 'Compare statistical profiles within a position and season.' : mode === 'gems' ? 'Find players above a recorded positional benchmark.' : 'Optimize a unique starting team for recorded positional performance.'}</p></header>
    {capability.loading && <Loading>Checking dataset capabilities…</Loading>}
    {!capability.loading && !supported && <Notice>Upload player season statistics with stable IDs, competition, season, team, position and minutes in <Link to="/data">Data Hub</Link>.</Notice>}
    {supported && <form className="panel filters" onSubmit={run}>
      <label>Competition<select value={competition} onChange={event => chooseScope('competition', event.target.value)}>{data.competitions.map(value => <option key={value}>{value}</option>)}</select></label>
      <label>Season<select value={season} onChange={event => chooseScope('season', event.target.value)}>{availableSeasons.map(value => <option key={value}>{value}</option>)}</select></label>
      {mode === 'similar' && <label>Reference player<select required value={ref} onChange={event => setChoice({ ...choice, reference: event.target.value })}>
        <option value={JSON.stringify(['', ''])}>Choose a player</option>
        {players.map(row => <option key={row.player_id + ':' + row.team} value={JSON.stringify([row.player_id, row.team])}>{row.player_name} · {row.team} · {row.player_id}</option>)}
      </select></label>}
      {mode === 'gems' && <>
        <label>Position<select value={position} onChange={event => { setPosition(event.target.value); setMetric('') }}>
          {Object.keys(profiles).map(item => <option key={item}>{item}</option>)}</select></label>
        <label>Metric<select value={metric} onChange={event => setMetric(event.target.value)}>
          <option value="">Position composite</option>{profiles[position].map(item => <option value={item} key={item}>{label(item)}</option>)}</select></label>
        <label>Minimum percentile<input type="number" min="0" max="100" value={criteria.minimum_percentile ?? 80} onChange={event => criterion('minimum_percentile', Number(event.target.value))}/></label>
      </>}
      {mode === 'lineup' && <label>Formation<select value={formation} onChange={event => { setFormation(event.target.value); setLocks({}); setState({}) }}>
        {forms.map(item => <option key={item}>{item}</option>)}</select></label>}
      <label>Minimum minutes<input type="number" min="0" value={criteria.minimum_minutes} onChange={event => criterion('minimum_minutes', Number(event.target.value))}/></label>
      <label>Maximum age<input type="number" min="12" max="100" value={criteria.maximum_age ?? ''} onChange={event => criterion('maximum_age', event.target.value === '' ? '' : Number(event.target.value))}/></label>
      {mode === 'lineup' && <label>Minimum age<input type="number" min="12" max="100" value={criteria.minimum_age ?? ''} onChange={event => criterion('minimum_age', event.target.value === '' ? '' : Number(event.target.value))}/></label>}
      <label>Club<select value={criteria.club ?? ''} onChange={event => criterion('club', event.target.value)}>
        <option value="">All clubs</option>{[...new Set(players.map(row => row.team))].sort().map(item => <option key={item}>{item}</option>)}</select></label>
      {mode === 'lineup' && <label>Nationality<select value={criteria.nationality ?? ''} onChange={event => criterion('nationality', event.target.value)}>
        <option value="">All nationalities</option>{[...new Set(players.map(row => row.nationality).filter(Boolean))].sort().map(item => <option key={item}>{item}</option>)}</select></label>}
      {data.supported_metrics.includes('market_value') && <>
        <label>{mode === 'lineup' ? 'Total budget' : 'Maximum market value'}<input type="number" min="1" value={criteria.maximum_value ?? ''}
          onChange={event => criterion('maximum_value', event.target.value === '' ? '' : Number(event.target.value))}/></label>
        <label>Currency<input maxLength={3} required={Boolean(criteria.maximum_value)} value={criteria.currency ?? ''} onChange={event => criterion('currency', event.target.value.toUpperCase())}/></label>
        <label>Valuation date<input type="date" required={Boolean(criteria.maximum_value)} value={criteria.valuation_date ?? ''} onChange={event => criterion('valuation_date', event.target.value)}/></label>
      </>}
      <button className="primary swap" disabled={state.pending || (mode === 'similar' && !id)}>{mode === 'lineup' ? 'Optimize lineup' : mode === 'gems' ? 'Find performers' : 'Find similar players'}</button>
    </form>}
    {(state.pending || roster.loading) && <Loading>Evaluating recorded player statistics…</Loading>}
    {(state.error || roster.error || capability.error) && <Notice error>{state.error || roster.error || capability.error}</Notice>}
    {result && <section className="panel section-panel"><h2>{result.title}</h2><p>{result.summary}</p>
      {mode === 'similar' && pair?.length >= 3 && <>
        <label className="inline-select">Candidate<select value={candidate || result.rows[0]?.player_id} onChange={event => setCandidate(event.target.value)}>
          {result.rows.map(row => <option key={row.player_id} value={row.player_id}>{row.player_name} · {format(row.similarity)}</option>)}</select></label>
        <p className="muted">Each axis shows the share of the larger recorded value within this pair. The table below shows the raw per-90 figures or percentages.</p>
        <ResultChart spec={{ type: 'radar', title: 'Pair-normalized statistical profile', x_key: 'metric', y_keys: ['reference', 'candidate'] }}
          rows={pair.map(row => {
            const max = Math.max(row.reference, row.candidate, 1e-12)
            return { metric: label(row.metric), reference: 100 * row.reference / max, candidate: 100 * row.candidate / max }
          })} domain={[0, 100]}/>
        <Evidence result={{ tables: { 'Metric comparison': pair } }}/>
      </>}
      {mode === 'lineup' && result.rows.length > 0 && <>
        <TeamPitch rows={result.rows}/>
        <div className="options">{result.rows.map(row => <label className="pill" key={row.slot}>
          <input type="checkbox" checked={locks[row.slot] === row.player_id} onChange={event => setLocks(current => {
            const next = { ...current }
            if (event.target.checked) next[row.slot] = row.player_id
            else delete next[row.slot]
            return next
          })}/> {row.slot} · {row.player_name}</label>)}</div>
      </>}
      {result.rows.length > 0 && <div className="options">
        <Link className="secondary" to="/" state={{ dataset: dataset.id,
          analysisContext: { name: mode, arguments: Object.fromEntries(Object.entries(result.filters).filter(([key]) => key !== 'dataset_id')) },
          question: `Compare the recorded player statistics for IDs ${result.rows.slice(0, 3).map(row => row.player_id).join(', ')} in ${competition} ${season}. Keep club stints separate.` }}>Ask AI Analyst</Link>
        {mode === 'gems' && <Link className="secondary" to="/player-scout" state={{ dataset: dataset.id, competition, season, player_id: result.rows[0].player_id, team: result.rows[0].team }}>Compare top player</Link>}
      </div>}
      <ResultActions title={result.title} dataset={dataset.id} result={result} replay={state.replay}/>
      <Evidence result={result}/>
    </section>}
  </>
}

