import { useState } from 'react'
import { Link } from 'react-router-dom'
import VisualizationGallery from '../components/charts/VisualizationGallery'
import { Evidence } from '../components/analyst/Evidence'
import { Notice } from '../components/common/UI'
import { api } from '../services/api'
import { canReplay, readAnalyses } from '../services/analyses'

const KEY = 'pitchiq.dashboard.v2'
function layout() {
  try {
    return JSON.parse(localStorage.getItem(KEY)) || { name: 'My Dashboard', widgets: [] }
  } catch {
    return { name: 'My Dashboard', widgets: [] }
  }
}
export default function Dashboard({ datasets }) {
  const [state, setState] = useState(layout)
  const [source, setSource] = useState('')
  const [filter, setFilter] = useState('')
  const [busy, setBusy] = useState('')
  const [notice, setNotice] = useState('')
  const saved = readAnalyses()
  function persist(next) {
    try {
      localStorage.setItem(KEY, JSON.stringify(next))
      setState(next)
      setNotice('')
    } catch {
      setNotice('Browser storage is full. Remove an older widget and try again.')
    }
  }
  function widgets(items) {
    persist({ ...state, widgets: items })
  }
  function move(index, delta) {
    const items = [...state.widgets]
    ;[items[index], items[index + delta]] = [items[index + delta], items[index]]
    widgets(items)
  }
  async function refresh(item) {
    if (!canReplay(item.replay)) return
    setBusy(item.id)
    try {
      const result = await api(item.replay.path, { body: item.replay.body })
      widgets(state.widgets.map(widget => widget.id === item.id ? { ...widget, result, refreshed: new Date().toISOString() } : widget))
    } catch (error) {
      setNotice(error.message)
    } finally {
      setBusy('')
    }
  }
  return <>
    <header className="page-heading"><h1>{state.name}<span>.</span></h1><p>Arrange saved analytical evidence from your workspace.</p></header>
    <form className="panel filters" onSubmit={event => {
      event.preventDefault()
      const name = new FormData(event.currentTarget).get('name').trim()
      if (name) persist({ ...state, name })
    }}>
      <label>Dashboard name<input name="name" required maxLength={80} defaultValue={state.name}/></label>
      <button className="secondary swap" disabled={Boolean(busy)}>Rename dashboard</button>
    </form>
    <div className="panel filters">
      <label>Saved analysis<select aria-label="Saved analysis" value={source} onChange={event => setSource(event.target.value)}>
        <option value="">Select an analysis</option>{saved.filter(item => !state.widgets.some(widget => widget.id === item.id))
          .map(item => <option value={item.id} key={item.id}>{item.title}</option>)}</select></label>
      <button className="primary swap" disabled={!source || state.widgets.length >= 12 || Boolean(busy)} onClick={() => {
        const item = saved.find(entry => entry.id === source)
        if (item) { widgets([...state.widgets, item]); setSource('') }
      }}>Add widget</button>
      <label>Filter dashboard by dataset<select value={filter} onChange={event => setFilter(event.target.value)}>
        <option value="">All datasets</option>{datasets.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
    </div>
    {notice && <Notice error>{notice}</Notice>}
    {!state.widgets.length && <Notice>Add a snapshot from <Link to="/saved">Saved Analyses</Link> to start.</Notice>}
    <div className="grid-two dashboard-grid">
      {state.widgets.map((item, index) => (!filter || item.dataset === filter) && <article className={'panel section-panel ' + (item.wide ? 'widget-wide' : '')} key={item.id}>
        <h2>{item.title}</h2><p>{item.result.summary || item.result.answer}</p>
        <div className="options">
          <button className="secondary" disabled={!index || Boolean(busy)} onClick={() => move(index, -1)}>Move up</button>
          <button className="secondary" disabled={index === state.widgets.length - 1 || Boolean(busy)} onClick={() => move(index, 1)}>Move down</button>
          <button className="secondary" disabled={Boolean(busy)} onClick={() => widgets(state.widgets.map(widget => widget.id === item.id ? { ...widget, wide: !widget.wide } : widget))}>{item.wide ? 'Half width' : 'Full width'}</button>
          {canReplay(item.replay) && <button className="secondary" disabled={Boolean(busy) || !datasets.some(dataset => dataset.id === item.dataset)} onClick={() => refresh(item)}>{busy === item.id ? 'Refreshing…' : 'Refresh'}</button>}
          <button className="secondary" disabled={Boolean(busy)} onClick={() => widgets(state.widgets.filter(widget => widget.id !== item.id))}>Remove</button>
        </div>
        <VisualizationGallery result={item.result} actions={false}/>
        <Evidence result={item.result} showRows={!item.result.visualizations?.length}/>
      </article>)}
    </div>
  </>
}

