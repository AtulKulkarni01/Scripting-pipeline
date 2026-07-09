// Tiny API client. Every call goes through here so error handling is uniform.

async function request(path, options = {}) {
  const res = await fetch(`/api${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail || `${res.status} ${res.statusText}`)
  }
  return res.json()
}

export const api = {
  createBrief: (brief) =>
    request('/briefs', { method: 'POST', body: JSON.stringify(brief) }),

  generate: (briefId) =>
    request(`/briefs/${briefId}/generate`, { method: 'POST' }),

  getScript: (scriptId) => request(`/scripts/${scriptId}`),

  regenerate: (scriptId, segmentId, feedback, scope) =>
    request(`/scripts/${scriptId}/segments/${segmentId}/regenerate`, {
      method: 'POST',
      body: JSON.stringify({ feedback, scope }),
    }),

  editSegment: (scriptId, segmentId, blocks) =>
    request(`/scripts/${scriptId}/segments/${segmentId}`, {
      method: 'PATCH',
      body: JSON.stringify({ blocks }),
    }),

  approveSegment: (scriptId, segmentId) =>
    request(`/scripts/${scriptId}/segments/${segmentId}/approve`, { method: 'POST' }),

  approveScript: (scriptId) =>
    request(`/scripts/${scriptId}/approve`, { method: 'POST' }),

  exportScript: (scriptId) => request(`/scripts/${scriptId}/export`),
}
