import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import type { Model, Overview, Project, Ranking, RunDetail, RunSummary } from '../types'

const run: RunSummary = {
  id: 'run-known', project: 'owner@Example', commitSha: 'abc1234567890', startedAt: '2026-11-13T10:00:00Z',
  finishedAt: '2026-11-13T10:01:00Z', state: 'finished_with_reports', status: 'passed', exitCode: 0,
  reportCount: 1, classCount: 1, testCount: 1, failures: 0, errors: 0, skipped: 0, durationSeconds: 0.5, decisionAvailable: true,
}
const projects: Project[] = [{ id: 'owner@Example', name: 'Example', owner: 'owner', runCount: 1, testCount: 1,
  failureCount: 0, errorCount: 0, classObservationCount: 1, lastRunAt: run.startedAt, failedRunCount: 0 }]
const model: Model = { status: 'pilot', featureCount: 12, trainingRows: 10, positiveTrainingRows: 2, validationRows: 3,
  testRows: 4, validationPositiveRows: 0, testPositiveRows: 0, sha256: 'a'.repeat(64), limitations: ['Support limité.'] }
const overview: Overview = { projectCount: 1, runCount: 1, completedRunCount: 1, failedRunCount: 0,
  noReportRunCount: 0, classObservationCount: 1, testCount: 1, failureCount: 0, errorCount: 0, skippedCount: 0,
  recentRuns: [run], dailyActivity: [{ date: '2026-11-13', runs: 1, tests: 1, failures: 0, errors: 0 }],
  source: { registryName: 'fixture.sqlite', readOnly: true } }
const detail: RunDetail = { ...run, repository: '/fixture', decisionSha256: 'b'.repeat(64), decisionRecordedAt: run.startedAt,
  observedAvailableAt: run.finishedAt, candidateClasses: ['example.ParserTest'], mode: 'shadow', observations: [
    { classname: 'example.ParserTest', testCount: 1, failures: 0, errors: 0, skipped: 0, durationSeconds: 0.5,
      status: 'passed', testcases: [{ name: 'parsesInput', status: 'no_failure_reported', durationSeconds: 0.5 }] },
  ] }
const ranking: Ranking = { runId: run.id, modelSha256: 'a'.repeat(64), decisionSha256: 'b'.repeat(64),
  snapshotSha256: 'c'.repeat(64), kind: 'replay', calculatedAt: '2026-11-18T14:00:00Z',
  order: ['example.ParserTest'], scores: [{ classname: 'example.ParserTest', score: 0.0312 }] }
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

function fallback(input: RequestInfo | URL): Promise<Response> {
  const url = new URL(String(input), 'http://localhost')
  if (url.pathname === '/api/health') return Promise.resolve(json({ status: 'ok', registryAvailable: true, rankingServiceAvailable: true, readOnly: true }))
  if (url.pathname === '/api/projects') return Promise.resolve(json(projects))
  if (url.pathname === '/api/model') return Promise.resolve(json(model))
  if (url.pathname === '/api/overview') return Promise.resolve(json(overview))
  if (url.pathname === '/api/runs') return Promise.resolve(json({ items: [run], total: 1, page: 0, size: 12 }))
  if (url.pathname === `/api/runs/${run.id}`) return Promise.resolve(json(detail))
  return Promise.resolve(json({ message: 'Route de test inconnue' }, 404))
}

beforeEach(() => { window.history.replaceState(null, '', '/#/overview'); vi.stubGlobal('fetch', vi.fn(fallback)) })
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('Console TestRank', () => {
  it('présente une erreur du registre puis recharge les données au clic', async () => {
    let failed = false
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => {
      if (String(input) === '/api/overview' && !failed) { failed = true; return Promise.resolve(json({ message: 'Registre inaccessible' }, 503)) }
      return fallback(input)
    }))
    render(<App />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Registre inaccessible')
    await userEvent.click(screen.getByRole('button', { name: 'Réessayer' }))
    expect(await screen.findByRole('link', { name: run.id })).toBeVisible()
    expect(screen.queryByText('Registre inaccessible')).not.toBeInTheDocument()
  })

  it('charge la liste puis applique les filtres projet et statut avec un état vide', async () => {
    window.history.replaceState(null, '', '/#/runs')
    let finish: (response: Response) => void = () => {}
    const pending = new Promise<Response>(resolve => { finish = resolve })
    const calls: string[] = []
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL) => {
      const url = String(input); calls.push(url)
      if (url.startsWith('/api/runs?')) return url.includes('status=failed') ? Promise.resolve(json({ items: [], total: 0, page: 0, size: 12 })) : pending
      return fallback(input)
    }))
    render(<App />)
    expect(screen.getByText('Recherche des exécutions…')).toBeVisible()
    await act(async () => finish(json({ items: [run], total: 1, page: 0, size: 12 })))
    expect(await screen.findByRole('link', { name: run.id })).toBeVisible()
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Filtrer par projet' }), 'owner@Example')
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Filtrer par statut' }), 'failed')
    expect(await screen.findByText('Aucune exécution ne correspond')).toBeVisible()
    expect(calls.some(url => url.includes('project=owner%40Example') && url.includes('status=failed'))).toBe(true)
    expect(window.location.hash).toContain('status=failed')
  })

  it('ignore une ancienne réponse reçue après une recherche plus récente', async () => {
    window.history.replaceState(null, '', '/#/runs')
    let finishOld: (response: Response) => void = () => {}
    const old = new Promise<Response>(resolve => { finishOld = resolve })
    let previousSignal: AbortSignal | undefined
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, options?: RequestInit) => {
      const url = String(input)
      if (url.startsWith('/api/runs?')) {
        if (!url.includes('query=')) { previousSignal = options?.signal as AbortSignal; return old }
        return Promise.resolve(json({ items: [{ ...run, id: 'new-result' }], total: 1, page: 0, size: 12 }))
      }
      return fallback(input)
    }))
    render(<App />)
    fireEvent.change(screen.getByRole('searchbox', { name: 'Rechercher une exécution' }), { target: { value: 'nouveau' } })
    expect(await screen.findByRole('link', { name: 'new-result' })).toBeVisible()
    expect(previousSignal?.aborted).toBe(true)
    await act(async () => finishOld(json({ items: [{ ...run, id: 'old-result' }], total: 1, page: 0, size: 12 })))
    expect(screen.queryByRole('link', { name: 'old-result' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'new-result' })).toBeVisible()
  })

  it('déplie les méthodes et rejoue le classement avec une erreur récupérable', async () => {
    window.history.replaceState(null, '', `/#/runs/${run.id}`)
    let requests = 0
    vi.stubGlobal('fetch', vi.fn((input: RequestInfo | URL, options?: RequestInit) => {
      if (String(input).endsWith('/ranking')) {
        expect(options?.method).toBe('POST'); requests++
        return Promise.resolve(requests === 1 ? json({ message: 'Service de classement indisponible' }, 503) : json(ranking))
      }
      return fallback(input)
    }))
    render(<App />)
    await userEvent.click(await screen.findByText('ParserTest'))
    expect(screen.getByText('parsesInput')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Recalculer le classement' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Service de classement indisponible')
    await userEvent.click(screen.getByRole('button', { name: 'Recalculer le classement' }))
    expect(await screen.findByText('Rejeu calculé après coup')).toBeVisible()
    expect(screen.getByRole('columnheader', { name: 'Score relatif' })).toBeVisible()
    expect(screen.getByText('0,0312')).toBeVisible()
    expect(screen.getByText(/calibration en probabilités reste à évaluer/)).toBeVisible()
  })

  it('permet de sauter au contenu au clavier sans changer la page du routeur', async () => {
    window.history.replaceState(null, '', '/#/projects')
    render(<App />)
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Projets', level: 1 })).toBeVisible())
    await userEvent.click(screen.getByRole('link', { name: 'Accéder au contenu' }))
    expect(window.location.hash).toBe('#/projects')
    expect(document.activeElement).toBe(screen.getByRole('main'))
  })
})
