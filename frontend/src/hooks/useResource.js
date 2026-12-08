import { useEffect, useState } from 'react'
import { api } from '../services/api'

export function useResource(path) {
  const [state, setState] = useState({})
  useEffect(() => {
    if (!path) return
    const controller = new AbortController()
    api(path, { signal: controller.signal })
      .then(data => setState({ path, data }))
      .catch(error => { if (!controller.signal.aborted) setState({ path, error: error.message }) })
    return () => controller.abort()
  }, [path])
  return state.path === path ? state : { loading: Boolean(path) }
}
