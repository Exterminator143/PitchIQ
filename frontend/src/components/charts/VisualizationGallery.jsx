import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Download, Maximize2 } from 'lucide-react'
import FootballPitch from './FootballPitch'
import ResultChart from './ResultChart'
import { Table } from '../common/UI'
import { ResultActions } from '../analyst/Evidence'

const densityFormat = new Intl.NumberFormat('en', { maximumSignificantDigits: 4 })

function DensityMap({ item }) {
  const [cell, setCell] = useState(null)
  const [zone, setZone] = useState('')
  const selectedZone = item.zones?.find(row => row.zone === zone)
  const high = item.scale || 0
  return <>
    <FootballPitch title={item.title}>
      {item.rows.map(row => {
        const ratio = Math.min(1, Math.abs(row.value) / (high || 1))
        const color = item.difference ? row.value < 0 ? '#61bdff' : '#ff7459' : '#ffce54'
        const description = `x ${row.x}-${row.x + item.bin_size}, y ${row.y}-${row.y + item.bin_size}: ${densityFormat.format(row.value)} ${item.units}`
        return <rect key={row.x + ':' + row.y} x={row.x} y={row.y} width={item.bin_size} height={item.bin_size}
          tabIndex={ratio ? 0 : -1} fill={color} fillOpacity={ratio * .9} aria-label={description}
          onPointerEnter={() => setCell(description)} onFocus={() => setCell(description)} onClick={() => setCell(description)}>
          <title>{description}</title>
        </rect>
      })}
    </FootballPitch>
    <p className="muted">{item.difference ? 'Blue: B higher | Red: A higher | Range +/-' : 'Brighter cells show more recorded activity | Scale 0 to '}
      {densityFormat.format(high)} {item.units}</p>
    {cell && <p className="muted" role="status">{cell}</p>}
    {item.zones?.length > 0 && <div>
      <label className="dataset-field">Pitch zone<select value={zone} onChange={event => setZone(event.target.value)}>
        <option value="">Choose a zone</option>{item.zones.map(row => <option key={row.zone}>{row.zone}</option>)}
      </select></label>
      {selectedZone && <p role="status">{selectedZone.events} recorded events | {selectedZone.percent ?? 0}% of events{item.units === 'Recorded xG' &&
        ` | ${densityFormat.format(selectedZone.weight)} recorded xG`}</p>}
    </div>}
  </>
}

function RenderedPitch({ item }) {
  const [zone, setZone] = useState(null)
  const vertical = item.orientation === 'vertical'
  const zones = item.zones?.slice(8) ?? []
  const attacking = item.zones?.find(row => row.zone === 'Attacking third')
  const top = zones.reduce((best, row) => !best || row.events > best.events ? row : best, null)
  return <div className={'rendered-heatmap' + (vertical ? ' heatmap-vertical' : '')}>
    <div className="heatmap-image">
      <img src={item.png} alt={item.title + ' on a football pitch with a numerical density legend'}/>
      {zones.length > 0 && <svg aria-label="Event counts by pitch zone" className="heatmap-zones"
        viewBox={vertical ? '0 0 80 120' : '0 0 120 80'} style={{ height: item.pitch_height_fraction * 100 + '%' }}>
        {zones.map((row, index) => {
          const x = Math.floor(index / 3) * 40
          const y = index % 3 * 80 / 3
          const description = row.zone + ', ' + row.events + ' recorded events'
          return <rect key={row.zone} tabIndex={0} aria-label={description}
            x={vertical ? 80 - y - 80 / 3 : x} y={vertical ? 80 - x : y}
            width={vertical ? 80 / 3 : 40} height={vertical ? 40 : 80 / 3}
            onPointerEnter={() => setZone(row)} onPointerLeave={() => setZone(null)}
            onFocus={() => setZone(row)} onBlur={() => setZone(null)} onClick={() => setZone(row)}>
            <title>{description}</title>
          </rect>
        })}
      </svg>}
    </div>
    {item.difference && <p className="muted">Blue marks higher activity in B. Red marks higher activity in A.</p>}
    {zones.length > 0 && <>
      <p className="heatmap-zone-status" role="status">{zone
        ? zone.zone + ' | ' + zone.events + ' events (' + zone.percent + '%)'
        : 'Hover over or focus a pitch zone to see its event count.'}</p>
      <dl className="heatmap-stats">
        <div><dt>Recorded events</dt><dd>{item.event_count.toLocaleString()}</dd></div>
        <div><dt>Most active zone</dt><dd>{top.zone} ({top.events})</dd></div>
        <div><dt>Attacking third</dt><dd>{attacking?.percent ?? 0}% ({attacking?.events ?? 0})</dd></div>
      </dl>
    </>}
  </div>
}

function PitchMap({ item }) {
  const max = Math.max(1, ...item.rows.map(row => row.actions || 0))
  return <FootballPitch title={item.title}>
    {item.rows.map((row, i) => {
      if (row.x == null || row.y == null) return null
      const description = [row.player_name || row.passer || row.entity_id, row.recipient, row.outcome, row.position,
        row.minute != null && `${row.minute}′`, row.xg != null && `xG ${row.xg.toFixed(2)}`, row.actions && `${row.actions} actions`].filter(Boolean).join(' · ')
      if (item.kind === 'heat') return <rect key={i} tabIndex={0} aria-label={description} x={row.x} y={row.y} width="10" height="10"
        fill="#ffd26b" opacity={.15 + .65 * row.actions / max}><title>{description}</title></rect>
      if (item.kind === 'links') {
        if (row.end_x == null || row.end_y == null || row.end_x < 0 || row.end_x > 120 || row.end_y < 0 || row.end_y > 80) return null
        return <g key={i} tabIndex={0} aria-label={description}>
          <title>{description}{row.passes ? ` · ${row.passes} passes` : ''}</title>
          <line x1={row.x} y1={row.y} x2={row.end_x} y2={row.end_y} stroke="#8cd2ff" strokeOpacity=".68" strokeWidth={Math.min(2, .35 + (row.passes || 1)/8)}/>
          <circle cx={row.end_x} cy={row.end_y} r=".7" fill="#ffda81"/>
        </g>
      }
      const color = row.side === 'Ball' ? '#fff' : row.side === 'Home' ? '#78c9ff'
        : row.side === 'Away' || row.outcome === 'Goal' ? '#ffd26b' : '#82edac'
      return <circle key={i} tabIndex={0} aria-label={description} cx={row.x} cy={row.y}
        r={row.side === 'Ball' ? 1.1 : 1.25 + 2.1 * Math.sqrt(row.xg || 0)}
        fill={color} fillOpacity=".84" stroke="#102b22" strokeWidth=".3"><title>{description}</title></circle>
    })}
  </FootballPitch>
}

function VisualizationCard({ item, dataset, actions, answer }) {
  const [expanded, setExpanded] = useState(false)
  useEffect(() => {
    if (!expanded) return
    function dismiss(event) {
      if (event.key === 'Escape') setExpanded(false)
    }
    document.addEventListener('keydown', dismiss)
    return () => document.removeEventListener('keydown', dismiss)
  }, [expanded])
  const columns = [...new Set(item.rows.flatMap(row => Object.keys(row)))]
  const result = { rows: item.rows, columns, visualizations: [item], summary: item.method,
    data_source: { id: dataset, name: item.source }, analysis_type: 'visualization' }
  return <article className={'panel section-panel visualization-card' + (item.difference ? ' visualization-difference' : '') + (expanded ? ' visualization-expanded' : '')}>
    <div className="section-top"><h3>{item.title}</h3></div>
    <p className="muted">{[item.scope?.subject_team && item.scope?.opponent &&
      item.scope.subject_team + ' against ' + item.scope.opponent, item.scope?.competition,
      item.scope?.season, item.match].filter(Boolean).join(' | ')}</p>
    <div className="visualization-toolbar">
      <button type="button" className="secondary" aria-pressed={expanded} onClick={() => setExpanded(value => !value)}><Maximize2 size={15}/>{expanded ? 'Exit fullscreen' : 'Fullscreen'}</button>
      {item.png?.startsWith('data:image/png;base64,') &&
        <a className="secondary" download="pitchiq-visualization.png" href={item.png}><Download size={15}/> PNG</a>}
      {item.svg?.startsWith('data:image/svg+xml;base64,') &&
        <a className="secondary" download="pitchiq-visualization.svg" href={item.svg}><Download size={15}/> SVG</a>}
      {actions && <ResultActions title={item.title} result={result} dataset={dataset}/>}
    </div>
    {item.kind === 'chart' && item.chart ? <ResultChart spec={item.chart} rows={item.rows}/>
      : item.kind === 'table' ? <Table columns={columns} rows={item.rows} caption={item.title}/>
      : !item.rows.length ? <p role="status">No recorded events match this map.</p>
      : item.pitch_height_fraction && item.png ? <RenderedPitch item={item}/>
      : item.kind === 'density' ? <DensityMap item={item}/>
      : <PitchMap item={item}/>}
    <p className="muted">{item.source_url ? <a href={item.source_url} target="_blank" rel="noreferrer">{item.source}</a> : item.source}</p>
    {item.method && <details><summary>Visualization methodology</summary><p>{item.method}</p></details>}
    {answer && <details><summary>AI interpretation</summary><p>{answer}</p></details>}
    {actions && <div className="options">
      <Link className="secondary" to="/" state={{ dataset, analysisContext: item.context,
        question: `Explain the observations and limitations in this ${item.title} visualization.` }}>Ask AI about this visualization</Link>
      {item.context?.name === 'generate_scouting_report' && item.rows[0]?.player_id && item.scope?.match_id &&
        <Link className="secondary" to="/reports" state={{ analysis: { kind: 'event_scout', dataset_id: dataset,
          match_id: String(item.scope.match_id), player_id: String(item.rows[0].player_id) } }}>Create scouting PDF</Link>}
    </div>}
  </article>
}

export default function VisualizationGallery({ result, actions = true }) {
  if (!result.visualizations?.length) return null
  return <section className="visualization-gallery" aria-label="Visualization gallery">
    <h2>Visualizations</h2>
    <div className={result.visualizations.some(item => item.context?.name === 'compare_heatmaps') ? "visualization-layout visualization-comparison" : "visualization-layout"}>{result.visualizations.map((item, index) =>
      <VisualizationCard key={item.title + index} item={item} dataset={result.data_source?.id} actions={actions} answer={result.answer}/>)}</div>
  </section>
}
