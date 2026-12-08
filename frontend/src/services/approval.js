import { api } from './api'

const SESSION = 'pitchiq.approval-session'
function session() {
  let value = sessionStorage.getItem(SESSION)
  if (!value) {
    value = Array.from(crypto.getRandomValues(new Uint8Array(32)),
      byte => byte.toString(16).padStart(2, '0')).join('')
    sessionStorage.setItem(SESSION, value)
  }
  return value
}

export async function revision(item) {
  const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(item)))
  return Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, '0')).join('')
}

export async function proposeDeletion(item) {
  const body = { action: 'delete_saved_analysis', session: session(), analysis_id: item.id,
    title: item.title, revision: await revision(item) }
  const response = await api('/approvals', { body })
  return { ...response, proposed: body }
}

export function resolveDeletion(approval, decision) {
  return api(`/approvals/${approval.approval_id}/decision`, { body: { ...approval.proposed, decision } })
}

