import { useState } from 'react'
import FootballPitch from './FootballPitch'
import { useResource } from '../../hooks/useResource'
import { Evidence } from '../analyst/Evidence'
import { Loading, Notice } from '../common/UI'

export function SpatialEvidence({ result }) {
  const { match_id, team, player_id } = result.filters
  const params = new URLSearchParams({ dataset_id: result.dataset_id, match_id, team })
  if (player_id) params.set('player_id', player_id)
  const data = useResource('/tactics/spatial?' + params)
  if (data.loading) return <Loading>Loading event positions…</Loading>
  if (data.error) return <Notice error>{data.error}</Notice>
  if (!data.data) return null
  const { heatmap, network, method, sql_queries } = data.data
  const max = Math.max(1, ...heatmap.map(cell => cell.actions))
  return <section>
    <h3>Event heatmap</h3>
    <FootballPitch title="Observed event starts by zone">
      {heatmap.map(cell => <rect key={cell.pitch_x + ':' + cell.pitch_y} x={10 * cell.pitch_x} y={10 * cell.pitch_y}
        width="10" height="10" fill="#ffd26b" opacity={0.15 + 0.65 * cell.actions / max}><title>{cell.actions} recorded events</title></rect>)}
    </FootballPitch>
    <h3>Completed pass links</h3>
    <FootballPitch title="Completed passes at mean origin and destination">
      {network.map(edge => <g key={edge.player_id + ':' + edge.recipient_id}>
        <title>{edge.passer} to {edge.recipient} · {edge.passes} completed passes</title>
        <line x1={edge.x} y1={edge.y} x2={edge.end_x} y2={edge.end_y} stroke="#84c7ff" strokeOpacity=".65" strokeWidth={Math.min(2, .3 + edge.passes / 8)}/>
        <circle cx={edge.end_x} cy={edge.end_y} r=".75" fill="#f5da7a"/>
      </g>)}
    </FootballPitch>
    <Evidence result={{ calculation_method: method, sql_queries, tables: { 'Passing pairs': network } }}/>
  </section>
}

export function TrackingEvidence({ dataset }) {
  const resource = useResource('/tactics/tracking?' + new URLSearchParams({ dataset_id: dataset.id }))
  const [selection, setSelection] = useState('')
  const frames = resource.data?.frames ?? []
  const frame = selection || frames[0]
  const sample = useResource(frame ? '/tactics/tracking?' + new URLSearchParams({ dataset_id: dataset.id, frame_id: frame }) : null)
  return <section className="panel section-panel">
    <h2>Tracking frames</h2>
    <p className="muted">Recorded sample · {dataset.sampling_hz} Hz · {dataset.pitch_length} × {dataset.pitch_width} m</p>
    <label className="inline-select">Frame<select value={frame || ''} onChange={event => setSelection(event.target.value)}>
      {frames.map(id => <option key={id}>{id}</option>)}</select></label>
    {(sample.loading || resource.loading) && <Loading>Loading tracking coordinates…</Loading>}
    {(sample.error || resource.error) && <Notice error>{sample.error || resource.error}</Notice>}
    {sample.data && <>
      <p>Period {sample.data.points[0].period} · {sample.data.points[0].timestamp_seconds} seconds · Blue home, amber away, white ball</p>
      <FootballPitch title="Observed tracking positions">
        {sample.data.points.filter(point => point.x_source >= 0 && point.x_source <= 1 && point.y_source >= 0 && point.y_source <= 1
          && point.x_source != null && point.y_source != null).map(point =>
          <circle key={point.entity_id} cx={point.x_source * 120} cy={point.y_source * 80} r={point.side === 'Ball' ? 1 : 1.8}
            fill={point.side === 'Home' ? '#1589FF' : point.side === 'Away' ? '#ffca65' : '#fff'}><title>{point.entity_id}</title></circle>)}
      </FootballPitch>
      <Evidence result={{ data_source: dataset, sql_queries: [{ sql: sample.data.sql, parameters: sample.data.parameters }] }}/>
    </>}
  </section>
}
