import { useState } from 'react'
import FootballPitch from './FootballPitch'
import ResultChart from './ResultChart'
import { format, label } from '../common/UI'

function selectionDetail(player) {
  return player.selection_basis === 'Recorded minutes'
    ? format(player.minutes) + ' recorded minutes'
    : 'Performance score ' + format(player.performance_score)
}

export default function LineupResult({ result }) {
  const [selected, select] = useState('')
  const artifact = result.visualizations?.[0]
  if (!artifact) return null
  const row = artifact.rows.find(player => player.player_id === selected)
  const radar = result.radars?.[selected]
  const metrics = result.metrics
  return <>
    <FootballPitch title="Optimized lineup on the pitch">
      {artifact.rows.map(player => <g key={player.slot} role="button" tabIndex={0}
        aria-label={player.player_name + ' · ' + player.team + ' · ' + player.slot}
        onClick={() => select(player.player_id)} onFocus={() => select(player.player_id)}
        onKeyDown={event => { if (['Enter', ' '].includes(event.key)) { event.preventDefault(); select(player.player_id) } }}>
        <title>{player.player_name} · {player.team} · {player.position} · {selectionDetail(player)}</title>
        <circle cx={player.x} cy={player.y} r="2.8" fill="#0868cc"/>
        <text x={player.x} y={player.y} textAnchor="middle" dominantBaseline="central"
          fill="white" fontSize="2.65" fontWeight="700" pointerEvents="none" aria-hidden="true">{player.position_number}</text>
        <text x={player.x} y={player.y + 5} textAnchor="middle" fill="white" fontSize="2.6">
          {player.player_name.split(' ').at(-1).slice(0, 17)}
        </text>
      </g>)}
    </FootballPitch>
    {row && <p className="shot-detail">{row.player_name} · {row.team} · {row.position} · {row.slot} · {selectionDetail(row)}</p>}
    {radar?.length >= 3 && <ResultChart spec={{ type: 'radar', title: row.player_name + ' positional percentiles',
      x_key: 'metric', y_keys: ['percentile'] }} rows={radar.map(item => ({ ...item, metric: label(item.metric) }))} domain={[0, 100]}/>}
    {metrics.total_market_value != null &&
      <p>Total market value {format(metrics.total_market_value)} {metrics.currency} · {metrics.valuation_date}</p>}
    <a className="secondary" href={artifact.png} download="pitchiq-lineup.png">Download pitch PNG</a>
  </>
}
