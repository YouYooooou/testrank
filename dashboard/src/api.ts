import { useEffect, useState } from 'react'

export class ApiError extends Error {
  constructor(message: string, public readonly status: number) {
    super(message)
    this.name = 'ApiError'
  }
}

export async function request<T>(url: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(url, { headers: { Accept: 'application/json' }, ...options })
  if (!response.ok) {
    let message = `La requête a échoué (${response.status}).`
    try {
      const body: unknown = await response.json()
      if (body && typeof body === 'object' && 'message' in body && typeof body.message === 'string') message = body.message
    } catch { /* The HTTP status remains useful when the response has no JSON body. */ }
    throw new ApiError(message, response.status)
  }
  return response.json() as Promise<T>
}

export function useResource<T>(url: string, revision = 0) {
  const [state, setState] = useState<{ data: T | null; loading: boolean; error: string | null }>({ data: null, loading: true, error: null })
  useEffect(() => {
    const controller = new AbortController()
    let current = true
    setState({ data: null, loading: true, error: null })
    request<T>(url, { signal: controller.signal }).then(
      data => { if (current) setState({ data, loading: false, error: null }) },
      error => { if (current && !controller.signal.aborted) setState({ data: null, loading: false, error: error instanceof Error ? error.message : 'Le service est indisponible.' }) },
    )
    return () => { current = false; controller.abort() }
  }, [url, revision])
  return state
}

export function useDebounced(value: string, delay = 250) {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const timeout = window.setTimeout(() => setDebounced(value), delay)
    return () => window.clearTimeout(timeout)
  }, [value, delay])
  return debounced
}
