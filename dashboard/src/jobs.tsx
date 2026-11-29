import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ApiError, request, useResource } from './api'
import { EmptyState, ErrorState, Icon, Loading, Metric, PageHeading, Panel, Status } from './components'
import { date, duration, number, projectName, score } from './format'
import type { ExecutionProfile, Job, JobStatus, Observation, PreExecutionRanking } from './types'
import { usePolling } from './usePolling'

interface PageProps { revision: number; retry: () => void }

const activeStatuses = new Set<JobStatus>(['queued', 'running', 'cancelling'])
export const isJobActive = (job: Job) => activeStatuses.has(job.status)
const hasActiveJobs = (jobs: Job[]) => jobs.some(isJobActive)
const jobLabels: Record<JobStatus, string> = {
  queued: 'En attente', running: 'Maven en cours', cancelling: 'Annulation en cours',
  succeeded: 'Tests réussis', tests_failed: 'Échec de tests', failed: 'Lancement en échec',
  cancelled: 'Annulée', interrupted: 'Interrompue',
}

function JobStatusBadge({ status }: { status: JobStatus }) {
  const tone = status === 'succeeded' ? 'success'
    : ['tests_failed', 'failed', 'interrupted'].includes(status) ? 'danger'
      : status === 'cancelling' ? 'warning' : 'neutral'
  return <span className={`status status-${tone}`}><span className="status-dot" />{jobLabels[status]}</span>
}

function ProfileGuide() {
  return <details className="profile-guide">
    <summary>Comment préparer un profil ?</summary>
    <p>Un profil associe un dépôt local, un environnement Java, Maven et une liste de classes de tests.</p>
    <p>La page de configuration permet d’ajouter un profil, de vérifier ses chemins puis de l’enregistrer.</p>
    <a className="button button-secondary" href="#/profiles">Configurer un projet</a>
  </details>
}

export function JobsPage({ revision, retry, initialProfileId = '' }: PageProps & { initialProfileId?: string }) {
  const profiles = useResource<ExecutionProfile[]>('/api/execution-profiles', revision)
  const jobs = usePolling<Job[]>('/api/jobs', revision, hasActiveJobs)
  const [selectedId, setSelectedId] = useState(initialProfileId)
  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const submission = useRef<AbortController | null>(null)
  const submissionLocked = useRef(false)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false; submission.current?.abort() }
  }, [])
  useEffect(() => { if (initialProfileId) setSelectedId(initialProfileId) }, [initialProfileId])
  useEffect(() => {
    if (profiles.data && !profiles.data.some(profile => profile.id === selectedId)) {
      setSelectedId(profiles.data.find(profile => profile.available)?.id ?? '')
    }
  }, [profiles.data, selectedId])

  const selected = profiles.data?.find(profile => profile.id === selectedId)
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (submissionLocked.current || !selected?.available) return
    submissionLocked.current = true
    const controller = new AbortController()
    submission.current = controller
    setSubmitting(true)
    setSubmitError(null)
    let accepted = false
    try {
      const job = await request<Job>('/api/jobs', {
        method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ profileId: selected.id }), signal: controller.signal,
      })
      if (mounted.current && !controller.signal.aborted) {
        accepted = true
        window.location.hash = `/jobs/${encodeURIComponent(job.id)}`
      }
    } catch (error) {
      if (mounted.current && !controller.signal.aborted) {
        setSubmitError(error instanceof Error ? error.message : 'Le lancement est indisponible.')
        if (error instanceof ApiError && error.status === 409) jobs.refresh()
      }
    } finally {
      if (!accepted) {
        submissionLocked.current = false
        if (mounted.current && !controller.signal.aborted) setSubmitting(false)
      }
    }
  }

  return <>
    <PageHeading title="Lancer des tests" description="Choisissez un profil configuré pour lancer Maven et suivre ses résultats en direct." />
    <div className="jobs-source-note"><Icon name="terminal" /><p>Les lancements locaux disposent de leur propre journal et de leurs résultats dans cet espace.</p><span className="section-tag">Mode observation</span></div>
    <Panel title="Nouvelle exécution" description="Le profil définit le projet et les classes de tests qui seront exécutées.">
      {profiles.loading && <Loading label="Chargement des profils d’exécution…" />}
      {profiles.error && <ErrorState message={profiles.error} retry={retry} />}
      {profiles.data && !profiles.data.length && <><EmptyState title="Aucun profil d’exécution configuré" description="Ajoutez un profil à la configuration du serveur pour proposer un lancement depuis la console." /><ProfileGuide /></>}
      {profiles.data && profiles.data.length > 0 && <form className="launch-form" aria-label="Lancer un profil de tests" onSubmit={event => { void submit(event) }}>
        <fieldset className="profile-options" disabled={submitting}>
          <legend className="sr-only">Choisir un profil d’exécution</legend>
          {profiles.data.map(profile => <label key={profile.id} className={`profile-option ${profile.id === selectedId ? 'selected' : ''} ${!profile.available ? 'unavailable' : ''}`}>
            <input type="radio" name="execution-profile" value={profile.id} checked={profile.id === selectedId} disabled={!profile.available} onChange={() => { setSelectedId(profile.id); setSubmitError(null) }} />
            <span className="profile-content">
              <span className="profile-heading"><strong>{profile.label}</strong><span className="count-badge">{number(profile.classes.length)} classes</span></span>
              <span className="profile-description">{profile.description}</span>
              <span className="profile-project"><Icon name="projects" />{projectName(profile.project)}</span>
              {!profile.available && <span className="profile-unavailable">{profile.unavailableReason || 'Ce profil est actuellement indisponible.'}</span>}
            </span>
          </label>)}
        </fieldset>
        {selected && <details className="profile-configuration">
          <summary>Consulter les classes et la configuration du profil</summary>
          <dl><div><dt>Projet</dt><dd>{selected.project}</dd></div><div><dt>Dépôt configuré</dt><dd><code>{selected.repository}</code></dd></div><div><dt>Environnement Java</dt><dd><code>{selected.javaHome}</code></dd></div><div><dt>Résolution Maven</dt><dd>{selected.offline ? 'Depuis le cache local' : 'Téléchargement des dépendances autorisé'}</dd></div></dl>
          <ul>{selected.classes.map(classname => <li key={classname}><code>{classname}</code></li>)}</ul>
        </details>}
        {submitError && <div className="job-action-error" role="alert"><Icon name="warning" /><p>{submitError}</p></div>}
        <div className="launch-footer"><p>Le classement est enregistré avant les tests. Surefire conserve son ordre habituel.</p><button className="button button-primary" type="submit" disabled={!selected?.available || submitting}>{submitting ? 'Lancement en cours…' : 'Lancer les tests'}</button></div>
      </form>}
    </Panel>
    <Panel title="Lancements locaux" description="Suivez les lancements en cours et retrouvez leurs résultats.">
      {jobs.loading && <Loading label="Chargement des lancements…" />}
      {jobs.error && <ErrorState message={jobs.error} retry={jobs.refresh} />}
      {jobs.data && (jobs.data.length ? <div className="table-scroll"><table className="jobs-table"><thead><tr><th>Profil et projet</th><th>État</th><th>Créée le</th><th className="numeric">Cas rapportés</th><th>Suivi</th></tr></thead><tbody>{jobs.data.map(job => <tr key={job.id}><td><strong className="job-profile-label">{job.profileLabel}</strong><span className="table-subtext">{projectName(job.project)}</span></td><td><JobStatusBadge status={job.status} /></td><td>{date(job.createdAt, true)}</td><td className="numeric">{job.counts ? number(job.counts.tests) : 'En attente'}</td><td><a className="job-open-link" href={`#/jobs/${encodeURIComponent(job.id)}`}>Consulter</a></td></tr>)}</tbody></table></div> : <EmptyState title="Aucun lancement local pour le moment" description="Choisissez un profil ci-dessus pour démarrer votre première exécution." />)}
    </Panel>
  </>
}

function JobObservations({ observations }: { observations: Observation[] }) {
  return <Panel title="Résultats des classes" description="Dépliez une classe pour consulter les méthodes réellement rapportées." action={<span className="count-badge">{number(observations.length)} classes</span>}>
    {observations.length ? <div className="observations">{observations.map((observation, index) => <details className="observation" key={`${observation.classname}-${index}`}>
      <summary><span className="disclosure-icon" aria-hidden="true">+</span><div className="observation-name"><strong>{observation.classname.split('.').pop()}</strong><code>{observation.classname}</code></div><span className="observation-count">{number(observation.testCount)} cas</span><span className="observation-duration">{duration(observation.durationSeconds)}</span><Status value={observation.status} /></summary>
      <div className="table-scroll methods-table"><table><thead><tr><th>Méthode</th><th>Résultat</th><th className="numeric">Durée XML</th></tr></thead><tbody>{observation.testcases.map((testcase, methodIndex) => <tr key={`${testcase.name}-${methodIndex}`}><td><code>{testcase.name}</code></td><td><Status value={testcase.status} /></td><td className="numeric">{duration(testcase.durationSeconds)}</td></tr>)}</tbody></table></div>
    </details>)}</div> : <EmptyState title="Aucun résultat de méthode disponible" description="Le journal et le message du lancement indiquent les informations reçues." />}
  </Panel>
}

function RecordedRanking({ ranking, processStartedAt }: { ranking: PreExecutionRanking | null; processStartedAt: string | null }) {
  return <Panel title="Classement enregistré avant les tests" description="Scores conservés au lancement, en mode observation.">
    {!ranking || ranking.status !== 'ranked' ? <p className="ranking-explanation">Le classement était indisponible lors du lancement. Le journal conserve les informations reçues par le superviseur.</p> : <>
      <div className="preexecution-notice"><span className="status status-success"><Icon name="check" />Décision préexécution</span><span>Enregistré le {date(ranking.recordedAt, true)}</span></div>
      <p className="ranking-explanation">Les scores expriment un risque relatif. Leurs probabilités restent à calibrer. Surefire utilise son ordre habituel pour cette exécution.</p>
      <div className="table-scroll"><table className="ranking-table"><thead><tr><th>Priorité proposée</th><th>Classe</th><th className="numeric">Score relatif</th></tr></thead><tbody>{ranking.order.map((classname, index) => {
        const value = ranking.scores.find(item => item.classname === classname)?.score
        return <tr key={classname}><td><span className="ranking-position">{index + 1}</span></td><td><code>{classname}</code></td><td className="numeric"><strong>{value === undefined ? 'Indisponible' : score(value)}</strong></td></tr>
      })}</tbody></table></div>
      <dl className="ranking-provenance"><div><dt>Processus de tests démarré</dt><dd>{date(processStartedAt, true)}</dd></div><div><dt>Décision SHA-256</dt><dd><code>{ranking.decisionSha256}</code></dd></div><div><dt>Modèle SHA-256</dt><dd><code>{ranking.modelSha256}</code></dd></div></dl>
    </>}
  </Panel>
}

export function JobDetailPage({ jobId, revision }: PageProps & { jobId: string }) {
  const job = usePolling<Job>(`/api/jobs/${encodeURIComponent(jobId)}`, revision, isJobActive)
  const [cancelError, setCancelError] = useState<string | null>(null)
  const [cancelling, setCancelling] = useState(false)
  const cancelLocked = useRef(false)
  const cancelController = useRef<AbortController | null>(null)
  const mounted = useRef(true)
  const log = useRef<HTMLPreElement>(null)
  const [followLog, setFollowLog] = useState(true)
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false; cancelController.current?.abort() }
  }, [])
  useEffect(() => {
    if (followLog && log.current) log.current.scrollTop = log.current.scrollHeight
  }, [job.data?.logText, followLog])

  const cancel = async () => {
    if (cancelLocked.current || !job.data || !['queued', 'running'].includes(job.data.status)) return
    cancelLocked.current = true
    job.pause()
    const controller = new AbortController()
    cancelController.current = controller
    setCancelling(true)
    setCancelError(null)
    try {
      const updated = await request<Job>(`/api/jobs/${encodeURIComponent(jobId)}/cancel`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: '{}', signal: controller.signal,
      })
      if (mounted.current && !controller.signal.aborted) job.replace(updated)
    } catch (error) {
      if (mounted.current && !controller.signal.aborted) {
        setCancelError(error instanceof Error ? error.message : 'La demande d’annulation a échoué.')
        job.refresh()
      }
    } finally {
      cancelLocked.current = false
      if (mounted.current && !controller.signal.aborted) setCancelling(false)
    }
  }

  const data = job.data
  const counts = data?.result?.counts ?? data?.counts
  const active = data ? isJobActive(data) : false
  return <>
    <a className="back-link" href="#/jobs">Tous les lancements locaux</a>
    <PageHeading title="Suivi de l’exécution" description={data ? `${data.profileLabel} · ${projectName(data.project)}` : 'Chargement du lancement local.'} aside={data && <JobStatusBadge status={data.status} />} />
    {job.loading && <Loading label="Chargement du suivi…" />}
    {job.error && <ErrorState message={job.error} retry={job.refresh} />}
    {data && <>
      <section className={`panel job-state job-state-${data.status}`} aria-label="État du lancement">
        <span className="job-state-icon"><Icon name={data.status === 'succeeded' ? 'check' : ['failed', 'tests_failed', 'interrupted'].includes(data.status) ? 'warning' : 'activity'} /></span>
        <div><h2 aria-live="polite">{jobLabels[data.status]}</h2><p>{data.message || (active ? 'Le superviseur suit le processus Maven et conserve son journal.' : 'Le suivi et les résultats disponibles sont conservés ci-dessous.')}</p><code>{data.id}</code></div>
        {active && <button className="button button-secondary cancel-button" disabled={cancelling || data.status === 'cancelling' || data.cancelRequested} onClick={() => { void cancel() }}>{cancelling || data.status === 'cancelling' || data.cancelRequested ? 'Annulation en cours…' : 'Annuler l’exécution'}</button>}
        {!active && <a className="button button-secondary" href="#/jobs">Nouvelle exécution</a>}
      </section>
      {cancelError && <div className="job-action-error" role="alert"><Icon name="warning" /><p>{cancelError}</p></div>}
      {(data.manualCleanupRequired || data.result?.manualCleanupRequired) && <div className="job-manual-cleanup" role="alert"><Icon name="warning" /><div><strong>Vérification du processus nécessaire</strong><p>L’arrêt complet du processus demande une vérification sur la machine. Consultez le message et les dernières lignes du journal.</p></div></div>}
      <dl className="panel job-timestamps"><div><dt>Créée le</dt><dd>{date(data.createdAt, true)}</dd></div><div><dt>Démarrée le</dt><dd>{data.startedAt ? date(data.startedAt, true) : active ? 'En attente' : 'Non démarrée'}</dd></div><div><dt>Terminée le</dt><dd>{data.finishedAt ? date(data.finishedAt, true) : active ? 'En cours' : 'Non renseignée'}</dd></div><div><dt>Code de sortie</dt><dd>{data.exitCode ?? (active ? 'En attente' : 'Non renseigné')}</dd></div></dl>
      <Panel title="Journal Maven" description="Dernières lignes reçues du processus supervisé." className="job-log-panel" action={<span className={`job-live-label ${active ? 'live' : ''}`}><span />{active ? 'Suivi automatique' : 'Journal disponible'}</span>}>
        <div className="job-log-controls"><label><input type="checkbox" checked={followLog} onChange={event => setFollowLog(event.target.checked)} />Suivre les nouvelles lignes</label>{active && <span>Actualisation toutes les 2 secondes</span>}</div>
        <pre ref={log} className="job-log" tabIndex={0} aria-label="Journal Maven de l’exécution">{data.logText || 'En attente des premières lignes du journal…'}</pre>
      </Panel>
      {counts && <div className="metrics-grid"><Metric label="Cas rapportés" value={counts.tests} hint={`${number(counts.skipped)} cas ignorés`} icon="check" tone="green" /><Metric label="Classes observées" value={counts.observations} hint="Observations dans les rapports XML" icon="layers" /><Metric label="Échecs" value={counts.failures} hint="Assertions de tests en échec" icon="warning" tone="amber" /><Metric label="Erreurs" value={counts.errors} hint="Erreurs rapportées par les méthodes" icon="file" tone="blue" /></div>}
      {data.result && <><JobObservations observations={data.result.observations} /><RecordedRanking ranking={data.result.ranking} processStartedAt={data.result.processStartedAt} /></>}
      {data.runId && <p className="data-footnote"><Icon name="file" />Capture locale <code>{data.runId}</code>. Les résultats de ce lancement sont conservés dans cet espace.</p>}
    </>}
  </>
}
