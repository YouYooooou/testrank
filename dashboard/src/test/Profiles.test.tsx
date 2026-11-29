import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { ProfilesPage } from '../profiles'
import type { ManagedProfile, ProfileConfiguration, ProfileInput, ProfileValidation } from '../types'

const alpha: ManagedProfile = {
  id: 'alpha', label: 'Profil Alpha', description: 'Tests de parsing.', project: 'owner@Example',
  repository: 'C:\\repositories\\example', javaHome: 'C:\\tools\\jdk', maven: 'C:\\tools\\mvn.cmd',
  classes: ['example.ParserTest', 'example.ValuesTest'], offline: true,
  mode: 'shadow', available: true, unavailableReason: null,
}
const beta: ProfileInput = {
  id: 'beta', label: 'Profil Beta', description: 'Tests locaux.', project: 'owner@Example',
  repository: 'C:\\repositories\\beta', javaHome: 'C:\\tools\\jdk', maven: 'C:\\tools\\mvn.cmd',
  classes: ['example.FirstTest', 'example.SecondTest'], offline: true,
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
function valid(profile: ProfileInput, message = 'Le chemin est disponible.'): ProfileValidation {
  return { valid: true, profile, checkedAt: '2026-11-19T15:00:00Z',
    checks: [{ key: 'repository', label: 'Dépôt Git', status: 'ok', message }] }
}
interface Call { url: string; method: string; body: unknown; signal: AbortSignal | null }
interface ServerState {
  configuration: ProfileConfiguration
  validation: (input: ProfileInput, call: Call) => Promise<Response>
  mutation: ((call: Call) => Response | null) | null
}
function backend(profiles: ManagedProfile[] = []) {
  const calls: Call[] = []
  const state: ServerState = { configuration: { revision: 'r1', profiles }, validation: input => Promise.resolve(json(valid(input))), mutation: null }
  let version = 1
  const fetch = vi.fn((input: RequestInfo | URL, options?: RequestInit) => {
    const call: Call = { url: String(input), method: options?.method ?? 'GET',
      body: options?.body ? JSON.parse(String(options.body)) : null, signal: options?.signal as AbortSignal ?? null }
    calls.push(call)
    if (call.url === '/api/health') return Promise.resolve(json({ status: 'ok', registryAvailable: true, rankingServiceAvailable: true, readOnly: true }))
    if (call.url === '/api/execution-profile-configuration') return Promise.resolve(json(state.configuration))
    if (call.url === '/api/execution-profiles/validate') return state.validation(call.body as ProfileInput, call)
    if (call.url === '/api/execution-profiles' && call.method === 'GET') return Promise.resolve(json(state.configuration.profiles))
    if (call.url === '/api/jobs') return Promise.resolve(json([]))
    if (['POST', 'PUT', 'DELETE'].includes(call.method) && call.url.startsWith('/api/execution-profiles')) {
      const custom = state.mutation?.(call)
      if (custom) return Promise.resolve(custom)
      const revision = `r${++version}`
      if (call.method === 'DELETE') {
        const id = decodeURIComponent(call.url.split('/').pop()!)
        state.configuration = { revision, profiles: state.configuration.profiles.filter(profile => profile.id !== id) }
        return Promise.resolve(json({ revision }))
      }
      const payload = call.body as { revision: string; profile: ProfileInput }
      const profile: ManagedProfile = { ...payload.profile, mode: 'shadow', available: true, unavailableReason: null }
      state.configuration = { revision, profiles: [...state.configuration.profiles.filter(item => item.id !== profile.id), profile] }
      return Promise.resolve(json({ revision, profile }, call.method === 'POST' ? 201 : 200))
    }
    return Promise.resolve(json({ message: 'Route de test inconnue' }, 404))
  })
  vi.stubGlobal('fetch', fetch)
  return { state, calls, fetch }
}

function fill(profile: ProfileInput) {
  const values: Record<string, string> = {
    'Identifiant du profil': profile.id, 'Nom affiché': profile.label, Description: profile.description,
    'Identifiant du projet': profile.project, 'Chemin du dépôt Git': profile.repository,
    'Chemin du JDK': profile.javaHome, 'Exécutable Maven': profile.maven, 'Classes de tests': profile.classes.join('\n'),
  }
  for (const [name, value] of Object.entries(values)) fireEvent.change(screen.getByRole('textbox', { name }), { target: { value } })
}
async function verify() {
  const button = screen.getByRole('button', { name: 'Vérifier le profil' })
  await waitFor(() => expect(button).toBeEnabled())
  await userEvent.click(button)
  expect(await screen.findByRole('heading', { name: 'Configuration vérifiée' })).toBeVisible()
}
const saves = (calls: Call[]) => calls.filter(call => ['POST', 'PUT', 'DELETE'].includes(call.method) && call.url !== '/api/execution-profiles/validate')

beforeEach(() => window.history.replaceState(null, '', '/#/profiles'))
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

describe('Configuration des profils locaux', () => {
  it('commence avec des chemins vides puis vérifie, crée et propose le lancement sans exécuter de tests', async () => {
    const server = backend()
    render(<App />)
    expect(await screen.findByText('Aucun profil configuré')).toBeVisible()
    expect(screen.getByRole('textbox', { name: 'Chemin du dépôt Git' })).toHaveValue('')
    expect(screen.getByRole('textbox', { name: 'Chemin du JDK' })).toHaveValue('')
    expect(screen.getByRole('button', { name: 'Enregistrer le profil' })).toBeDisabled()
    fill(beta)
    await verify()
    const verification = server.calls.find(call => call.url.endsWith('/validate'))!
    expect(verification.body).toEqual(beta)
    const button = screen.getByRole('button', { name: 'Enregistrer le profil' })
    fireEvent.click(button); fireEvent.click(button)
    expect(await screen.findByText('Le profil « Profil Beta » est enregistré.')).toBeVisible()
    expect(saves(server.calls)).toHaveLength(1)
    expect(saves(server.calls)[0].body).toEqual({ revision: 'r1', profile: beta })
    const link = screen.getByRole('link', { name: 'Choisir ce profil' })
    expect(link).toHaveAttribute('href', '#/jobs?profile=beta')
    await userEvent.click(link)
    expect(await screen.findByRole('radio', { name: /Profil Beta/ })).toBeChecked()
    expect(server.calls.some(call => call.url === '/api/jobs' && call.method === 'POST')).toBe(false)
  })

  it('affiche les points invalides et garde la sauvegarde désactivée', async () => {
    const server = backend()
    server.state.validation = () => Promise.resolve(json({ valid: false, profile: null, checkedAt: '2026-11-19T15:00:00Z',
      checks: [{ key: 'repository', label: 'Dépôt Git', status: 'error', message: 'Le dépôt indiqué est introuvable.' }] }))
    render(<ProfilesPage revision={0} />)
    fill(beta)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Vérifier le profil' })).toBeEnabled())
    await userEvent.click(screen.getByRole('button', { name: 'Vérifier le profil' }))
    expect(await screen.findByRole('heading', { name: 'Des points sont à corriger' })).toBeVisible()
    expect(screen.getByText('Le dépôt indiqué est introuvable.')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Enregistrer le profil' })).toBeDisabled()
    expect(saves(server.calls)).toHaveLength(0)
  })

  it('modifie un profil avec son identifiant immuable et envoie un PUT', async () => {
    const server = backend([alpha])
    render(<ProfilesPage revision={0} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Modifier le profil Profil Alpha' }))
    expect(screen.getByRole('textbox', { name: 'Identifiant du profil' })).toHaveAttribute('readonly')
    expect(screen.getByRole('textbox', { name: 'Identifiant du profil' })).toHaveValue('alpha')
    fireEvent.change(screen.getByRole('textbox', { name: 'Nom affiché' }), { target: { value: 'Alpha modifié' } })
    await verify()
    await userEvent.click(screen.getByRole('button', { name: 'Enregistrer le profil' }))
    expect(await screen.findByText('Le profil « Alpha modifié » est enregistré.')).toBeVisible()
    expect(saves(server.calls)[0]).toMatchObject({ method: 'PUT', url: '/api/execution-profiles/alpha' })
    expect((saves(server.calls)[0].body as { profile: ProfileInput }).profile.id).toBe('alpha')
  })

  it('copie les chemins et les classes tout en demandant un nouvel identifiant', async () => {
    backend([alpha])
    render(<ProfilesPage revision={0} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Copier le profil Profil Alpha' }))
    expect(screen.getByRole('textbox', { name: 'Identifiant du profil' })).toHaveValue('')
    expect(screen.getByRole('textbox', { name: 'Identifiant du profil' })).not.toHaveAttribute('readonly')
    expect(screen.getByRole('textbox', { name: 'Chemin du JDK' })).toHaveValue(alpha.javaHome)
    expect(screen.getByRole('textbox', { name: 'Exécutable Maven' })).toHaveValue(alpha.maven)
    expect(screen.getByRole('textbox', { name: 'Classes de tests' })).toHaveValue(alpha.classes.join('\n'))
    expect(screen.getByRole('button', { name: 'Enregistrer le profil' })).toBeDisabled()
  })

  it('demande une confirmation interne puis supprime une seule fois avec la révision', async () => {
    const server = backend([alpha])
    render(<ProfilesPage revision={0} />)
    const remove = await screen.findByRole('button', { name: 'Supprimer le profil Profil Alpha' })
    await userEvent.click(remove)
    const confirmation = screen.getByRole('alertdialog')
    expect(confirmation).toHaveTextContent('Une sauvegarde locale permet une restauration manuelle.')
    await userEvent.click(within(confirmation).getByRole('button', { name: 'Conserver le profil' }))
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    expect(document.activeElement).toBe(remove)
    expect(saves(server.calls)).toHaveLength(0)
    await userEvent.click(remove)
    const confirm = screen.getByRole('button', { name: 'Confirmer la suppression' })
    fireEvent.click(confirm); fireEvent.click(confirm)
    expect(await screen.findByText(/Le profil « Profil Alpha » a été supprimé/)).toBeVisible()
    expect(saves(server.calls)).toHaveLength(1)
    expect(saves(server.calls)[0]).toMatchObject({ method: 'DELETE', body: { revision: 'r1' } })
    expect(screen.queryByRole('button', { name: 'Modifier le profil Profil Alpha' })).not.toBeInTheDocument()
  })

  it('conserve le brouillon après un conflit 409 et utilise la révision rechargée après une nouvelle vérification', async () => {
    const server = backend([alpha])
    let conflict = true
    server.state.mutation = () => {
      if (!conflict) return null
      conflict = false
      server.state.configuration = { revision: 'r2', profiles: [{ ...alpha, label: 'Version du serveur' }] }
      return json({ message: 'La révision de la configuration a changé.' }, 409)
    }
    render(<ProfilesPage revision={0} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Modifier le profil Profil Alpha' }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Nom affiché' }), { target: { value: 'Ma saisie conservée' } })
    await verify()
    await userEvent.click(screen.getByRole('button', { name: 'Enregistrer le profil' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('La révision de la configuration a changé.')
    expect(await screen.findByRole('button', { name: 'Modifier le profil Version du serveur' })).toBeVisible()
    expect(screen.getByRole('textbox', { name: 'Nom affiché' })).toHaveValue('Ma saisie conservée')
    expect(screen.getByRole('textbox', { name: 'Chemin du dépôt Git' })).toHaveValue(alpha.repository)
    expect(screen.getByRole('button', { name: 'Enregistrer le profil' })).toBeDisabled()
    expect(screen.getByText(/Votre saisie est conservée et la liste est rechargée/)).toBeVisible()
    await verify()
    await userEvent.click(screen.getByRole('button', { name: 'Enregistrer le profil' }))
    expect(await screen.findByText('Le profil « Ma saisie conservée » est enregistré.')).toBeVisible()
    expect((saves(server.calls)[1].body as { revision: string }).revision).toBe('r2')
  })

  it('exige une nouvelle confirmation si la configuration change avant la suppression', async () => {
    const server = backend([alpha])
    const view = render(<ProfilesPage revision={0} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Supprimer le profil Profil Alpha' }))
    expect(screen.getByRole('alertdialog')).toBeVisible()
    server.state.configuration = { revision: 'r2', profiles: [{ ...alpha, label: 'Alpha actualisé' }] }
    view.rerender(<ProfilesPage revision={1} />)
    expect(await screen.findByText(/Rouvrez la confirmation de suppression/)).toBeVisible()
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    expect(saves(server.calls)).toHaveLength(0)
    await userEvent.click(screen.getByRole('button', { name: 'Supprimer le profil Alpha actualisé' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirmer la suppression' }))
    expect(await screen.findByText(/Le profil « Alpha actualisé » a été supprimé/)).toBeVisible()
    expect(saves(server.calls)[0].body).toEqual({ revision: 'r2' })
  })

  it('annule une vérification devenue obsolète et ignore sa réponse tardive, même après une nouvelle vérification', async () => {
    const server = backend()
    let finishOld: (response: Response) => void = () => {}
    const old = new Promise<Response>(resolve => { finishOld = resolve })
    let checked = 0
    server.state.validation = input => ++checked === 1 ? old : Promise.resolve(json(valid(input, 'Le nouveau chemin est disponible.')))
    render(<ProfilesPage revision={0} />)
    fill(beta)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Vérifier le profil' })).toBeEnabled())
    const form = screen.getByRole('form', { name: 'Ajouter un profil' })
    fireEvent.submit(form); fireEvent.submit(form)
    expect(checked).toBe(1)
    const first = server.calls.find(call => call.url.endsWith('/validate'))!
    fireEvent.change(screen.getByRole('textbox', { name: 'Chemin du dépôt Git' }), { target: { value: 'C:\\repositories\\new' } })
    expect(first.signal?.aborted).toBe(true)
    await verify()
    expect(screen.getByText('Le nouveau chemin est disponible.')).toBeVisible()
    await act(async () => finishOld(json({ ...valid(beta), valid: false, profile: null,
      checks: [{ key: 'old', label: 'Ancienne réponse', status: 'error', message: 'Ancien chemin rejeté.' }] })))
    expect(screen.queryByText('Ancien chemin rejeté.')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Enregistrer le profil' })).toBeEnabled()
    await userEvent.click(screen.getByRole('checkbox', { name: 'Résoudre les dépendances depuis le cache Maven local' }))
    expect(screen.queryByRole('heading', { name: 'Configuration vérifiée' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Enregistrer le profil' })).toBeDisabled()
  })

  it('invalide le verdict si la configuration est actualisée sans écraser la saisie', async () => {
    const server = backend()
    const view = render(<ProfilesPage revision={0} />)
    fill(beta)
    await verify()
    server.state.configuration = { revision: 'r2', profiles: [alpha] }
    view.rerender(<ProfilesPage revision={1} />)
    expect(await screen.findByText(/La configuration a été actualisée/)).toBeVisible()
    expect(screen.getByRole('textbox', { name: 'Nom affiché' })).toHaveValue(beta.label)
    expect(screen.getByRole('button', { name: 'Enregistrer le profil' })).toBeDisabled()
  })

  it.each([422, 503])('garde la saisie après une erreur HTTP %i de sauvegarde et exige une nouvelle vérification', async status => {
    const server = backend()
    server.state.mutation = () => json({ message: 'La configuration ne peut pas être enregistrée.' }, status)
    render(<ProfilesPage revision={0} />)
    fill(beta)
    await verify()
    await userEvent.click(screen.getByRole('button', { name: 'Enregistrer le profil' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('La configuration ne peut pas être enregistrée.')
    expect(screen.getByRole('textbox', { name: 'Nom affiché' })).toHaveValue(beta.label)
    expect(screen.getByRole('button', { name: 'Enregistrer le profil' })).toBeDisabled()
  })

  it('interrompt la vérification au démontage du formulaire', async () => {
    const server = backend()
    let finish: (response: Response) => void = () => {}
    server.state.validation = () => new Promise<Response>(resolve => { finish = resolve })
    const view = render(<ProfilesPage revision={0} />)
    fill(beta)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Vérifier le profil' })).toBeEnabled())
    fireEvent.submit(screen.getByRole('form', { name: 'Ajouter un profil' }))
    const pending = server.calls.find(call => call.url.endsWith('/validate'))!
    view.unmount()
    expect(pending.signal?.aborted).toBe(true)
    await act(async () => finish(json(valid(beta))))
    expect(screen.queryByRole('heading', { name: 'Configuration vérifiée' })).not.toBeInTheDocument()
  })
})
