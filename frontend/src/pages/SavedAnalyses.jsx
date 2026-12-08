import { useState } from 'react'
import { Link } from 'react-router-dom'
import VisualizationGallery from '../components/charts/VisualizationGallery'
import { Evidence, ResultActions } from '../components/analyst/Evidence'
import { Notice } from '../components/common/UI'
import { canReplay, readAnalyses, storeAnalyses } from '../services/analyses'
import { api } from '../services/api'
import { proposeDeletion, resolveDeletion, revision } from '../services/approval'

export default function SavedAnalyses({ datasets, selected, choose }) {
  const [items, setItems] = useState(readAnalyses)
  const [search, setSearch] = useState('')
  const [datasetFilter, setDatasetFilter] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState('')
  const [pending, setPending] = useState(null)
  const [deciding, setDeciding] = useState(false)
  const [receipt, setReceipt] = useState('')
  async function requestDeletion(item) {
    setNotice('')
    setReceipt('')
    setDeciding(true)
    try { setPending(await proposeDeletion(item)) }
    catch (error) { setNotice(error.message) }
    finally { setDeciding(false) }
  }
  async function decide(choice) {
    setNotice('')
    setDeciding(true)
    try {
      const result = await resolveDeletion(pending, choice)
      if (!result.authorized) {
        setReceipt('Rejected. The snapshot is still saved.')
      } else {
        const latest = readAnalyses()
        const item = latest.find(entry => entry.id === result.analysis_id)
        if (!item || await revision(item) !== result.revision) {
          setNotice('The snapshot changed or is unavailable. Review it before requesting another approval.')
          setItems(latest)
        } else {
          const current = readAnalyses()
          if (JSON.stringify(current.find(entry => entry.id === item.id)) !== JSON.stringify(item)) {
            setNotice('The saved snapshot changed. Request a new approval.')
            setItems(current)
          } else {
            const next = current.filter(entry => entry.id !== result.analysis_id)
            storeAnalyses(next)
            setItems(next)
            setReceipt('Approved and deleted from Saved Analyses.')
          }
        }
      }
    } catch (error) { setNotice(error.message) }
    finally { setPending(null); setDeciding(false) }
  }
  const [refreshed, setRefreshed] = useState({})
  const filtered = items.filter(item => (!datasetFilter || item.dataset === datasetFilter)
    && item.title.toLowerCase().includes(search.toLowerCase()))

  function update(next) {
    try {
      storeAnalyses(next)
      setItems(next)
      setNotice('')
    } catch {
      setNotice('Could not save the change in this browser.')
    }
  }
  async function rerun(item) {
    if (!canReplay(item.replay)) return
    setBusy(item.id)
    setNotice('')
    try {
      const result = await api(item.replay.path, { body: item.replay.body })
      setRefreshed(current => ({ ...current, [item.id]: result }))
    } catch (error) {
      setNotice(error.message)
    } finally {
      setBusy('')
    }
  }
  return <>
    <header className="page-heading"><h1>Saved Analyses<span>.</span></h1><p>Review evidence saved in this browser.</p></header>
    <div className="panel filters"><label>Search<input value={search} onChange={event => setSearch(event.target.value)}/></label>
      <label>Dataset<select value={datasetFilter} onChange={event => setDatasetFilter(event.target.value)}>
        <option value="">All datasets</option>{[...new Set(items.map(item => item.dataset))].map(id =>
          <option value={id} key={id}>{datasets.find(item => item.id === id)?.name || id}</option>)}
      </select></label></div>
    {notice && <Notice error>{notice}</Notice>}
    {receipt && <p role="status" className="muted">{receipt}</p>}
    {pending && <section className="panel section-panel approval-panel" role="dialog" aria-labelledby="approval-heading">
      <h2 id="approval-heading">Awaiting approval</h2>
      <p>Delete “{pending.title}”</p><p className="muted">{pending.consequence}</p>
      <div className="options"><button type="button" className="secondary" disabled={deciding} onClick={() => decide('reject')}>Reject</button>
        <button type="button" className="primary" disabled={deciding} onClick={() => decide('approve')}>Approve deletion</button></div>
    </section>}
    {!filtered.length && <Notice>{items.length ? 'No saved analyses match these filters.' : 'Save a result from the Analyst or a team intelligence page to see it here.'}</Notice>}
    {filtered.map(item => {
      const result = refreshed[item.id] || item.result
      const available = datasets.some(dataset => dataset.id === item.dataset)
      return <article className="panel section-panel" key={item.id}>
        <form className="options" onSubmit={event => {
          event.preventDefault()
          const title = new FormData(event.currentTarget).get('title').trim()
          if (title) update(items.map(entry => entry.id === item.id ? { ...entry, title } : entry))
        }}><input name="title" className="snapshot-name" aria-label="Analysis title" required maxLength={120} defaultValue={item.title}/>
          <button className="secondary">Rename</button></form>
        <p className="muted">{refreshed[item.id] ? 'Refreshed result' : 'Saved snapshot'} · {new Date(item.created).toLocaleString()}</p>
        <p>{result.summary || result.answer}</p>
        <div className="options">
          {item.replay && <button className="secondary" disabled={!available || Boolean(busy)} onClick={() => rerun(item)}>{busy === item.id ? 'Refreshing…' : 'Refresh analysis'}</button>}
          {item.question && available && <Link className="secondary" to="/" onClick={() => { if (item.dataset !== selected) choose(item.dataset) }}
            state={{ dataset: item.dataset, question: item.question }}>Rerun in Analyst</Link>}
          <button className="secondary" disabled={Boolean(pending) || deciding} onClick={() => requestDeletion(item)}>Delete snapshot</button>
        </div>
        <ResultActions title={item.title} result={result} dataset={item.dataset} allowSave={false}/>
        <VisualizationGallery result={result} actions={false}/>
        <Evidence result={result} showRows={!result.visualizations?.length}/>
      </article>
    })}
  </>
}

