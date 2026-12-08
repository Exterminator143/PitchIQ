import { useEffect, useState } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import Shell from './components/layout/Shell'
import { Loading, Notice } from './components/common/UI'
import { api, scoped } from './services/api'
import { useResource } from './hooks/useResource'
import Analyst from './pages/Analyst'
import TeamAnalytics from './pages/TeamAnalytics'
import ComparisonLab from './pages/ComparisonLab'
import DataHub from './pages/DataHub'
import Intelligence from './pages/Intelligence'
import SavedAnalyses from './pages/SavedAnalyses'
import MatchTools from './pages/MatchTools'
import Dashboard from './pages/Dashboard'
import Reports from './pages/Reports'
import Scouting from './pages/Scouting'
import Tactics from './pages/Tactics'
import Heatmaps from './pages/Heatmaps'

export default function App() {
  const [datasets, setDatasets] = useState([])
  const [selected, setSelected] = useState('')
  const [history, setHistory] = useState([])
  const [loadState, setLoadState] = useState({ pending: true })
  const [initialization, setInitialization] = useState(null)
  const health = useResource('/health')
  const dataset = datasets.find(item => item.id === selected)
  const overview = useResource(selected ? scoped('/analytics/overview', selected) : null)

  useEffect(() => {
    const controller = new AbortController()
    const options = { signal: controller.signal }
    let timer
    let previousReady
    async function refresh() {
      try {
        const state = await api('/datasets/initialization', options)
        if (controller.signal.aborted) return
        setInitialization(state)
        const ready = state.datasets.filter(job => job.status === 'ready').map(job => job.id).join(',')
        if (ready !== previousReady) {
          const items = await api('/datasets', options)
          if (controller.signal.aborted) return
          setDatasets(items)
          setSelected(id => id || items[0]?.id || '')
          setLoadState({ pending: false })
          previousReady = ready
        }
        if (state.active) timer = window.setTimeout(refresh, 2000)
      } catch (error) {
        if (!controller.signal.aborted) {
          setLoadState({ pending: false, error: error.message })
          timer = window.setTimeout(refresh, 4000)
        }
      }
    }
    refresh()
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [])

  function choose(id) {
    if (id !== selected) {
      setHistory([])
      setSelected(id)
    }
  }
  function uploaded(item) {
    setDatasets(items => [...items, item])
    setLoadState({ pending: false })
    choose(item.id)
  }

  return <Shell datasets={datasets} selected={selected} choose={choose} health={health} loadingDatasets={loadState.pending}>
    {loadState.error && <Notice error>Could not load datasets. {loadState.error}</Notice>}
    {loadState.pending ? <Loading>Loading datasets…</Loading> : <Routes>
      <Route path="/" element={<Analyst key={selected} dataset={dataset} health={health.data} overview={overview} history={history} setHistory={setHistory}/>}/>
      <Route path="/teams" element={<TeamAnalytics key={selected} dataset={dataset} overview={overview}/>}/>
      <Route path="/compare" element={<ComparisonLab key={selected} dataset={dataset} overview={overview}/>}/>
      <Route path="/data" element={<DataHub initialization={initialization} dataset={dataset} datasets={datasets} choose={choose} overview={overview} uploaded={uploaded}/>}/>
      <Route path="/discover" element={<Intelligence key={selected + ':discover'} mode="discover" dataset={dataset} overview={overview}/>}/>
      <Route path="/opposition" element={<Intelligence key={selected + ':opposition'} mode="opposition" dataset={dataset} overview={overview}/>}/>
      <Route path="/trends" element={<Intelligence key={selected + ':trend'} mode="trend" dataset={dataset} overview={overview}/>}/>
      <Route path="/saved" element={<SavedAnalyses datasets={datasets} selected={selected} choose={choose}/>}/>
      <Route path="/what-if" element={<MatchTools key={selected + ':scenario'} mode="scenario" dataset={dataset} overview={overview}/>}/>
      <Route path="/match-centre" element={<MatchTools key={selected + ':prediction'} mode="prediction" dataset={dataset} overview={overview}/>}/>
      <Route path="/dashboard" element={<Dashboard datasets={datasets}/>}/>
      <Route path="/reports" element={<Reports key={selected} dataset={dataset} overview={overview}/>}/>
      <Route path="/player-scout" element={<Scouting key={selected + ':similar'} mode="similar" dataset={dataset} datasets={datasets} choose={choose}/>}/>
      <Route path="/hidden-gems" element={<Scouting key={selected + ':gems'} mode="gems" dataset={dataset} datasets={datasets} choose={choose}/>}/>
      <Route path="/starting-xi" element={<Scouting key={selected + ':lineup'} mode="lineup" dataset={dataset} datasets={datasets} choose={choose}/>}/>
      <Route path="/heatmaps" element={<Heatmaps key={selected} dataset={dataset} datasets={datasets} choose={choose}/>}/>
      <Route path="/tactical" element={<Tactics key={selected} dataset={dataset} datasets={datasets} choose={choose}/>}/>
      <Route path="*" element={<Navigate to="/" replace/>}/>
    </Routes>}
  </Shell>
}
