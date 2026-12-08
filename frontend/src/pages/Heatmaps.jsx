import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../services/api'
import { addDashboardSnapshot } from '../services/analyses'
import { useResource } from '../hooks/useResource'
import { DatasetPicker, Loading, Notice } from '../components/common/UI'
import VisualizationGallery from '../components/charts/VisualizationGallery'
import { Evidence, ResultActions } from '../components/analyst/Evidence'

const basePath = '/tactics/heatmaps'
const unique = values => [...new Set(values.filter(Boolean))]

export default function Heatmaps({ dataset, datasets, choose }) {
  const compatible = datasets.filter(item => item.tables?.includes('shots') || item.tables?.includes('events'))
  const ready = compatible.some(item => item.id === dataset?.id)
  const query = ready ? basePath + '/options?' + new URLSearchParams({ dataset_id: dataset.id }) : null
  const catalog = useResource(query)
  const matches = catalog.data?.matches ?? []
  const [scope, setScope] = useState({})
  const [filters, setFilters] = useState({ bin_size: 10, smoothing: 4, render_mode: 'smooth', opacity: .95, palette: 'inferno', orientation: 'horizontal', normalization: 'count', start_minute: 0, end_minute: 180 })
  const [state, setState] = useState({})
  const [dashboardMessage, setDashboardMessage] = useState('')
  const competitions = unique(matches.map(match => match.competition))
  const competition = scope.competition || competitions[0] || ''
  const seasons = unique(matches.filter(match => match.competition === competition).map(match => match.season))
  const season = scope.season || seasons[0] || ''
  const fixtures = matches.filter(match => match.competition === competition && match.season === season)
  const matchId = scope.matchId || String(fixtures[0]?.match_id ?? '')
  const detail = useResource(query && matchId ? query + '&match_id=' + encodeURIComponent(matchId) : null)
  const selections = detail.data?.selections ?? []
  const layers = detail.data?.layers ?? {}
  const layer = filters.layer in layers ? filters.layer : Object.keys(layers)[0] || ''
  const teams = unique(selections.map(row => row.team))
  const players = team => [...new Map(selections.filter(row => row.player_id != null && row.player_name &&
    (!team || row.team === team)).map(row => [row.player_id, row])).values()]
  const compare = filters.compare || ''
  const firstHalf = compare === 'halves' ? 'first' : filters.half || 'all'
  const per90 = detail.data?.per90 && filters.player_id && scope.matchId !== '' &&
    firstHalf === 'all' && filters.start_minute === 0 && filters.end_minute === 180 && !compare && !filters.include_shootouts
  const normalization = filters.normalization === 'per90' && !per90 ? 'count' : filters.normalization
  const eventTypes = ['shots', 'xg'].includes(layer) ? ['Shot'] : detail.data?.event_types ?? []

  function change(key, value, resetPlayer) {
    setFilters(current => ({ ...current, [key]: value, ...(resetPlayer ? { [resetPlayer]: '' } : {}) }))
    setState({})
  }

  function changeScope(next) {
    setScope(next)
    setFilters(current => ({ ...current, team: '', teamB: '', player_id: '', playerB: '', event_type: '', half: 'all', compare: '', include_shootouts: false }))
    setState({})
  }

  async function generate(event) {
    event.preventDefault()
    setDashboardMessage('')
    const first = { match_id: matchId, competition, season, layer, team: filters.team || null,
      player_id: filters.player_id || null, event_type: eventTypes.includes(filters.event_type) ? filters.event_type : null,
      half: firstHalf, bin_size: filters.bin_size, smoothing: filters.smoothing, normalization,
      start_minute: filters.start_minute, end_minute: filters.end_minute,
      render_mode: filters.render_mode, opacity: filters.opacity, palette: filters.palette,
      orientation: filters.orientation, include_shootouts: firstHalf === 'all' && Boolean(filters.include_shootouts) }
    const body = compare ? { dataset_id: dataset.id, first, second: compare === 'halves'
      ? { ...first, half: 'second' } : { ...first, team: filters.teamB || null, player_id: filters.playerB || null } }
      : { dataset_id: dataset.id, ...first }
    setState({ pending: true })
    try {
      const path = basePath + (compare ? '/compare' : '/generate')
      const result = await api(path, { body })
      setState({ result, replay: { path, body }, report: { ...body, kind: compare ? 'heatmap_comparison' : 'heatmap' } })
    } catch (error) {
      setState({ error: error.message })
    }
  }

  function subjects(teamKey, playerKey, suffix = '') {
    return <>
      <label>Team{suffix}<select value={filters[teamKey] || ''} onChange={event => change(teamKey, event.target.value, playerKey)}>
        <option value="">Both teams</option>{teams.map(team => <option key={team}>{team}</option>)}</select></label>
      <label>Player{suffix}<select value={filters[playerKey] || ''} onChange={event => change(playerKey, event.target.value)}>
        <option value="">All recorded players</option>{players(filters[teamKey]).map(row =>
          <option key={row.player_id} value={row.player_id}>{row.player_name} · {row.team}</option>)}</select></label>
    </>
  }

  return <>
    <header className="page-heading"><h1>Heatmaps<span>.</span></h1><p>Explore where teams and players recorded actions.</p></header>
    <DatasetPicker label="Heatmap dataset" datasets={compatible} selected={dataset?.id} choose={choose} placeholder="Choose an event dataset"/>
    {!compatible.length && <Notice>Import spatial event data in <Link to="/data">Data Hub</Link>.</Notice>}
    {(catalog.loading || detail.loading || state.pending) && <Loading>Loading spatial evidence…</Loading>}
    {(catalog.error || detail.error || state.error) && <Notice error>{catalog.error || detail.error || state.error}</Notice>}
    {catalog.data && !matches.length && <Notice>No recorded matches are available.</Notice>}
    {fixtures.length > 0 && <form className="panel filters" onSubmit={generate}>
      <label>Competition<select value={competition} onChange={event => changeScope({ competition: event.target.value })}>
        {competitions.map(value => <option key={value}>{value}</option>)}</select></label>
      <label>Season<select value={season} onChange={event => changeScope({ competition, season: event.target.value })}>
        {seasons.map(value => <option key={value}>{value}</option>)}</select></label>
      <label>Match<select value={matchId} onChange={event => changeScope({ competition, season, matchId: event.target.value })}>
        {fixtures.map((item, index) => <option key={item.match_id} value={item.match_id}>{item.title || 'Match ' + (index + 1)}</option>)}</select></label>
      <label>Heatmap type<select value={layer} onChange={event => change('layer', event.target.value, 'event_type')}>
        {Object.entries(layers).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      {subjects('team', 'player_id')}
      <label>Event type<select value={eventTypes.includes(filters.event_type) ? filters.event_type : ''} disabled={!eventTypes.length}
        onChange={event => change('event_type', event.target.value)}>
        <option value="">All supported events</option>{eventTypes.map(value => <option key={value}>{value}</option>)}</select></label>
      <label>Comparison<select value={compare} onChange={event => change('compare', event.target.value)}>
        <option value="">Single heatmap</option><option value="subjects" disabled={layer === 'average_positions'}>Player or team comparison</option>
        <option value="halves" disabled={layer === 'average_positions' || !detail.data?.halves}>First half vs second half</option></select></label>
      {compare === 'subjects' && subjects('teamB', 'playerB', ' B')}
      {compare !== 'halves' && <label>Period<select disabled={!detail.data?.periods?.length} value={firstHalf} onChange={event => change('half', event.target.value)}>
        <option value="all">Full match</option><option value="first" disabled={!detail.data?.periods?.includes(1)}>First half</option>
        <option value="second" disabled={!detail.data?.periods?.includes(2)}>Second half</option>
        <option value="extra" disabled={!detail.data?.periods?.some(period => period === 3 || period === 4)}>Extra time</option></select></label>}
      <label className="heatmap-checkbox"><input type="checkbox" checked={firstHalf === 'all' && Boolean(filters.include_shootouts)}
        disabled={firstHalf !== 'all' || !detail.data?.periods?.includes(5)}
        onChange={event => change('include_shootouts', event.target.checked)}/> Include penalty shootout</label>
      <label>From minute {filters.start_minute}<input type="range" min="0" max={filters.end_minute} value={filters.start_minute}
        onChange={event => change('start_minute', Number(event.target.value))}/></label>
      <label>Through minute {filters.end_minute}<input type="range" min={filters.start_minute} max="180" value={filters.end_minute}
        onChange={event => change('end_minute', Number(event.target.value))}/></label>
      <label>Visualization mode<select value={filters.render_mode} disabled={layer === 'average_positions'} onChange={event => change('render_mode', event.target.value)}>
        <option value="smooth">Smooth Density</option><option value="contours">Contours</option><option value="grid">Grid</option></select></label>
      <label>Orientation<select value={filters.orientation} onChange={event => change('orientation', event.target.value)}>
        <option value="horizontal">Horizontal</option><option value="vertical">Vertical</option></select></label>
      <label>Colour palette<select value={filters.palette} disabled={layer === 'average_positions'} onChange={event => change('palette', event.target.value)}>
        <option value="inferno">Inferno</option><option value="turbo">Turbo (blue to red)</option></select></label>
      <label>Heatmap opacity {Math.round(filters.opacity * 100)}%<input type="range" min=".1" max="1" step=".05"
        disabled={layer === 'average_positions'} value={filters.opacity} onChange={event => change('opacity', Number(event.target.value))}/></label>
      {filters.render_mode === 'grid' && <label>Grid bin size<select value={filters.bin_size}
        disabled={layer === 'average_positions'} onChange={event => change('bin_size', Number(event.target.value))}>
        {[5, 10, 20].map(size => <option key={size} value={size}>{size} pitch units</option>)}</select></label>}
      <label>Gaussian smoothing {filters.smoothing}<input type="range" min="0" max="12" step=".5"
        disabled={layer === 'average_positions' || filters.render_mode === 'grid'} value={filters.smoothing}
        onChange={event => change('smoothing', Number(event.target.value))}/></label>
      <label>Normalization<select value={normalization} disabled={layer === 'average_positions'} onChange={event => change('normalization', event.target.value)}>
        <option value="count">Count / recorded weight</option><option value="density">Normalized density</option><option value="percent">Percentage distribution</option>
        <option value="per90" disabled={!per90}>Per 90 (verified playing minutes)</option></select></label>
      <button className="primary swap" disabled={!layer || detail.loading || state.pending || (compare && layer === 'average_positions')}>
        {compare ? 'Compare heatmaps' : 'Generate heatmap'}</button>
    </form>}
    {state.result && <section>
      <p role="status">{state.result.summary}</p>
      <div className="options">
        <Link className="secondary" to="/reports" state={{ analysis: state.report }}>Create heatmap PDF</Link>
        <ResultActions title={state.result.title} result={state.result} dataset={dataset.id} replay={state.replay}/>
        <button type="button" className="secondary" onClick={() => {
          try {
            addDashboardSnapshot({ title: state.result.title, result: state.result, dataset: dataset.id, replay: state.replay })
            setDashboardMessage('Added to dashboard.')
          } catch (error) {
            setDashboardMessage(error.message)
          }
        }}>Add to dashboard</button>
      </div>
      {dashboardMessage && <p role="status">{dashboardMessage}</p>}
      <VisualizationGallery result={state.result}/>
      <Evidence result={state.result}/>
    </section>}
  </>
}
