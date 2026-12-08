import { useState } from 'react'
import { CalendarDays, Goal, Shield, Trophy } from 'lucide-react'
import { Link } from 'react-router-dom'
import ResultChart from '../components/charts/ResultChart'
import { Loading, Notice, Stat, Table } from '../components/common/UI'
import { useResource } from '../hooks/useResource'
import { scoped } from '../services/api'

export default function TeamAnalytics({ dataset, overview }) {
  const [selectedSeason, setSeason] = useState('')
  const [selectedTeam, setTeam] = useState('')
  const [trend, setTrend] = useState('cumulative_points')
  const [chosenCompetition, setCompetition] = useState('')
  const competitions = overview.data?.competitions || []
  const competition = competitions.length > 1 ? chosenCompetition || competitions[0] : undefined
  const seasons = competition ? (overview.data?.competition_seasons || [])
    .filter(pair => pair.competition === competition).map(pair => pair.season) : overview.data?.seasons || []
  const season = selectedSeason || seasons[0]
  const standings = useResource(dataset?.football ? scoped('/analytics/standings', dataset.id, season, competition) : null)
  const rows = standings.data?.rows ?? []
  const team = selectedTeam || rows[0]?.team
  const summary = useResource(team ? scoped('/analytics/team/' + encodeURIComponent(team), dataset.id, season, competition) : null)
  const stats = summary.data?.stats
  return <>
    <header className="page-heading"><h1>Team Stats<span>.</span></h1><p>League standings, team form and season performance.</p></header>
    {!dataset?.football ? <Notice>Choose a football dataset in the <Link to="/data">Data Hub</Link> to view standings and team form.</Notice> :
      <>
        <div className="panel filters">{competitions.length > 1 && <label>Competition<select value={competition} onChange={event => {
          setCompetition(event.target.value); setSeason(''); setTeam('')
        }}>{competitions.map(item => <option key={item}>{item}</option>)}</select></label>}
        <label>Season<select aria-label="Season" value={season || ''} onChange={event => { setSeason(event.target.value); setTeam('') }}>
          {seasons.map(item => <option key={item}>{item}</option>)}
        </select></label>
        <label>Team<select aria-label="Team" value={team || ''} onChange={event => setTeam(event.target.value)} disabled={!rows.length}>
          {[...rows].sort((a, b) => a.team.localeCompare(b.team)).map(row => <option key={row.team}>{row.team}</option>)}
        </select></label></div>
        {(standings.loading || summary.loading) && <Loading/>}
        {(standings.error || summary.error) && <Notice error>{standings.error || summary.error}</Notice>}
        {stats && <>
          <div className="stat-grid four"><Stat title="Matches played" value={stats.played} icon={CalendarDays}/><Stat title="Points" value={stats.points} icon={Trophy}/>
            <Stat title="Goals scored" value={stats.goals_scored} icon={Goal}/><Stat title="Goals conceded" value={stats.goals_conceded} icon={Shield}/></div>
          <div className="grid-two">
            <section className="panel section-panel"><h2>{team} performance</h2>
              <Table columns={['wins', 'draws', 'losses', 'goal_difference', 'win_pct']} labels={{ win_pct: 'Win %' }} rows={[stats]}/>
              <h3>Last five <small>Most recent first</small></h3>
              <div className="form-strip">{summary.data.form.map((fixture, i) => <span key={i} className={'form-badge ' + fixture.result} title={fixture.match_date + ' · ' + fixture.opponent}>{fixture.result}</span>)}</div>
            </section>
            <section className="panel section-panel"><h2>Home and away</h2>
              <Table columns={['venue', 'played', 'points', 'points_per_match']} rows={summary.data.venues}/>
            </section>
          </div>
          <section className="panel section-panel"><div className="section-top"><h2>Season trend</h2>
            <label className="inline-select">Metric<select aria-label="Trend metric" value={trend} onChange={event => setTrend(event.target.value)}><option value="cumulative_points">Points</option><option value="cumulative_goals">Goals</option></select></label></div>
            <ResultChart rows={summary.data.trend} spec={{ type: 'line', title: trend === 'cumulative_points' ? 'Cumulative points' : 'Cumulative goals', x_key: 'match_date', y_keys: [trend] }} names={{ cumulative_points: 'Points', cumulative_goals: 'Goals' }}/>
          </section>
        </>}
        {rows.length > 0 && <section className="panel section-panel"><h2>League standings</h2><Table
          columns={['position', 'team', 'played', 'wins', 'draws', 'losses', 'goals_scored', 'goals_conceded', 'goal_difference', 'points']}
          labels={{ position: '#', played: 'P', wins: 'W', draws: 'D', losses: 'L', goals_scored: 'GF', goals_conceded: 'GA', goal_difference: 'GD', points: 'Pts' }}
          rows={rows.map((row, i) => ({ ...row, position: i + 1 }))} rowMark={row => row.team === team} caption="League standings"/></section>}
      </>}
  </>
}
