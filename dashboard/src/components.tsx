import { useId, useState, type ReactNode } from 'react'
import { date, duration, number, projectName } from './format'
import type { ActivityDay, RunSummary } from './types'

export type IconName = 'overview' | 'runs' | 'projects' | 'model' | 'layers' | 'search' | 'check' | 'close' | 'menu' | 'clock' | 'warning' | 'activity' | 'file' | 'terminal'
const paths: Record<IconName, ReactNode> = {
  overview: <><rect x="3" y="3" width="7" height="7" rx="1.5" /><rect x="14" y="3" width="7" height="7" rx="1.5" /><rect x="3" y="14" width="7" height="7" rx="1.5" /><rect x="14" y="14" width="7" height="7" rx="1.5" /></>,
  runs: <><path d="M5 4h14v16H5zM9 8h6M9 12h6M9 16h3" /><path d="M3 7h2M3 12h2M3 17h2" /></>,
  projects: <><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v10H3z" /><path d="M3 10h18" /></>,
  model: <><rect x="6" y="6" width="12" height="12" rx="3" /><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4M10 10h4v4h-4z" /></>,
  layers: <><path d="m3 7 9-4 9 4-9 4zM3 12l9 4 9-4M3 17l9 4 9-4" /></>,
  search: <><circle cx="10.5" cy="10.5" r="6.5" /><path d="m16 16 5 5" /></>,
  check: <path d="m5 12 4 4L19 6" />,
  close: <path d="m6 6 12 12M18 6 6 18" />,
  menu: <path d="M4 6h16M4 12h16M4 18h16" />,
  clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
  warning: <><path d="M12 3 2 21h20zM12 9v5" /><circle cx="12" cy="17.5" r=".5" /></>,
  activity: <path d="M2 13h5l3-8 4 14 3-6h5" />,
  file: <><path d="M6 3h8l4 4v14H6zM14 3v5h4M9 12h6M9 16h6" /></>,
  terminal: <><rect x="2" y="4" width="20" height="16" rx="3" /><path d="m6 9 3 3-3 3M12 15h5" /></>,
}

export function Icon({ name, className = '' }: { name: IconName; className?: string }) {
  return <svg className={`icon ${className}`} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>
}

const labels: Record<string, string> = {
  passed: 'Réussie', failed: 'Échec', no_reports: 'Sans rapport', running: 'En cours', aborted: 'Interrompue',
  no_failure_reported: 'Réussi', failure: 'Échec', error: 'Erreur', skipped: 'Ignoré',
}
export function Status({ value }: { value: string }) {
  const tone = ['passed', 'no_failure_reported'].includes(value) ? 'success' : ['failed', 'failure', 'error'].includes(value) ? 'danger' : value === 'no_reports' ? 'warning' : 'neutral'
  return <span className={`status status-${tone}`}><span className="status-dot" />{labels[value] ?? value}</span>
}

export function PageHeading({ title, description, aside }: { title: string; description: string; aside?: ReactNode }) {
  return <div className="page-heading"><div><h1 id="page-title" tabIndex={-1}>{title}</h1><p>{description}</p></div>{aside}</div>
}
export function Panel({ title, description, action, children, className = '' }: { title: string; description?: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return <section className={`panel ${className}`}><div className="panel-heading"><div><h2>{title}</h2>{description && <p>{description}</p>}</div>{action}</div>{children}</section>
}
export function Loading({ label = 'Chargement des données…' }: { label?: string }) {
  return <div className="loading-state" role="status"><span className="spinner" />{label}</div>
}
export function ErrorState({ message, retry }: { message: string; retry?: () => void }) {
  return <div className="error-state" role="alert"><Icon name="warning" /><div><strong>Les données sont indisponibles</strong><p>{message}</p>{retry && <button className="button button-secondary" onClick={retry}>Réessayer</button>}</div></div>
}
export function EmptyState({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="empty-state"><span className="empty-icon"><Icon name="runs" /></span><h3>{title}</h3><p>{description}</p>{action}</div>
}
export function Metric({ label, value, hint, icon, tone = 'indigo' }: { label: string; value: number; hint: string; icon: IconName; tone?: string }) {
  return <div className="metric"><div className="metric-top"><span>{label}</span><span className={`metric-icon tint-${tone}`}><Icon name={icon} /></span></div><strong>{number(value)}</strong><p>{hint}</p></div>
}

export function RunsTable({ runs }: { runs: RunSummary[] }) {
  return <div className="table-scroll"><table className="runs-table"><thead><tr><th>Exécution</th><th>Projet</th><th>Statut</th><th className="numeric">Cas</th><th className="numeric">Échecs / erreurs</th><th className="numeric">Durée XML</th></tr></thead><tbody>
    {runs.map(run => <tr key={run.id}>
      <td><a className="run-link" href={`#/runs/${encodeURIComponent(run.id)}`} title={run.id}>{run.id}</a><span className="table-subtext">{date(run.startedAt, true)}</span></td>
      <td><span className="project-inline"><span className="project-dot" />{projectName(run.project)}</span><code className="commit-code" title={run.commitSha}>{run.commitSha.slice(0, 7)}</code></td>
      <td><Status value={run.status} /></td><td className="numeric">{number(run.testCount)}</td>
      <td className={`numeric ${run.failures + run.errors ? 'text-danger' : 'muted'}`}>{number(run.failures)} / {number(run.errors)}</td>
      <td className="numeric muted">{duration(run.durationSeconds)}</td>
    </tr>)}
  </tbody></table></div>
}

export function ActivityChart({ days }: { days: ActivityDay[] }) {
  const id = useId()
  const [active, setActive] = useState<number | null>(null)
  if (!days.length) return <EmptyState title="Aucune activité enregistrée" description="Les dates et les résultats des exécutions apparaîtront ici." />
  const width = 800, height = 240, left = 36, right = 20, top = 20, bottom = 38
  const maximum = Math.max(1, ...days.map(day => Math.max(day.runs, day.failures + day.errors)))
  const ceiling = maximum <= 4 ? maximum : Math.ceil(maximum / 4) * 4
  const innerWidth = width - left - right, innerHeight = height - top - bottom
  const x = (index: number) => days.length === 1 ? left + innerWidth / 2 : left + index * innerWidth / (days.length - 1)
  const y = (value: number) => top + innerHeight * (1 - value / ceiling)
  const points = days.map((day, index) => `${x(index)},${y(day.runs)}`).join(' ')
  const area = `${x(0)},${y(0)} ${points} ${x(days.length - 1)},${y(0)}`
  const selected = active === null ? null : days[active]
  return <div className="activity-chart">
    <div className="chart-legend"><span><i className="legend-dot legend-indigo" />Exécutions</span><span><i className="legend-dot legend-amber" />Cas en échec ou erreur</span></div>
    <div className="chart-reading" aria-live="polite">{selected ? `${date(selected.date)} · ${number(selected.runs)} exécutions · ${number(selected.failures + selected.errors)} cas en échec ou erreur` : 'Consultez une date pour afficher ses résultats.'}</div>
    <div className="chart-viewport"><svg viewBox={`0 0 ${width} ${height}`} role="img" aria-labelledby={`${id}-title ${id}-description`} onMouseLeave={() => setActive(null)}>
      <title id={`${id}-title`}>Activité quotidienne des tests</title><desc id={`${id}-description`}>Exécutions et cas en échec ou erreur, agrégés par date de début. Les valeurs sont aussi accessibles dans le tableau sous le graphique.</desc>
      <defs><linearGradient id={`${id}-gradient`} x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#5b5bd6" stopOpacity=".16" /><stop offset="100%" stopColor="#5b5bd6" stopOpacity=".015" /></linearGradient></defs>
      {[0, 1, 2, 3, 4].map(tick => <g key={tick}><line x1={left} x2={width - right} y1={y(ceiling * tick / 4)} y2={y(ceiling * tick / 4)} stroke="#e8edf5" /><text x={left - 12} y={y(ceiling * tick / 4) + 5} textAnchor="end" fill="#68758b" fontSize="19">{number(ceiling * tick / 4)}</text></g>)}
      <polygon points={area} fill={`url(#${id}-gradient)`} /><polyline points={points} stroke="#5856d6" fill="none" strokeWidth="3" strokeLinejoin="round" />
      {days.map((day, index) => <g key={day.date}>
        {day.failures + day.errors > 0 && <rect x={x(index) - 5} y={y(day.failures + day.errors)} width="10" height={y(0) - y(day.failures + day.errors)} rx="3" fill="#d49c37" opacity=".9" />}
        <circle cx={x(index)} cy={y(day.runs)} r={active === index ? 6 : 4} fill="white" stroke="#5856d6" strokeWidth="2.5" />
        {(days.length <= 7 || index % Math.ceil(days.length / 6) === 0 || index === days.length - 1) && <text x={x(index)} y={height - 10} textAnchor="middle" fill="#68758b" fontSize="19">{new Date(`${day.date}T12:00:00`).toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' })}</text>}
        <rect x={x(index) - Math.min(30, innerWidth / Math.max(1, days.length) / 2)} y={top} width={Math.min(60, innerWidth / Math.max(1, days.length))} height={innerHeight} fill="transparent" tabIndex={0} role="img" aria-label={`${date(day.date)}, ${day.runs} exécutions, ${day.failures + day.errors} cas en échec ou erreur`} onFocus={() => setActive(index)} onBlur={() => setActive(null)} onPointerEnter={() => setActive(index)} />
      </g>)}
    </svg></div>
    <details className="chart-values"><summary>Afficher les valeurs du graphique</summary><div className="table-scroll"><table><thead><tr><th>Date</th><th>Exécutions</th><th>Cas en échec ou erreur</th></tr></thead><tbody>{days.map(day => <tr key={day.date}><td>{date(day.date)}</td><td>{day.runs}</td><td>{day.failures + day.errors}</td></tr>)}</tbody></table></div></details>
  </div>
}
