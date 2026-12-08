import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useResource } from '../hooks/useResource'
import { api } from '../services/api'
import { SpatialEvidence, TrackingEvidence } from '../components/charts/SpatialEvidence'
import FootballPitch from '../components/charts/FootballPitch'
import { Evidence, ResultActions } from '../components/analyst/Evidence'
import { DatasetPicker, format, label, Loading, Notice, Stat } from '../components/common/UI'

const fields = { team: 'Team', match_id: 'Match', player_id: 'Player', shot_type: 'Shot type',
  body_part: 'Body part', play_pattern: 'Play pattern' }

function ShotMap({ result, title }) {
  const [active, setActive] = useState(null)
  function mark(shot) {
    const selected = active?.shot_id === shot.shot_id
    const radius = shot.xg == null ? .8 : .8 + 2.65 * Math.sqrt(shot.xg)
    const color = shot.outcome === 'Goal' ? '#f7d77b' : '#1589ff'
    const description = [shot.player_name || shot.team, `${shot.minute}′`, shot.outcome,
      shot.xg == null ? 'xG unavailable' : `xG ${format(shot.xg)}`, shot.body_part, shot.shot_type].filter(Boolean).join(' · ')
    return <circle key={shot.match_id + shot.shot_id} cx={shot.x} cy={shot.y} r={radius}
      fill={shot.xg == null ? '#11243a' : color} fillOpacity={.72} stroke={selected ? '#ffffff' : color}
      strokeWidth={selected ? .65 : .35} tabIndex={0} aria-label={description}
      onPointerEnter={() => setActive(shot)} onFocus={() => setActive(shot)} onClick={() => setActive(shot)}><title>{description}</title></circle>
  }
  return <div>
    <FootballPitch title={title || 'Plot of recorded shots toward the right goal'}>{result.rows.map(mark)}</FootballPitch>
    <p className="muted">Attack toward the right · Gold marks a goal · Hollow marks missing xG</p>
    {active && <p className="shot-detail" role="status">{active.player_name || active.team} · {active.minute}′ · {active.outcome} · xG {format(active.xg)} · {active.body_part || 'Unrecorded body part'} · {active.shot_type || 'Unrecorded shot type'}</p>}
  </div>
}

export default function Tactics({ dataset, datasets, choose }) {
  const compatible = datasets.filter(item => item.tables?.includes('shots') || item.tables?.includes('tracking_frames'))
  const datasetPicker = <DatasetPicker label="Tactical dataset" datasets={compatible} selected={dataset?.id} choose={choose}
    placeholder="Choose a shot or tracking dataset"/>
  const capability = useResource(dataset ? `/datasets/${dataset.id}/capabilities` : null)
  const data = capability.data
  const supported = data?.supported_features.includes('shot_maps')
  const [competitionChoice, chooseCompetition] = useState('')
  const [seasonChoice, chooseSeason] = useState('')
  const competition = competitionChoice || data?.competitions[0] || ''
  const availableSeasons = data?.pairs?.filter(pair => pair.competition === competition).map(pair => pair.season) || []
  const season = availableSeasons.includes(seasonChoice) ? seasonChoice : availableSeasons[0] || ''
  const scope = { dataset_id: dataset?.id, competition, season }
  const options = useResource(supported && competition && season ? '/tactics/options?' + new URLSearchParams(scope) : null)
  const [filters, select] = useState({})
  const [state, setState] = useState({})
  const [comparison, setComparison] = useState('')
  const result = state.result
  function changed(key, value) {
    select(current => ({ ...current, [key]: value }))
  }
  async function run(event) {
    event.preventDefault()
    const first = { ...scope, ...Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== '')) }
    setState({ pending: true })
    try {
      if (comparison) {
        const output = await api('/tactics/compare', { body: { first, second: { ...first, team: comparison, player_id: null } } })
        setState({ result: output.first, compared: output.second })
      } else {
        setState({ result: await api('/tactics/shots?' + new URLSearchParams(first)) })
      }
    } catch (error) {
      setState({ error: error.message })
    }
  }
  if (dataset?.dataset_type === 'tracking') return <>
    <header className="page-heading"><h1>Tactical Analysis<span>.</span></h1><p>Explore recorded tracking frames.</p></header>
    {datasetPicker}
    <TrackingEvidence dataset={dataset}/>
  </>
  return <>
    <header className="page-heading"><h1>Tactical Analysis<span>.</span></h1><p>Explore recorded shot locations and source expected goals.</p></header>
    {datasetPicker}
    {capability.loading && <Loading>Checking dataset capabilities…</Loading>}
    {!capability.loading && !supported && compatible.length === 0 && <Notice>Select a StatsBomb or compatible 120 × 80 event dataset in <Link to="/data">Data Hub</Link>.</Notice>}
    {supported && <form className="panel filters" onSubmit={run}>
      <label>Competition<select value={competition} onChange={event => { chooseCompetition(event.target.value); select({}); setComparison(''); setState({}) }}>
        {data.competitions.map(item => <option key={item}>{item}</option>)}</select></label>
      <label>Season<select value={season} onChange={event => { chooseSeason(event.target.value); select({}); setComparison(''); setState({}) }}>
        {availableSeasons.map(item => <option key={item}>{item}</option>)}</select></label>
      {Object.entries(fields).map(([key, name]) => options.data?.[key]?.length > 0 && <label key={key}>{name}
        <select aria-label={name} value={filters[key] || ''} onChange={event => changed(key, event.target.value)}>
          <option value="">All</option>{options.data[key].map(item => <option value={item.id} key={item.id + item.name}>{item.name}</option>)}</select>
      </label>)}
      {options.data?.team?.length > 1 && <label>Compare with team<select aria-label="Compare with team" value={comparison} onChange={event => setComparison(event.target.value)}>
        <option value="">None</option>{options.data.team.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>}
      {data.supported_metrics.includes('xg') && <label>Minimum xG<input type="number" min="0" max="1" step=".01" value={filters.min_xg ?? ''}
        onChange={event => changed('min_xg', event.target.value === '' ? '' : Number(event.target.value))}/></label>}
      <label>From minute<input type="number" min="0" max="180" value={filters.from_minute ?? 0} onChange={event => changed('from_minute', Number(event.target.value))}/></label>
      <label>Through minute<input type="number" min="0" max="180" value={filters.to_minute ?? 180} onChange={event => changed('to_minute', Number(event.target.value))}/></label>
      <label className="inline-check"><input type="checkbox" checked={filters.goals_only || false} onChange={event => changed('goals_only', event.target.checked)}/> Goals only</label>
      <button className="primary swap" disabled={state.pending}>Plot shots</button>
    </form>}
    {state.pending && <Loading>Loading recorded shot locations…</Loading>}
    {(state.error || options.error || capability.error) && <Notice error>{state.error || options.error || capability.error}</Notice>}
    {result && <div className={state.compared ? 'grid-two' : 'stat-grid'}>
      {[result, ...(state.compared ? [state.compared] : [])].map((item, index) => <section className="panel section-panel" key={item.analysis_id}>
        <h2>{item.filters.team || (index === 0 ? 'Selected shots' : 'Comparison shots')}</h2>
        {dataset.source_url && <p className="muted">Data source · <a href={dataset.source_url} target="_blank" rel="noreferrer">{dataset.source}</a></p>}
        <div className="evidence-metrics">{Object.entries(item.metrics).map(([key, value]) => <Stat key={key} title={label(key)} value={value}/>)}</div>
        <ShotMap result={item}/>
        {item.filters.match_id && item.filters.team && data.visualizations?.includes('Passing networks') &&
          <SpatialEvidence result={item}/>}
        {data.visualizations?.includes('Passing networks') && (!item.filters.match_id || !item.filters.team) &&
          <p className="muted">Select one match and team to display the event heatmap and completed pass links.</p>}
        <div className="options">
          <Link className="secondary" to="/" state={{ dataset: dataset.id, analysisContext: { name: 'shots', arguments: Object.fromEntries(Object.entries(item.filters).filter(([key]) => key !== 'dataset_id')) }, question: `Analyze recorded shot locations in ${item.competition} ${item.season}${item.filters.team ? ' for ' + item.filters.team : ''}. Use the shots table and report xG coverage.` }}>Ask AI Analyst</Link>
        </div>
        <ResultActions title="Shot locations" result={item} dataset={dataset.id}
          replay={{ path: '/tactics/shots?' + new URLSearchParams(Object.entries(item.filters).filter(([, value]) => value != null)) }}/>
        <details><summary>Shot table</summary><Evidence result={item}/></details>
      </section>)}
    </div>}
  </>
}

