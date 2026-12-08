const base = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api').replace(/\/$/, '')

export async function api(path, { body, signal } = {}) {
  const form = body instanceof FormData
  let response
  try {
    response = await fetch(base + path, {
      signal,
      method: body === undefined ? 'GET' : 'POST',
      headers: body !== undefined && !form ? { 'Content-Type': 'application/json' } : undefined,
      body: form || body === undefined ? body : JSON.stringify(body),
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new Error('Could not connect to the PitchIQ backend. Check that it is running and try again.')
  }
  const result = await response.json().catch(() => null)
  if (!response.ok) {
    const delay = response.headers.get('Retry-After')
    if (response.status === 429 && /^\d+$/.test(delay || '')) {
      throw new Error(`The analytics service is busy. Try again in ${delay} seconds.`)
    }
    throw new Error(typeof result?.detail === 'string' ? result.detail :
      response.status >= 500 ? 'The backend could not complete this request. Try again shortly.' : 'Check your inputs and try again.')
  }
  if (result === null) throw new Error('The backend returned an unreadable response. Try again shortly.')
  return result
}

export function scoped(path, dataset, season, competition) {
  const params = new URLSearchParams({ dataset_id: dataset })
  if (season) params.set('season', season)
  if (competition) params.set('competition', competition)
  return path + '?' + params
}
