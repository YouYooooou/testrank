import { useEffect, useRef, useState } from 'react'
import { useResource } from './api'
import { Icon, type IconName } from './components'
import { ModelPage, OverviewPage, ProjectsPage, RunDetailPage, RunsPage } from './pages'
import { JobDetailPage, JobsPage } from './jobs'
import { ProfilesPage } from './profiles'
import type { Health } from './types'

type Page = 'overview' | 'runs' | 'projects' | 'model' | 'jobs' | 'profiles'
export interface Route { page: Page; runId?: string; jobId?: string; profileId: string; project: string; status: string; query: string; pageIndex: number }
export function parseRoute(hash: string): Route {
  const [path, query = ''] = hash.replace(/^#\/?/, '').split('?')
  const [section, id] = path.split('/')
  const params = new URLSearchParams(query)
  const page = ['runs', 'projects', 'model', 'jobs', 'profiles'].includes(section) ? section as Page : 'overview'
  let runId: string | undefined
  let jobId: string | undefined
  if (id && (page === 'runs' || page === 'jobs')) {
    let decoded: string
    try { decoded = decodeURIComponent(id) } catch { decoded = id }
    if (page === 'jobs') jobId = decoded
    else runId = decoded
  }
  const pageIndex = Number(params.get('page') ?? 0)
  return { page, runId, jobId, profileId: params.get('profile') ?? '', project: params.get('project') ?? '', status: params.get('status') ?? 'all', query: params.get('q') ?? '', pageIndex: Number.isSafeInteger(pageIndex) && pageIndex >= 0 ? pageIndex : 0 }
}
const navigation: { page: Page; label: string; icon: IconName }[] = [
  { page: 'overview', label: 'Vue d’ensemble', icon: 'overview' },
  { page: 'runs', label: 'Exécutions', icon: 'runs' },
  { page: 'jobs', label: 'Lancer des tests', icon: 'terminal' },
  { page: 'profiles', label: 'Configurer un projet', icon: 'file' },
  { page: 'projects', label: 'Projets', icon: 'projects' },
  { page: 'model', label: 'Modèle', icon: 'model' },
]

function Brand() { return <a className="brand" href="#/overview" aria-label="TestRank, vue d’ensemble"><span className="brand-mark"><Icon name="layers" /></span><span>TESTRANK</span></a> }

export default function App() {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash))
  const [revision, setRevision] = useState(0)
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null)
  const health = useResource<Health>('/api/health', revision)
  const dialog = useRef<HTMLDialogElement>(null)
  const [menuOpen, setMenuOpen] = useState(false)
  useEffect(() => {
    const update = () => setRoute(parseRoute(window.location.hash))
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  useEffect(() => { if (health.data) setUpdatedAt(new Date()) }, [health.data])
  useEffect(() => {
    document.title = `${navigation.find(item => item.page === route.page)?.label ?? 'Console'} · TestRank`
    document.getElementById('page-title')?.focus({ preventScroll: true })
  }, [route.page, route.runId, route.jobId])
  const refresh = () => setRevision(value => value + 1)
  const closeMenu = () => { dialog.current?.close(); setMenuOpen(false) }
  const nav = <nav aria-label="Navigation principale">{navigation.map(item => <a key={item.page} href={`#/${item.page}`} className={route.page === item.page ? 'nav-link active' : 'nav-link'} aria-current={route.page === item.page ? 'page' : undefined} onClick={closeMenu}><Icon name={item.icon} />{item.label}</a>)}</nav>
  const connection = <div className="connection-card"><span className={`connection-indicator ${health.data?.registryAvailable ? 'connected' : 'disconnected'}`} /><div><strong>{health.loading ? 'Connexion au registre…' : health.data?.registryAvailable ? 'Registre connecté' : 'Connexion indisponible'}</strong><span>Historique en lecture seule</span></div></div>
  return <div className="app-shell">
    <a className="skip-link" href="#main-content" onClick={event => { event.preventDefault(); document.getElementById('main-content')?.focus() }}>Accéder au contenu</a>
    <aside className="sidebar"><Brand />{nav}<div className="sidebar-bottom">{connection}</div></aside>
    <dialog ref={dialog} className="mobile-dialog" onClose={() => setMenuOpen(false)} onClick={event => { if (event.target === event.currentTarget) closeMenu() }}>
      <div className="mobile-dialog-content"><div className="mobile-brand"><Brand /><button className="icon-button" aria-label="Fermer la navigation" onClick={closeMenu}><Icon name="close" /></button></div>{nav}{connection}</div>
    </dialog>
    <div className="workspace"><header className="topbar"><div className="workspace-label"><button className="icon-button mobile-menu" aria-label="Ouvrir la navigation" aria-expanded={menuOpen} onClick={() => { dialog.current?.showModal(); setMenuOpen(true) }}><Icon name="menu" /></button><Icon name="terminal" /><span>Console locale</span><span className="topbar-divider" /><span className="read-only">{route.page === 'jobs' ? 'Lancements locaux' : route.page === 'profiles' ? 'Configuration locale' : 'Historique figé'}</span></div><div className="topbar-actions"><span className="updated-at">{updatedAt ? `Actualisé à ${updatedAt.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })}` : 'Connexion en cours'}</span><button className="button button-secondary refresh-button" onClick={refresh}>Actualiser</button></div></header>
      <main id="main-content" className="main-content" tabIndex={-1}>
        {route.page === 'overview' && <OverviewPage revision={revision} retry={refresh} />}
        {route.page === 'runs' && !route.runId && <RunsPage route={route} revision={revision} retry={refresh} />}
        {route.page === 'runs' && route.runId && <RunDetailPage key={route.runId} runId={route.runId} revision={revision} retry={refresh} />}
        {route.page === 'projects' && <ProjectsPage revision={revision} retry={refresh} />}
        {route.page === 'model' && <ModelPage revision={revision} retry={refresh} />}
        {route.page === 'jobs' && !route.jobId && <JobsPage revision={revision} retry={refresh} initialProfileId={route.profileId} />}
        {route.page === 'jobs' && route.jobId && <JobDetailPage key={route.jobId} jobId={route.jobId} revision={revision} retry={refresh} />}
        {route.page === 'profiles' && <ProfilesPage revision={revision} />}
      </main>
    </div>
  </div>
}
