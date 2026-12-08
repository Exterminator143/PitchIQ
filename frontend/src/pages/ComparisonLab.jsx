import { useEffect, useState } from 'react'
import { ArrowLeftRight, ArrowUpRight, Sparkles } from 'lucide-react'
import { Link } from 'react-router-dom'
import ResultChart from '../components/charts/ResultChart'
import { Loading, Notice, format, metricNames } from '../components/common/UI'
import { useResource } from '../hooks/useResource'
import { api, scoped } from '../services/api'

const radarLabels = {
  'Goals scored': 'Goals for',
  'Goals conceded': 'Goals against',
  'Win percentage': 'Win %',
  'Points per match': 'Points / match',
  'Shots per match': 'Shots / match',
  'Clean sheet percentage': 'Clean sheet %',
}

function TeamSearch({ name, teams, value, choose }) {
  return <label>{name}<input aria-label={name} list={name.replace(' ', '-')} value={value} placeholder="Search for a team" onChange={event => choose(event.target.value)}/>
    <datalist id={name.replace(' ', '-')}>{teams.map(team => <option value={team} key={team}/>)}</datalist>
  </label>
}

function TeamInitials({ name }) {
  const initials = name.split(/\s+/).slice(0, 3).map(part => part[0]).join('')
  return <span className="club-mark" aria-hidden="true">{initials}</span>
}

export default function ComparisonLab({ dataset, overview }) {
  const [chosenSeason, setSeason] = useState('')
  const [choiceA, setA] = useState(null)
  const [choiceB, setB] = useState(null)
  const [comparison, setComparison] = useState({})
  const [chosenCompetition, setCompetition] = useState('')
  const competitions = overview.data?.competitions || []
  const competition = competitions.length > 1 ? chosenCompetition || competitions[0] : undefined
  const seasons = competition ? (overview.data?.competition_seasons || [])
    .filter(pair => pair.competition === competition).map(pair => pair.season) : overview.data?.seasons || []
  const season = chosenSeason || seasons[0]
  const list = useResource(dataset?.football ? scoped('/analytics/teams', dataset.id, season, competition) : null)
  const teams = list.data?.teams ?? []
  const a = choiceA ?? teams[0] ?? ''
  const b = choiceB ?? teams[1] ?? ''
  const ready = teams.includes(a) && teams.includes(b) && a !== b
  const id = dataset?.id
  const requestKey = JSON.stringify([id, season, competition, a, b])
  useEffect(() => {
    if (!ready || !id) return
    const controller = new AbortController()
    api('/analytics/compare', { body: { dataset_id: id, season, competition, team_a: a, team_b: b }, signal: controller.signal })
      .then(data => setComparison({ requestKey, data }))
      .catch(error => { if (!controller.signal.aborted) setComparison({ requestKey, error: error.message }) })
    return () => controller.abort()
  }, [a, b, competition, id, ready, requestKey, season])
  const result = comparison.requestKey === requestKey ? comparison.data : null
  return <>
    <header className="page-heading"><h1>Compare Teams<span>.</span></h1><p>Compare two clubs against the same league and season.</p></header>
    {!dataset?.football ? <Notice>Choose a football dataset in the <Link to="/data">Data Hub</Link> to compare teams.</Notice> : <>
      <div className="panel filters comparison-filters">
        {competitions.length > 1 && <label>Competition<select value={competition} onChange={event => {
          setCompetition(event.target.value); setSeason(''); setA(null); setB(null)
        }}>{competitions.map(item => <option key={item}>{item}</option>)}</select></label>}
        <label>Season<select aria-label="Season" value={season || ''} onChange={event => { setSeason(event.target.value); setA(null); setB(null) }}>
          {seasons.map(item => <option key={item}>{item}</option>)}
        </select></label>
        <TeamSearch name="Team A" teams={teams} value={a} choose={setA}/>
        <TeamSearch name="Team B" teams={teams} value={b} choose={setB}/>
        <button className="secondary swap" type="button" disabled={!ready} onClick={() => { setA(b); setB(a) }}><ArrowLeftRight size={16}/> Swap teams</button>
      </div>
      {(list.loading || (ready && comparison.requestKey !== requestKey)) && <Loading>Preparing comparison…</Loading>}
      {(list.error || (comparison.requestKey === requestKey && comparison.error)) && <Notice error>{list.error || comparison.error}</Notice>}
      {teams.length > 0 && !ready && <Notice>{teams.length < 2 ? 'This season needs at least two teams for a comparison.' : a === b ? 'Choose two distinct teams.' : 'Select two teams from the search suggestions.'}</Notice>}
      {result && <>
        <div className="versus panel"><div className="club club-a"><TeamInitials name={a}/>{a}</div><span>vs</span><div className="club club-b"><TeamInitials name={b}/>{b}</div></div>
        <div className="grid-two">
          <section className="panel section-panel"><h2>League-relative profile</h2>
            {result.radar.length ? <>
              <ResultChart spec={{ type: 'radar', title: 'Normalized percentile scores', x_key: 'metric', y_keys: ['a', 'b'] }}
                rows={result.radar.map(item => ({ ...item, metric: metricNames[item.key] }))} names={{ a, b }} axisLabels={radarLabels} domain={[0, 100]}/>
              <p className="muted">Scores run from 0 to 100 within the selected season. Ties share a rank. Goals use per-match rates and fewer goals conceded ranks higher.</p>
            </> : <Notice>At least three comparable axes and three recorded teams per axis are needed for this chart.</Notice>}
          </section>
          <section className="panel section-panel"><h2>Head-to-head metrics</h2>
            <div className="table-scroll"><table><thead><tr><th>Metric</th><th>{a}</th><th>{b}</th></tr></thead>
              <tbody>{result.metrics.map(item => {
                const display = value => value == null ? '—' : format(value) + (['win_pct', 'shot_accuracy', 'clean_sheet_pct'].includes(item.key) ? '%' : '')
                return <tr key={item.key}><th scope="row">{metricNames[item.key]}</th>
                  {[['a', a], ['b', b]].map(([key, team]) => <td className={item.advantage === team ? 'advantage' : ''} key={key}>
                    {display(item[key])}{item.advantage === team && <ArrowUpRight size={14} aria-label="Metric advantage"/>}</td>)}
                </tr>
              })}</tbody>
            </table></div>
          </section>
        </div>
        <Link className="primary deeper" to="/" state={{ dataset: id, question: `Compare ${a} and ${b} in ${season} by points per match, goals conceded and shot accuracy. Explain the largest recorded differences.` }}><Sparkles size={17}/> Explore with AI Analyst <ArrowUpRight size={16}/></Link>
      </>}
    </>}
  </>
}
