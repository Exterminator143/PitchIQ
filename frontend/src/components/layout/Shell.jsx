import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Activity, Bookmark, Lock,  BrainCircuit, ChartNoAxesCombined, CircleDot, Compass, Database, FileText, Gem, GitCompareArrows, Menu, ScanSearch, ShieldCheck, SlidersHorizontal, Target, TrendingUp, Users, X } from 'lucide-react'
import { NavLink, useLocation } from 'react-router-dom'

const groups = [
  ['Ask & Explore', [['/', 'Ask AI', BrainCircuit], ['/discover', 'Explore Stats', Compass, 'football']]],
  ['Teams & Matches', [['/teams', 'Team Stats', ChartNoAxesCombined, 'football'], ['/compare', 'Compare Teams', GitCompareArrows, 'football'],
    ['/match-centre', 'Match Hub', Target, 'football'], ['/opposition', 'Next Opponent', ScanSearch, 'football'],
    ['/trends', 'Form & Trends', TrendingUp, 'football'], ['/what-if', 'What-If Tool', SlidersHorizontal, 'football']]],
  ['Players & Tactics', [['/player-scout', 'Find Players', ScanSearch, 'player_stats'], ['/hidden-gems', 'Hidden Gems', Gem, 'player_stats'],
    ['/starting-xi', 'Best Lineup', Users, 'player_stats'], ['/tactical', 'Shot Map', CircleDot, 'events'], ['/heatmaps', 'Heatmaps', CircleDot, 'events']]],
  ['Saved & Data', [['/reports', 'My Reports', FileText], ['/saved', 'Saved Answers', Bookmark], ['/data', 'Data Hub', Database]]],
]
const pages = groups.flatMap(([, items]) => items)

export default function Shell({ children, datasets, selected, choose, health, loadingDatasets }) {
  const [menu, setMenu] = useState(false)
  const [collapsed, setCollapsed] = useState({})
  const samples = datasets.filter(dataset => dataset.seed_schema)
  const imported = datasets.filter(dataset => !dataset.seed_schema)
  const datasetOption = data => <option value={data.id} key={data.id}>{data.name}</option>
  const activeDataset = datasets.find(dataset => dataset.id === selected)
  const supports = feature => feature === 'football' ? activeDataset?.football : activeDataset?.dataset_type === feature || (feature === 'events' && activeDataset?.dataset_type === 'tracking')
  const { pathname } = useLocation()
  useLayoutEffect(() => { window.scrollTo(0, 0) }, [pathname])
  const menuToggle = useRef(null)
  const closeToggle = useRef(null)
  useEffect(() => {
    if (!menu) return
    closeToggle.current?.focus()
    const escape = event => {
      if (event.key === 'Escape') {
        setMenu(false)
        menuToggle.current?.focus()
      }
    }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [menu])
  const connected = health.data?.status === 'ok'
  const title = pages.find(([path]) => path === pathname)?.[1] ?? 'PitchIQ'
  return <div className="shell">
    <a className="skip-link" href="#main">Skip to content</a>
    {menu && <button className="scrim" aria-label="Dismiss navigation" tabIndex={-1} onClick={() => { setMenu(false); menuToggle.current?.focus() }} />}
    <aside id="workspace-navigation" className={menu ? 'sidebar open' : 'sidebar'}>
      <NavLink to="/" className="brand" onClick={() => setMenu(false)}>
        <span className="brand-icon"><Activity size={22}/></span><span>Pitch<span>IQ</span><small>Football made simple</small></span>
      </NavLink>
      <button type="button" ref={closeToggle} className="icon-button mobile-close" aria-label="Close navigation" onClick={() => { setMenu(false); menuToggle.current?.focus() }}><X size={21}/></button>
      <nav aria-label="Workspace">{groups.map(([group, items]) => <section className="nav-group" key={group}>
        <button className="nav-caption" aria-expanded={!collapsed[group]} onClick={() => setCollapsed(current => ({ ...current, [group]: !current[group] }))}>{group}<span aria-hidden="true">{collapsed[group] ? '+' : '−'}</span></button>
        {!collapsed[group] && items.map(([to, name, Icon, feature]) =>
          <NavLink key={to} to={to} end onClick={() => setMenu(false)}
            className={({ isActive }) => [isActive ? 'active' : '', feature && !supports(feature) ? 'needs-data' : ''].filter(Boolean).join(' ') || undefined}>
            <Icon size={20}/>{name}
            {feature && !supports(feature) && <Lock size={14} className="capability-lock" title="Needs a different dataset" aria-label="Needs a different dataset"/>}
          </NavLink>)}
      </section>)}</nav>
      <div className="sidebar-footer"><span className={connected ? 'dot live' : 'dot'} />{health.loading ? 'Connecting…' : connected ? 'Connected & ready' : 'Backend unavailable'}</div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="top-title"><button ref={menuToggle} className="icon-button mobile-menu" aria-label="Open navigation" aria-expanded={menu} aria-controls="workspace-navigation" onClick={() => setMenu(true)}><Menu size={22}/></button><span className="current-page">{title}</span></div>
        <div className="top-actions">
          <label className={datasets.length ? 'dataset-select' : 'dataset-select empty'}><Database size={15}/><select aria-label="Active dataset" value={selected} onChange={event => choose(event.target.value)} disabled={!datasets.length}>
            {!datasets.length && <option value="">{loadingDatasets ? 'Loading datasets…' : 'Try sample datasets'}</option>}{samples.length > 0 && <optgroup label="Sample datasets">{samples.map(datasetOption)}</optgroup>}
            {imported.map(datasetOption)}
          </select></label>
          {health.data?.read_only && <span className="security" aria-label="Read-only analytics"><ShieldCheck size={16}/><span>Safe view-only mode</span></span>}
        </div>
      </header>
      <main id="main" tabIndex={-1}>{children}</main>
    </div>
  </div>
}
