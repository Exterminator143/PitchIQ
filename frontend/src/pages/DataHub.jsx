import { useRef, useState } from 'react'
import { CalendarDays, Database, Goal, ShieldCheck, UploadCloud, Users } from 'lucide-react'
import { Loading, Notice, Stat, StatLoading, Table } from '../components/common/UI'
import { useResource } from '../hooks/useResource'
import { api } from '../services/api'

export default function DataHub({ initialization, dataset, datasets, choose, overview, uploaded }) {
  const [picked, setPicked] = useState({})
  const [kind, setKind] = useState('auto')
  const [mapping, setMapping] = useState('')
  const [busy, setBusy] = useState(false)
  const [drag, setDrag] = useState(false)
  const [uploadState, setUploadState] = useState({})
  const fileInput = useRef(null)
  const id = dataset?.id
  const jobs = initialization?.datasets || []
  const labels = { queued: 'Waiting', importing: 'Restoring', ready: 'Ready', unavailable: 'Unavailable', disabled: 'Download disabled' }
  const restored = jobs.some(job => job.id === id && job.status === 'ready')
  const capabilities = useResource(id ? `/datasets/${id}/capabilities` : null)
  const schema = useResource(id ? `/datasets/${id}/schema` : null)
  const tables = Object.keys(schema.data?.tables ?? {})
  const table = picked[id] || tables[0]
  const preview = useResource(id && table ? `/datasets/${id}/preview?table=${encodeURIComponent(table)}` : null)

  async function send(file) {
    if (!file || busy) return
    if (!/\.csv$/i.test(file.name) || file.size > 10 * 1024 * 1024) {
      setUploadState({ error: 'Choose a .csv file of 10 MB or less.' })
      return
    }
    setBusy(true)
    setUploadState({})
    const body = new FormData()
    body.append('file', file)
    if (kind !== 'auto') {
      body.append('kind', kind)
      body.append('mapping', mapping.trim() || '{}')
    }
    try {
      const data = await api(kind === 'auto' ? '/datasets/upload' : '/datasets/upload/football-data', { body })
      uploaded(data)
      setUploadState({ message: `Imported ${data.name} · ${data.input_rows.toLocaleString()} rows` })
    } catch (error) {
      setUploadState({ error: error.message })
    } finally {
      setBusy(false)
    }
  }

  return <>
    <header className="page-heading"><h1>Data Hub<span>.</span></h1><p>Manage datasets, inspect schemas and check what the data supports.</p></header>
    {jobs.length > 0 && <section className="panel section-panel" aria-label="Default dataset initialization">
      <h2>Default demo datasets</h2>
      <p role="status">{jobs.filter(job => job.status === 'ready').length} of {jobs.length} ready{initialization.active ? ' · Restoring datasets' : ''}</p>
      <Table columns={['dataset', 'status', 'details']} rows={jobs.map(job => ({
        dataset: job.name, status: labels[job.status], details: job.detail || '—',
      }))}/>
    </section>}
    <div className="grid-two">
      <section className="panel section-panel">
        <h2><Database size={19}/> Active dataset</h2>
        {datasets.length ? <label className="dataset-field">Dataset<select aria-label="Data Hub dataset" value={id} onChange={event => choose(event.target.value)}>
          {datasets.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}</select></label>
          : <p className="muted">{initialization?.active ? 'The first demo dataset will appear when its import completes.' : 'Upload a CSV to begin.'}</p>}
        {dataset && jobs.length > 0 && <p className="muted">{restored ? 'Automatically restored default dataset' : 'Local dataset · Temporary on Render Free'}</p>}
        {id === 'epl-2324' && <div className="source-links"><a href="https://www.football-data.co.uk/mmz4281/2324/E0.csv" target="_blank" rel="noreferrer">Football-Data.co.uk CSV</a><a href="https://www.football-data.co.uk/notes.txt" target="_blank" rel="noreferrer">Column documentation</a></div>}
        {dataset && id !== 'epl-2324' && <p className="muted">Source · {dataset.source}
          {dataset.source_url && <> · <a href={dataset.source_url} target="_blank" rel="noreferrer">Data attribution</a></>}</p>}
        {capabilities.data && <div className="capability-list"><strong>{capabilities.data.dataset_type.replaceAll('_', ' ')}</strong>
          <div className="options">{capabilities.data.supported_features.map(feature => <span key={feature} className="pill">{feature.replaceAll('_', ' ')}</span>)}</div>
          <p className="muted">{capabilities.data.competitions.join(', ')} {capabilities.data.seasons.join(', ')}</p>
          {capabilities.data.coordinates && <p className="muted">{capabilities.data.coordinates}</p>}
          <p className="muted">Imported {new Date(capabilities.data.ingestion_timestamp).toLocaleString()}</p>
          {capabilities.data.terms && <p><a href={capabilities.data.terms} target="_blank" rel="noreferrer">Source terms and attribution</a></p>}
          <details><summary>Coverage and visualizations</summary>
            <p className="muted">{(capabilities.data.visualizations || []).join(' · ') || 'Tabular analysis available.'}</p>
            <Table columns={['table', 'rows']} rows={Object.entries(capabilities.data.table_counts || {}).map(([table, rows]) => ({ table, rows }))}/>
          </details>
        </div>}
        <p className="muted read-explainer"><ShieldCheck size={16}/> Analytics use isolated read-only databases. CSV import creates a separate dataset.</p>
      </section>
      <section className="panel section-panel"><h2><UploadCloud size={19}/> Import a CSV</h2>
        {jobs.length > 0 && <p className="muted">Uploads are temporary on Render Free and are cleared when the instance restarts.</p>}
        <label className="dataset-field import-field">Data type<select aria-label="Upload data type" value={kind} disabled={busy} onChange={event => setKind(event.target.value)}>
          <option value="auto">Team matches or generic CSV</option><option value="spatial_events">Heatmap events (120 x 80)</option><option value="player_stats">Player season statistics</option>
          <option value="player_profiles">Player profiles</option><option value="market_values">Player market valuations</option>
          <option value="events">Shot events (120 × 80)</option>
        </select></label>
        {kind !== 'auto' && <details><summary>Map alternative column names</summary>
          <label className="dataset-field import-field">Column mapping (optional JSON)
            <textarea value={mapping} onChange={event => setMapping(event.target.value)} rows={2} maxLength={12000} placeholder={'{"player_id":"Player ID"}'}/></label>
        </details>}
        <input ref={fileInput} type="file" accept=".csv,text/csv" className="sr-only" tabIndex={-1} aria-label="CSV file" onChange={event => { send(event.target.files[0]); event.target.value = '' }}/>
        <button className={'dropzone ' + (drag ? 'drag' : '')} disabled={busy} onClick={() => fileInput.current?.click()}
          onDragOver={event => { event.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
          onDrop={event => { event.preventDefault(); setDrag(false); send(event.dataTransfer.files[0]) }}>
          <UploadCloud size={24}/><strong>{busy ? 'Validating and importing…' : 'Drop a CSV or browse files'}</strong><small>UTF-8 CSV · up to 10 MB</small>
        </button>
        {uploadState.error && <Notice error>{uploadState.error}</Notice>}
        {uploadState.message && <p className="upload-success" role="status">{uploadState.message}</p>}
      </section>
    </div>
    {dataset && (overview.loading ? <StatLoading count={dataset.football ? 3 : 1}/> : overview.error ? <Notice error>{overview.error}</Notice> :
      <div className={dataset.football ? 'stat-grid three' : 'stat-grid'}>
        <Stat title={dataset.football ? 'Completed matches' : 'Rows'} value={overview.data?.matches ?? dataset.input_rows} icon={Goal}/>
        {dataset.football && <><Stat title="Teams" value={overview.data?.teams} icon={Users}/>
        <Stat title="Seasons" value={overview.data?.seasons.join(', ') || null} icon={CalendarDays} detail={overview.data?.start_date && overview.data.start_date + ' to ' + overview.data.end_date}/></>}
      </div>)}
    {schema.loading && <Loading>Inspecting schema…</Loading>}
    {(schema.error || preview.error) && <Notice error>{schema.error || preview.error}</Notice>}
    {schema.data && table && <>
      <section className="panel section-panel"><div className="section-top"><h2>Schema and missing values</h2>
        <label className="inline-select">Table<select aria-label="Schema table" value={table} onChange={event => setPicked({ ...picked, [id]: event.target.value })}>
          {tables.map(name => <option key={name}>{name}</option>)}
        </select></label></div>
        <p className="muted">{schema.data.tables[table].row_count.toLocaleString()} rows</p>
        <details open><summary>Columns</summary><Table columns={['name', 'type', 'missing']} rows={schema.data.tables[table].columns}/></details>
      </section>
      <section className="panel section-panel"><h2>Data preview</h2>
        {preview.loading ? <Loading/> : preview.data && <Table columns={preview.data.columns} rows={preview.data.rows} caption="First 15 rows"/>}
      </section>
      <section className="panel section-panel"><h2>Football metrics</h2>
        {dataset.football ? <Table columns={['metric', 'definition', 'recorded', 'availability']}
          rows={Object.entries(schema.data.metrics).map(([key, metric]) => ({ metric: metric.label, definition: metric.description,
            recorded: schema.data.coverage[key + '_coverage'] + ' / ' + schema.data.coverage.team_matches,
            availability: metric.available ? 'Available' : 'Unavailable' }))}/>
          : <p className="muted">This dataset does not contain team-match aggregates. The AI Analyst can query its listed tables.</p>}
      </section>
    </>}
  </>
}
