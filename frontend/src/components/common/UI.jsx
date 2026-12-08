import { AlertCircle, Database } from 'lucide-react'

export const number = new Intl.NumberFormat('en', { maximumFractionDigits: 2 })
export const format = value => value == null ? '—' : typeof value === 'number' ? number.format(value) : String(value)
export const label = key => key.replaceAll('_', ' ').replace(/^./, letter => letter.toUpperCase())
export const metricNames = {
  played: 'Matches played', win_pct: 'Win percentage', clean_sheet_pct: 'Clean sheet percentage',
  goals_scored: 'Goals scored', goals_conceded: 'Goals conceded', goal_difference: 'Goal difference',
  points_per_match: 'Points per match', shots_per_match: 'Shots per match', shot_accuracy: 'Shot accuracy',
}

export function Notice({ children, error = false }) {
  const Icon = error ? AlertCircle : Database
  return <div className={error ? 'notice error' : 'notice'} role={error ? 'alert' : 'status'}><Icon size={18}/><div>{children}</div></div>
}

export function Loading({ children = 'Loading dataset…' }) {
  return <div className="loading" role="status"><span className="spinner" />{children}</div>
}

export function StatLoading({ count = 3 }) {
  return <div role="status" aria-label="Loading dataset summary" className={count === 1 ? 'stat-grid' : 'stat-grid three'}>
    {Array.from({ length: count }, (_, index) => <div className="stat stat-loading" key={index} aria-hidden="true"><span/><b/><small/></div>)}
  </div>
}

export function Stat({ title, value, icon: Icon, detail }) {
  return <article className="stat"><div className="stat-top">{title}{Icon && <Icon size={18}/>}</div>
    <strong>{format(value)}</strong>{detail && <small>{detail}</small>}</article>
}

export function Table({ columns, rows, labels = {}, caption, rowMark }) {
  const visibleColumns = columns.filter(column => !['playerid', 'matchid'].includes(column.toLowerCase().replace(/[\s_-]/g, '')))
  if (!visibleColumns.length) return null
  return <div className="table-scroll"><table>
    {caption && <caption className="sr-only">{caption}</caption>}
    <thead><tr>{visibleColumns.map(column => <th key={column} scope="col">{labels[column] ?? label(column)}</th>)}</tr></thead>
    <tbody>{rows.map((row, i) => <tr key={i} className={rowMark?.(row) ? 'highlight' : ''}>{visibleColumns.map(column =>
      <td key={column}>{format(row[column])}</td>)}</tr>)}</tbody>
  </table></div>
}


export function DatasetPicker({ label, datasets, selected, choose, placeholder }) {
  const value = datasets.some(item => item.id === selected) ? selected : ''
  return <section className="panel section-panel">
    <label className="dataset-field">{label}
      <select value={value} onChange={event => choose(event.target.value)} disabled={!datasets.length}>
        <option value="" disabled>{datasets.length ? placeholder : 'No compatible datasets available'}</option>
        {datasets.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
    </label>
  </section>
}
