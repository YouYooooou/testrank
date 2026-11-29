import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { JobDetailPage } from '../jobs'
import type { ExecutionProfile, Job, JobResult } from '../types'

const profile: ExecutionProfile = {
  id: 'local-profile', label: 'Tests locaux du projet', description: 'Vérification des fonctions de parsing.',
  project: 'owner@Example', repository: '/configured/repository', javaHome: '/configured/jdk',
  classes: ['example.ParserTest'], mode: 'shadow', offline: true, available: true, unavailableReason: null,
}
const job: Job = {
  id: 'f4b246eb-ea72-4e5c-a3c2-d987f2310456', profileId: profile.id, profileLabel: profile.label,
  project: profile.project, status: 'queued', createdAt: '2026-11-19T10:00:00Z', startedAt: null,
  finishedAt: null, exitCode: null, message: 'Le lancement est en attente.', runId: null, counts: null,
  cancelRequested: false, manualCleanupRequired: false, logText: '', result: null,
}
const result: JobResult = {
  schemaVersion: 1, status: 'collected', runId: 'new-run', message: null, manualCleanupRequired: false,
  counts: { observations: 1, tests: 1, failures: 0, errors: 0, skipped: 0 },
  observations: [{ classname: 'example.ParserTest', testCount: 1, failures: 0, errors: 0, skipped: 0,
    durationSeconds: 0.4, status: 'passed', testcases: [{ name: 'parsesInput', status: 'no_failure_reported', durationSeconds: 0.4 }] }],
  ranking: { kind: 'pre_execution', runId: 'new-run', decisionSha256: 'd'.repeat(64), modelSha256: 'a'.repeat(64),
    recordedAt: '2026-11-19T10:00:01Z', status: 'ranked', order: ['example.ParserTest'], scores: [{ classname: 'example.ParserTest', score: 0.042 }] },
  decisionRecordedAt: '2026-11-19T10:00:01Z', processStartedAt: '2026-11-19T10:00:02Z',
}
const running: Job = { ...job, status: 'running', startedAt: '2026-11-19T10:00:02Z', message: 'Maven exécute les tests.', logText: '[INFO] Running example.ParserTest' }
const succeeded: Job = { ...running, status: 'succeeded', finishedAt: '2026-11-19T10:00:05Z', exitCode: 0,
  message: 'Les tests sont terminés.', runId: 'new-run', counts: result.counts, result, logText: '[INFO] BUILD SUCCESS' }
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const endpoint = `/api/jobs/${job.id}`

function defaults(input: RequestInfo | URL) {
  const url = String(input)
  if (url === '/api/health') return Promise.resolve(json({ status: 'ok', registryAvailable: true, rankingServiceAvailable: true, readOnly: true }))
  if (url === '/api/execution-profiles') return Promise.resolve(json([profile]))
  if (url === '/api/jobs') return Promise.resolve(json([]))
  return Promise.resolve(json({ message: 'Route de test inconnue' }, 404))
}

beforeEach(() => {
  window.history.replaceState(null, '', '/#/jobs')
  vi.stubGlobal('fetch', vi.fn(defaults))
})
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals() })

describe('Lancements Maven locaux', () => {
  it('lance une seule fois, suit le job et affiche le classement réellement enregistré avant les tests', async () => {
    let completePost: (response: Response) => void = () => {}
    const pendingPost = new Promise<Response>(resolve => { completePost = resolve })
    let postCount = 0
    let polls = 0
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, options?: RequestInit) => {
      const url = String(input)
      if (url === '/api/jobs' && options?.method === 'POST') {
        postCount++
        expect(JSON.parse(String(options.body))).toEqual({ profileId: profile.id })
        return pendingPost
      }
      if (url === endpoint) return Promise.resolve(json(++polls === 1 ? running : succeeded))
      return defaults(input)
    }))
    render(<App />)
    const submit = await screen.findByRole('button', { name: 'Lancer les tests' })
    await waitFor(() => expect(submit).toBeEnabled())
    const form = screen.getByRole('form', { name: 'Lancer un profil de tests' })
    fireEvent.submit(form)
    fireEvent.submit(form)
    expect(postCount).toBe(1)
    expect(screen.getByRole('button', { name: 'Lancement en cours…' })).toBeDisabled()
    await act(async () => completePost(json(job, 202)))
    expect(await screen.findByRole('heading', { name: 'Suivi de l’exécution' })).toBeVisible()
    expect(await screen.findByText('[INFO] Running example.ParserTest')).toBeVisible()
    expect(await screen.findByRole('heading', { name: 'Classement enregistré avant les tests' }, { timeout: 4500 })).toBeVisible()
    expect(screen.getByText('0,0420')).toBeVisible()
    expect(screen.getByText('[INFO] BUILD SUCCESS')).toBeVisible()
    expect(screen.queryByText('Rejeu calculé après coup')).not.toBeInTheDocument()
    await userEvent.click(screen.getByText('ParserTest'))
    expect(screen.getByText('parsesInput')).toBeVisible()
    expect(window.location.hash).toBe(`#/jobs/${job.id}`)
  })

  it('annule le job et ignore une réponse de suivi antérieure à l’annulation', async () => {
    window.history.replaceState(null, '', `/#/jobs/${job.id}`)
    let finishOldPoll: (response: Response) => void = () => {}
    const oldPoll = new Promise<Response>(resolve => { finishOldPoll = resolve })
    const oldSignals: AbortSignal[] = []
    let getCount = 0
    let cancelCount = 0
    const cancelling: Job = { ...running, status: 'cancelling', cancelRequested: true, message: 'Arrêt demandé au superviseur.' }
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, options?: RequestInit) => {
      if (String(input) === `${endpoint}/cancel`) {
        cancelCount++
        expect(options?.method).toBe('POST')
        expect(options?.body).toBe('{}')
        return Promise.resolve(json(cancelling, 202))
      }
      if (String(input) === endpoint) {
        getCount++
        if (getCount === 1) return Promise.resolve(json(running))
        if (getCount === 2) { oldSignals.push(options?.signal as AbortSignal); return oldPoll }
        return Promise.resolve(json(cancelling))
      }
      return defaults(input)
    }))
    render(<App />)
    expect(await screen.findByRole('button', { name: 'Annuler l’exécution' })).toBeEnabled()
    await waitFor(() => expect(getCount).toBe(2), { timeout: 4000 })
    await userEvent.click(screen.getByRole('button', { name: 'Annuler l’exécution' }))
    expect(await screen.findByRole('button', { name: 'Annulation en cours…' })).toBeDisabled()
    expect(cancelCount).toBe(1)
    expect(oldSignals[0]?.aborted).toBe(true)
    await act(async () => finishOldPoll(json(running)))
    expect(screen.getByRole('heading', { name: 'Annulation en cours' })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Annuler l’exécution' })).not.toBeInTheDocument()
  })

  it('affiche un conflit de lancement sans soumettre une seconde demande ni changer de page', async () => {
    let posts = 0
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, options?: RequestInit) => {
      if (String(input) === '/api/jobs' && options?.method === 'POST') {
        posts++
        return Promise.resolve(json({ message: 'Une exécution est déjà active.' }, 409))
      }
      return defaults(input)
    }))
    render(<App />)
    const button = await screen.findByRole('button', { name: 'Lancer les tests' })
    await waitFor(() => expect(button).toBeEnabled())
    await userEvent.click(button)
    expect(await screen.findByRole('alert')).toHaveTextContent('Une exécution est déjà active.')
    expect(posts).toBe(1)
    expect(button).toBeEnabled()
    expect(window.location.hash).toBe('#/jobs')
  })

  it.each([400, 422, 503])('présente une erreur HTTP %i du lancement et permet une nouvelle tentative explicite', async status => {
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, options?: RequestInit) => {
      if (String(input) === '/api/jobs' && options?.method === 'POST') return Promise.resolve(json({ message: 'Le profil ne peut pas être exécuté.' }, status))
      return defaults(input)
    }))
    render(<App />)
    const button = await screen.findByRole('button', { name: 'Lancer les tests' })
    await waitFor(() => expect(button).toBeEnabled())
    await userEvent.click(button)
    expect(await screen.findByRole('alert')).toHaveTextContent('Le profil ne peut pas être exécuté.')
    expect(button).toBeEnabled()
  })

  it('présente un guide lorsque le serveur ne propose aucun profil', async () => {
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => String(input) === '/api/execution-profiles' ? Promise.resolve(json([])) : defaults(input)))
    render(<App />)
    expect(await screen.findByText('Aucun profil d’exécution configuré')).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Lancer les tests' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByText('Comment préparer un profil ?'))
    expect(screen.getByText(/Un profil associe un dépôt local/)).toBeVisible()
  })

  it('arrête le polling lorsque le suivi est démonté', async () => {
    vi.useFakeTimers()
    let getCount = 0
    vi.stubGlobal('fetch', vi.fn(() => { getCount++; return Promise.resolve(json(running)) }))
    const mounted = render(<JobDetailPage jobId={job.id} revision={0} retry={() => {}} />)
    await act(async () => vi.advanceTimersByTimeAsync(0))
    expect(screen.getByRole('button', { name: 'Annuler l’exécution' })).toBeVisible()
    mounted.unmount()
    await act(async () => vi.advanceTimersByTimeAsync(4000))
    expect(getCount).toBe(1)
  })
})
