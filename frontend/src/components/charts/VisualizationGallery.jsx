import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Download, Maximize2 } from 'lucide-react'
import FootballPitch from './FootballPitch'
import ResultChart from './ResultChart'
import { Table } from '../common/UI'
import { ResultActions } from '../analyst/Evidence'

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
  const element = useRef(null)
  const [expanded, setExpanded] = useState(false)
  async function fullscreen() {
    try {
      if (document.fullscreenElement) await document.exitFullscreen()
      else if (element.current?.requestFullscreen) await element.current.requestFullscreen()
      else setExpanded(value => !value)
    } catch {
      setExpanded(value => !value)
    }
  }
  const columns = [...new Set(item.rows.flatMap(row => Object.keys(row)))]
  const result = { rows: item.rows, columns, visualizations: [item], summary: item.method,
    data_source: { id: dataset, name: item.source }, analysis_type: 'visualization' }
  return <article className={'panel section-panel visualization-card' + (expanded ? ' visualization-expanded' : '')} ref={element}>
    <div className="section-top"><h3>{item.title}</h3>
      <button type="button" className="secondary" onClick={fullscreen}><Maximize2 size={15}/>{expanded ? 'Close expanded view' : 'Fullscreen'}</button></div>
    <p className="muted">{[item.scope?.competition, item.scope?.season, item.match].filter(Boolean).join(' · ')}</p>
    {item.kind === 'chart' && item.chart ? <ResultChart spec={item.chart} rows={item.rows}/>
      : item.kind === 'table' ? <Table columns={columns} rows={item.rows} caption={item.title}/>
      : <PitchMap item={item}/>}
    <p className="muted">{item.source} · {item.rows.length} returned observations</p>
    <p>{item.method}</p>
    {answer && <details><summary>AI interpretation</summary><p>{answer}</p></details>}
    {actions && <div className="options">
      {typeof item.png === 'string' && item.png.startsWith('data:image/png;base64,') &&
        <a className="secondary" download="pitchiq-visualization.png" href={item.png}><Download size={15}/> Download PNG</a>}
      <Link className="secondary" to="/" state={{ dataset, analysisContext: item.context,
        question: `Explain the observations and limitations in this ${item.title} visualization.` }}>Ask AI about this visualization</Link>
      {item.context?.name === 'generate_scouting_report' && item.rows[0]?.player_id && item.scope?.match_id &&
        <Link className="secondary" to="/reports" state={{ analysis: { kind: 'event_scout', dataset_id: dataset,
          match_id: String(item.scope.match_id), player_id: String(item.rows[0].player_id) } }}>Create scouting PDF</Link>}
      <ResultActions title={item.title} result={result} dataset={dataset}/>
    </div>}
  </article>
}

export default function VisualizationGallery({ result, actions = true }) {
  if (!result.visualizations?.length) return null
  return <section className="visualization-gallery" aria-label="Visualization gallery">
    <h2>Visualizations</h2>
    <div className="grid-two">{result.visualizations.map((item, index) =>
      <VisualizationCard key={item.title + index} item={item} dataset={result.data_source?.id} actions={actions} answer={result.answer}/>)}</div>
  </section>
}
