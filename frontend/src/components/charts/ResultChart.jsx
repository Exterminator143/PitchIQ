import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart,
  PolarAngleAxis, PolarGrid, PolarRadiusAxis, Radar, RadarChart, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from 'recharts'
import { format, label } from '../common/UI'

const colors = ['#22C55E', '#111111', '#F59E0B', '#8B5CF6', '#0EA5E9', '#EF4444', '#84CC16', '#EC4899']
const muted = '#374151'
const grid = '#D1CEC4'
const tooltip = { backgroundColor: '#FFFFFF', border: '2px solid #111111', borderRadius: 10, color: '#111111' }
const legend = <Legend itemSorter={null} wrapperStyle={{ fontSize: 13 }}/>

export default function ResultChart({ spec, rows, names = {}, axisLabels = {}, domain }) {
  if (!spec || !rows.length || ['none', 'table'].includes(spec.type)) return null
  const { type, title, x_key: x, y_keys: ys } = spec
  const seriesName = key => names[key] || label(key)
  const point = <Tooltip contentStyle={tooltip} itemStyle={{ color: '#111111' }}
    formatter={(value, name) => [format(value), name]} cursor={{ stroke: '#111111', fill: '#22C55E22' }}/>
  const tickLabel = value => typeof value === 'string' && value.length > 18 ? value.slice(0, 17) + '…' : value
  let chart
  if (type === 'radar') {
    chart = <RadarChart data={rows} outerRadius="68%">
      <PolarGrid stroke={grid}/><PolarAngleAxis dataKey={x} tickFormatter={value => axisLabels[value] || tickLabel(value)} tick={{ fill: muted, fontSize: 11 }}/>
      <PolarRadiusAxis domain={domain} tickCount={5} tick={{ fill: muted, fontSize: 10 }}/>
      {ys.map((key, i) => <Radar key={key} name={seriesName(key)} dataKey={key} stroke={colors[i]} fill={colors[i]} fillOpacity={0.25} strokeWidth={2} isAnimationActive={false} dot={{ r: 3 }} activeDot={{ r: 5 }}/>)}
      {point}{legend}
    </RadarChart>
  } else if (type === 'pie') {
    chart = <PieChart><Pie data={rows} nameKey={x} dataKey={ys[0]} outerRadius="75%" innerRadius="46%" stroke="#111111" strokeWidth={2} isAnimationActive={false}>
      {rows.map((_, i) => <Cell key={i} fill={colors[i % colors.length]}/>)}
    </Pie>{point}{legend}</PieChart>
  } else {
    const Graph = type === 'line' ? LineChart : BarChart
    const Series = type === 'line' ? Line : Bar
    chart = <Graph data={rows} margin={{ top: 12, right: 12, left: 0, bottom: 8 }}>
      <CartesianGrid vertical={false} stroke={grid} strokeDasharray="4 4"/>
      <XAxis dataKey={x} tick={{ fill: muted, fontSize: 11 }} tickFormatter={tickLabel} tickMargin={10} minTickGap={18} stroke={grid}/>
      <YAxis tick={{ fill: muted, fontSize: 11 }} tickFormatter={format} stroke={grid} width={48}/>
      {point}{ys.length > 1 && legend}
      {ys.map((key, i) => <Series key={key} name={seriesName(key)} dataKey={key} stroke={colors[i]} fill={colors[i]} isAnimationActive={false}
        {...(type === 'line' ? { dot: false, activeDot: { r: 5, strokeWidth: 2 }, strokeWidth: 3 } : { maxBarSize: 48, radius: [6, 6, 0, 0], stroke: '#111111', strokeWidth: 2 })}/>)}
    </Graph>
  }
  return <figure className={'chart chart-' + type}><figcaption>{title}</figcaption><div className="chart-canvas"><ResponsiveContainer debounce={80}>{chart}</ResponsiveContainer></div></figure>
}
