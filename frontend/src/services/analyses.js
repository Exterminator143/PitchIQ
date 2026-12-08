export const canReplay = replay => Boolean(replay && /^\/(discover|opposition\/report|trends\/team|scenarios\/simulate|predictions\/(match|backtest)|scouting\/(similar|hidden-gems)|lineups\/optimize|tactics\/(shots|heatmaps\/(generate|compare)))(?:\?|$)/.test(replay.path))

const STORAGE = 'pitchiq.analyses.v2'
export function readAnalyses() {
  try {
    const entries = JSON.parse(localStorage.getItem(STORAGE) ?? '[]')
    return Array.isArray(entries) ? entries : []
  } catch {
    return []
  }
}

export function storeAnalyses(items) {
  localStorage.setItem(STORAGE, JSON.stringify(items.slice(0, 24)))
}

export function saveAnalysis({ title, result, dataset, question, replay }) {
  const item = { id: crypto.randomUUID(), created: new Date().toISOString(), title, result,
    dataset, question, replay }
  storeAnalyses([item, ...readAnalyses()])
  return item
}

export async function exportCsv(title, columns, rows) {
  const base = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api').replace(/\/$/, '')
  const response = await fetch(base + '/export/csv', { method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title, columns, rows }) })
  if (!response.ok) throw new Error('CSV export failed. Try a smaller result.')
  const href = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = href
  anchor.download = (title.replace(/[^a-zA-Z0-9_-]+/g, '-').slice(0, 80) || 'pitchiq') + '.csv'
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(href), 1000)
}


const DASHBOARD = 'pitchiq.dashboard.v2'
export function dashboardLayout() {
  try {
    const value = JSON.parse(localStorage.getItem(DASHBOARD))
    if (value && Array.isArray(value.widgets)) return value
  } catch {
    // Recover the default layout when the stored snapshot is unreadable.
  }
  return { name: 'My Dashboard', widgets: [] }
}

export function storeDashboard(layout) {
  localStorage.setItem(DASHBOARD, JSON.stringify(layout))
}

export function addDashboardSnapshot(snapshot) {
  const layout = dashboardLayout()
  if (layout.widgets.length >= 12) throw new Error('The dashboard is full. Remove a widget and try again.')
  storeDashboard({ ...layout, widgets: [...layout.widgets, { ...snapshot, id: crypto.randomUUID() }] })
}
