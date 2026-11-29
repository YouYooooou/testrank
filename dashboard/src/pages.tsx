import { useEffect, useRef, useState } from 'react'
import type { Route } from './App'
import { request, useDebounced, useResource } from './api'
import { ActivityChart, EmptyState, ErrorState, Icon, Loading, Metric, PageHeading, Panel, RunsTable, Status } from './components'
import { date, duration, number, projectName, score } from './format'
import type { Model, Overview, Project, Ranking, RunDetail, RunPage } from './types'

interface PageProps { revision: number; retry: () => void }

export function OverviewPage({ revision, retry }: PageProps) {
  const overview = useResource<Overview>('/api/overview', revision)
  const model = useResource<Model>('/api/model', revision)
  const data = overview.data
  return <>
    <PageHeading title="Vue d’ensemble" description="Vos projets, leurs tests et les résultats du modèle dans un même espace." aside={<a className="button button-primary" href="#/jobs">Nouvelle exécution</a>} />
    {overview.loading && <div className="overview-loading"><div className="metric-skeletons" aria-hidden="true">{[1, 2, 3, 4].map(key => <div className="metric skeleton" key={key} />)}</div><Loading /></div>}
    {overview.error && <ErrorState message={overview.error} retry={retry} />}
    {data && <>
      <div className="metrics-grid">
        <Metric label="Exécutions" value={data.runCount} hint={`${number(data.completedRunCount)} avec rapports de tests`} icon="runs" />
        <Metric label="Cas de test rapportés" value={data.testCount} hint={`${number(data.skippedCount)} cas ignorés`} icon="check" tone="green" />
        <Metric label="Classes observées" value={data.classObservationCount} hint={`Sur ${number(data.projectCount)} projets`} icon="layers" tone="blue" />
        <Metric label="Exécutions en échec" value={data.failedRunCount} hint={`${number(data.failureCount + data.errorCount)} cas en échec ou erreur`} icon="warning" tone="amber" />
      </div>
      <div className="overview-middle">
        <Panel title="Activité des tests" description="Résultats par date de début d’exécution." className="chart-panel"><ActivityChart days={data.dailyActivity} /></Panel>
        <Panel title="Le modèle" action={<span className="pilot-badge">Pilote</span>} className="model-summary">
          {model.loading && <Loading label="Chargement du modèle…" />}
          {model.error && <p className="inline-error">{model.error}</p>}
          {model.data && <><div className="model-symbol"><Icon name="model" /></div><h3>Régression logistique</h3><p className="model-description">Un score relatif pour prioriser les classes de tests.</p><dl className="compact-stats"><div><dt>Lignes d’apprentissage</dt><dd>{number(model.data.trainingRows)}</dd></div><div><dt>Échecs dans l’apprentissage</dt><dd>{number(model.data.positiveTrainingRows)}</dd></div><div><dt>Variables du modèle</dt><dd>{number(model.data.featureCount)}</dd></div></dl><div className="model-note"><Icon name="file" /><p>La capacité de détection s’évalue sur les exécutions contenant des échecs.</p></div><a className="button button-secondary full-width" href="#/model">Consulter le modèle</a></>}
        </Panel>
      </div>
      {data.noReportRunCount > 0 && <div className="context-note"><Icon name="file" /><p><strong>{number(data.noReportRunCount)} exécutions sans rapport XML.</strong> Leur détail permet de consulter le code de sortie et les informations disponibles.</p><a href="#/runs?status=no_reports">Consulter</a></div>}
      <Panel title="Dernières exécutions" description="Ouvrez une exécution pour explorer les classes et leurs méthodes." action={<a className="text-link" href="#/runs">Toutes les exécutions</a>}>
        {data.recentRuns.length ? <RunsTable runs={data.recentRuns} /> : <EmptyState title="Le registre est encore vide" description="Les exécutions collectées apparaîtront ici." />}
      </Panel>
      <p className="data-footnote"><Icon name="file" />Source {data.source.registryName}. Les durées XML cumulent les temps rapportés par les méthodes.</p>
    </>}
  </>
}

const statuses = [
  ['all', 'Tous les statuts'], ['passed', 'Réussies'], ['failed', 'En échec'],
  ['no_reports', 'Sans rapport'], ['running', 'En cours'], ['aborted', 'Interrompues'],
]

export function RunsPage({ route, revision, retry }: PageProps & { route: Route }) {
  const [query, setQuery] = useState(route.query)
  const [project, setProject] = useState(route.project)
  const [status, setStatus] = useState(statuses.some(([value]) => value === route.status) ? route.status : 'all')
  const [page, setPage] = useState(route.pageIndex)
  const debouncedQuery = useDebounced(query)
  useEffect(() => {
    setQuery(route.query); setProject(route.project)
    setStatus(statuses.some(([value]) => value === route.status) ? route.status : 'all')
    setPage(route.pageIndex)
  }, [route.query, route.project, route.status, route.pageIndex])
  const params = new URLSearchParams({ page: String(page), size: '12' })
  if (project) params.set('project', project)
  if (status !== 'all') params.set('status', status)
  if (debouncedQuery.trim()) params.set('query', debouncedQuery.trim())
  const runs = useResource<RunPage>(`/api/runs?${params}`, revision)
  const projects = useResource<Project[]>('/api/projects', revision)
  useEffect(() => {
    const hash = new URLSearchParams()
    if (project) hash.set('project', project)
    if (status !== 'all') hash.set('status', status)
    if (debouncedQuery.trim()) hash.set('q', debouncedQuery.trim())
    if (page) hash.set('page', String(page))
    window.history.replaceState(null, '', `#/runs${hash.size ? `?${hash}` : ''}`)
  }, [project, status, debouncedQuery, page])
  const filtered = Boolean(query || project || status !== 'all')
  const clear = () => { setQuery(''); setProject(''); setStatus('all'); setPage(0) }
  const totalPages = runs.data ? Math.max(1, Math.ceil(runs.data.total / runs.data.size)) : 1
  return <>
    <PageHeading title="Exécutions" description="Retrouvez un commit, un projet ou un résultat dans l’historique figé." aside={<a className="button button-primary" href="#/jobs">Nouvelle exécution</a>} />
    <section className="panel runs-panel" aria-label="Liste des exécutions">
      <div className="filters"><label className="search-field"><Icon name="search" /><span className="sr-only">Rechercher une exécution</span><input type="search" placeholder="Rechercher un identifiant, un commit…" value={query} onChange={event => { setQuery(event.target.value); setPage(0) }} /></label><label className="select-field"><span className="sr-only">Filtrer par projet</span><select value={project} onChange={event => { setProject(event.target.value); setPage(0) }}><option value="">Tous les projets</option>{projects.data?.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><label className="select-field"><span className="sr-only">Filtrer par statut</span><select value={status} onChange={event => { setStatus(event.target.value); setPage(0) }}>{statuses.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label></div>
      {projects.error && <p className="filter-warning" role="status">Le filtre de projet est indisponible. {projects.error}</p>}
      <div aria-busy={runs.loading}>
        {runs.loading && <Loading label="Recherche des exécutions…" />}
        {runs.error && <ErrorState message={runs.error} retry={retry} />}
        {runs.data && (runs.data.items.length ? <><div className="results-count" role="status">{number(runs.data.total)} exécution{runs.data.total > 1 ? 's' : ''}{filtered && <button className="text-button" onClick={clear}>Effacer les filtres</button>}</div><RunsTable runs={runs.data.items} /><div className="pagination"><span>Page {number(runs.data.page + 1)} sur {number(totalPages)}</span><div><button className="button button-secondary" onClick={() => setPage(value => Math.max(0, value - 1))} disabled={page === 0}>Précédente</button><button className="button button-secondary" onClick={() => setPage(value => value + 1)} disabled={page + 1 >= totalPages}>Suivante</button></div></div></> : <EmptyState title={filtered ? 'Aucune exécution ne correspond' : 'Aucune exécution enregistrée'} description={filtered ? 'Essayez un autre projet, un autre statut ou une recherche plus courte.' : 'Les résultats collectés dans le registre apparaîtront ici.'} action={filtered && <button className="button button-secondary" onClick={clear}>Effacer les filtres</button>} />)}
      </div>
    </section>
    <p className="data-footnote"><Icon name="clock" />Les durées affichées sont les durées XML cumulées des méthodes.</p>
  </>
}

export function ProjectsPage({ revision, retry }: PageProps) {
  const projects = useResource<Project[]>('/api/projects', revision)
  return <>
    <PageHeading title="Projets" description="Les dépôts dont les résultats de tests sont présents dans le registre." />
    {projects.loading && <Loading label="Chargement des projets…" />}
    {projects.error && <ErrorState message={projects.error} retry={retry} />}
    {projects.data && (projects.data.length ? <div className="projects-grid">{projects.data.map((project, index) => <article key={project.id} className="panel project-card"><div className="project-card-heading"><span className={`project-avatar ${index % 2 ? 'avatar-blue' : ''}`}><Icon name="projects" /></span><div><h2>{project.name}</h2><p>{project.owner || project.id}</p></div><span className="section-tag">Java / Maven</span></div><div className="project-metrics"><div><strong>{number(project.runCount)}</strong><span>Exécutions</span></div><div><strong>{number(project.testCount)}</strong><span>Cas rapportés</span></div><div><strong>{number(project.classObservationCount)}</strong><span>Classes observées</span></div></div><div className="project-outcome"><span>Exécutions avec échec</span><strong>{number(project.failedRunCount)} / {number(project.runCount)}</strong></div><div className="project-progress" aria-hidden="true"><span style={{ width: `${project.runCount ? project.failedRunCount / project.runCount * 100 : 0}%` }} /></div><p className="project-case-failures">{number(project.failureCount)} échecs et {number(project.errorCount)} erreurs rapportés</p><div className="project-card-footer"><span><Icon name="clock" />{date(project.lastRunAt)}</span><a className="button button-secondary" href={`#/runs?project=${encodeURIComponent(project.id)}`}>Voir les exécutions</a></div></article>)}</div> : <EmptyState title="Aucun projet dans le registre" description="Un projet apparaît dès que des exécutions lui sont rattachées." />)}
  </>
}

export function ModelPage({ revision, retry }: PageProps) {
  const model = useResource<Model>('/api/model', revision)
  return <>
    <PageHeading title="Modèle" description="Les données d’apprentissage et les limites du modèle de classement chargé." />
    {model.loading && <Loading label="Chargement du modèle…" />}
    {model.error && <ErrorState message={model.error} retry={retry} />}
    {model.data && <>
      <div className="model-hero panel"><span className="model-symbol"><Icon name="model" /></span><div><span className="eyebrow">MODÈLE LOCAL</span><h2>Régression logistique</h2><p>Classement des classes de tests à partir de leur historique et du changement de code.</p></div><span className="pilot-badge">{model.data.status === 'pilot' ? 'Pilote' : model.data.status}</span></div>
      <div className="metrics-grid model-metrics"><Metric label="Lignes d’apprentissage" value={model.data.trainingRows} hint="Ensemble utilisé pour ajuster le modèle" icon="layers" /><Metric label="Échecs d’apprentissage" value={model.data.positiveTrainingRows} hint="Lignes avec un échec ou une erreur" icon="warning" tone="amber" /><Metric label="Variables" value={model.data.featureCount} hint="Historique et changement de code" icon="model" tone="blue" /></div>
      <Panel title="Répartition temporelle" description="Les résultats reçus sont répartis entre apprentissage, validation et test.">
        <div className="dataset-bars">{[
          ['Apprentissage', model.data.trainingRows, model.data.positiveTrainingRows],
          ['Validation', model.data.validationRows, model.data.validationPositiveRows],
          ['Test', model.data.testRows, model.data.testPositiveRows],
        ].map(([label, rows, positive]) => <div className="dataset-row" key={label}><strong>{label}</strong><div className="dataset-bar-track" aria-hidden="true"><span style={{ width: `${Number(rows) / Math.max(1, model.data!.trainingRows, model.data!.validationRows, model.data!.testRows) * 100}%` }} /></div><span>{number(Number(rows))} lignes</span><span className={Number(positive) ? 'text-warning' : 'muted'}>{number(Number(positive))} avec échec</span></div>)}</div>
      </Panel>
      <div className="model-bottom"><Panel title="Interpréter les scores"><p className="body-copy">Une valeur plus élevée donne une priorité plus forte à une classe dans le classement. Les scores du pilote expriment un risque relatif. Leur calibration en probabilités reste à évaluer.</p><p className="body-copy">Depuis le détail d’une exécution, le bouton « Recalculer le classement » rejoue une décision enregistrée avec le modèle chargé.</p></Panel><Panel title="Limites connues"><ul className="limitations">{model.data.limitations.map((limitation, index) => <li key={index}><span className="limitation-dot" />{limitation}</li>)}</ul></Panel></div>
      <Panel title="Empreinte du modèle" description="Le SHA-256 permet d’identifier précisément le fichier utilisé."><code className="digest-block">{model.data.sha256}</code></Panel>
    </>}
  </>
}

export function RunDetailPage({ runId, revision, retry }: PageProps & { runId: string }) {
  const run = useResource<RunDetail>(`/api/runs/${encodeURIComponent(runId)}`, revision)
  const [ranking, setRanking] = useState<Ranking | null>(null)
  const [rankingLoading, setRankingLoading] = useState(false)
  const [rankingError, setRankingError] = useState<string | null>(null)
  const controllerRef = useRef<AbortController | null>(null)
  useEffect(() => {
    setRanking(null); setRankingError(null); setRankingLoading(false)
    return () => controllerRef.current?.abort()
  }, [runId, revision])
  const recalculate = async () => {
    controllerRef.current?.abort()
    const controller = new AbortController()
    controllerRef.current = controller
    setRankingLoading(true); setRankingError(null); setRanking(null)
    try {
      const result = await request<Ranking>(`/api/runs/${encodeURIComponent(runId)}/ranking`, { method: 'POST', signal: controller.signal })
      if (!controller.signal.aborted && controllerRef.current === controller) setRanking(result)
    } catch (error) {
      if (!controller.signal.aborted && controllerRef.current === controller) setRankingError(error instanceof Error ? error.message : 'Le classement est indisponible.')
    } finally {
      if (!controller.signal.aborted && controllerRef.current === controller) setRankingLoading(false)
    }
  }
  const data = run.data
  return <>
    <a className="back-link" href="#/runs">Toutes les exécutions</a>
    <PageHeading title="Détail de l’exécution" description={data ? `${projectName(data.project)} · ${date(data.startedAt, true)}` : runId} aside={data && <Status value={data.status} />} />
    {run.loading && <Loading label="Chargement de l’exécution…" />}
    {run.error && <ErrorState message={run.error} retry={retry} />}
    {data && <>
      <section className="panel run-context" aria-label="Contexte de l’exécution"><div className="run-context-heading"><span className="context-icon"><Icon name="runs" /></span><div><span className="eyebrow">IDENTIFIANT DE L’EXÉCUTION</span><code>{data.id}</code></div></div><dl className="context-grid"><div><dt>Projet</dt><dd><a href={`#/runs?project=${encodeURIComponent(data.project)}`}>{projectName(data.project)}</a></dd></div><div><dt>Commit</dt><dd><code title={data.commitSha}>{data.commitSha.slice(0, 12)}</code></dd></div><div><dt>Début</dt><dd>{date(data.startedAt, true)}</dd></div><div><dt>Résultat reçu</dt><dd>{date(data.observedAvailableAt, true)}</dd></div><div><dt>Code de sortie</dt><dd>{data.exitCode ?? 'Non renseigné'}</dd></div><div><dt>Mode observé</dt><dd>{({ shadow: 'Observation', reorder: 'Réordonnancement', historical: 'Historique' })[data.mode]}</dd></div></dl></section>
      <div className="metrics-grid"><Metric label="Cas rapportés" value={data.testCount} hint={`${number(data.skipped)} ignorés`} icon="check" tone="green" /><Metric label="Classes observées" value={data.classCount} hint={`${number(data.reportCount)} rapports XML`} icon="layers" /><Metric label="Échecs" value={data.failures} hint={`${number(data.errors)} erreurs supplémentaires`} icon="warning" tone="amber" /><div className="metric"><div className="metric-top"><span>Durée XML cumulée</span><span className="metric-icon tint-blue"><Icon name="clock" /></span></div><strong className="duration-metric">{duration(data.durationSeconds)}</strong><p>Somme des durées rapportées</p></div></div>
      <Panel title="Classes de tests" description="Dépliez une classe pour consulter les résultats de ses méthodes." action={<span className="count-badge">{number(data.observations.length)} classes</span>}>
        {data.observations.length ? <div className="observations">{data.observations.map((observation, index) => <details className="observation" key={`${observation.classname}-${index}`}><summary><span className="disclosure-icon" aria-hidden="true">+</span><div className="observation-name"><strong>{observation.classname.split('.').pop()}</strong><code>{observation.classname}</code></div><span className="observation-count">{number(observation.testCount)} cas</span><span className="observation-duration">{duration(observation.durationSeconds)}</span><Status value={observation.status} /></summary><div className="table-scroll methods-table"><table><thead><tr><th>Méthode</th><th>Résultat</th><th className="numeric">Durée XML</th></tr></thead><tbody>{observation.testcases.map((testcase, methodIndex) => <tr key={`${testcase.name}-${methodIndex}`}><td><code>{testcase.name}</code></td><td><Status value={testcase.status} /></td><td className="numeric">{duration(testcase.durationSeconds)}</td></tr>)}</tbody></table></div></details>)}</div> : <EmptyState title="Aucun résultat de classe disponible" description="Cette exécution ne contient aucun rapport XML de méthode exploitable." />}
      </Panel>
      <Panel title="Rejeu du modèle" description="Recalculez le classement à partir de la décision préexécution enregistrée." action={<button className="button button-primary" disabled={!data.decisionAvailable || rankingLoading} onClick={recalculate}>{rankingLoading ? 'Calcul en cours…' : 'Recalculer le classement'}</button>}>
        {!data.decisionAvailable && <p className="ranking-explanation">Cette exécution ne possède pas de décision préexécution enregistrée.</p>}
        {data.decisionAvailable && !ranking && !rankingLoading && !rankingError && <p className="ranking-explanation">Le modèle utilise les variables conservées au moment de la décision. Les scores expriment un risque relatif dont la calibration en probabilités reste à évaluer.</p>}
        {rankingLoading && <Loading label="Recalcul du classement…" />}
        {rankingError && <div className="ranking-error" role="alert"><Icon name="warning" /><p>{rankingError}</p></div>}
        {ranking && <div className="ranking-result"><div className="replay-notice"><span className="pilot-badge">Rejeu calculé après coup</span><span>{date(ranking.calculatedAt, true)}</span></div><p className="ranking-explanation">Une valeur plus élevée donne une priorité plus forte dans ce rejeu. Les scores expriment un risque relatif dont la calibration en probabilités reste à évaluer.</p><div className="table-scroll"><table className="ranking-table"><thead><tr><th>Rang</th><th>Classe</th><th className="numeric">Score relatif</th></tr></thead><tbody>{ranking.order.map((classname, index) => {
          const value = ranking.scores.find(item => item.classname === classname)?.score
          const maximum = Math.max(...ranking.scores.map(item => item.score), 0.000001)
          return <tr key={classname}><td><span className="ranking-position">{index + 1}</span></td><td><code>{classname}</code></td><td className="numeric"><div className="score-cell"><span className="score-track" aria-hidden="true"><i style={{ width: `${(value ?? 0) / maximum * 100}%` }} /></span><strong>{value === undefined ? 'Indisponible' : score(value)}</strong></div></td></tr>
        })}</tbody></table></div><dl className="ranking-provenance"><div><dt>Modèle SHA-256</dt><dd><code>{ranking.modelSha256}</code></dd></div><div><dt>Décision SHA-256</dt><dd><code>{ranking.decisionSha256}</code></dd></div></dl></div>}
      </Panel>
      <details className="technical-details panel"><summary>Consulter la provenance de l’exécution</summary><dl><div><dt>Dépôt local</dt><dd><code>{data.repository}</code></dd></div><div><dt>Décision enregistrée</dt><dd>{date(data.decisionRecordedAt, true)}</dd></div><div><dt>Décision SHA-256</dt><dd><code>{data.decisionSha256 ?? 'Non renseignée'}</code></dd></div><div><dt>Classes candidates</dt><dd>{data.candidateClasses.length ? data.candidateClasses.map(classname => <code className="candidate-line" key={classname}>{classname}</code>) : 'Non renseignées'}</dd></div></dl></details>
    </>}
  </>
}
