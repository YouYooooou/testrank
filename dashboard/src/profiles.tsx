import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { ApiError, request } from './api'
import { EmptyState, ErrorState, Icon, Loading, PageHeading, Panel } from './components'
import { date, number } from './format'
import type { ManagedProfile, ProfileConfiguration, ProfileInput, ProfileValidation } from './types'

type Draft = Omit<ProfileInput, 'classes'> & { classesText: string }
interface VerifiedDraft { report: ProfileValidation; signature: string; revision: string }
const jsonHeaders = { 'Content-Type': 'application/json', Accept: 'application/json' }

function blankDraft(): Draft {
  return { id: '', label: '', description: '', project: '', repository: '', javaHome: '', maven: '', classesText: '', offline: true }
}
function fromProfile(profile: ProfileInput): Draft {
  const { classes, ...fields } = profile
  return { ...fields, classesText: classes.join('\n') }
}
function asInput(draft: Draft): ProfileInput {
  return {
    id: draft.id.trim(), label: draft.label.trim(), description: draft.description.trim(),
    project: draft.project.trim(), repository: draft.repository.trim(), javaHome: draft.javaHome.trim(),
    maven: draft.maven.trim(), classes: draft.classesText.split(/\r?\n/).map(value => value.trim()).filter(Boolean),
    offline: draft.offline,
  }
}

export function ProfilesPage({ revision }: { revision: number }) {
  const [configuration, setConfiguration] = useState<ProfileConfiguration | null>(null)
  const configurationRef = useRef<ProfileConfiguration | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [draft, setDraft] = useState<Draft>(blankDraft)
  const draftRef = useRef(draft)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editorVersion, setEditorVersion] = useState(0)
  const [verified, setVerified] = useState<VerifiedDraft | null>(null)
  const [checking, setChecking] = useState(false)
  const [operation, setOperation] = useState<'save' | 'delete' | null>(null)
  const operationRef = useRef<'save' | 'delete' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [saved, setSaved] = useState<ManagedProfile | null>(null)
  const [deletedLabel, setDeletedLabel] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<ManagedProfile | null>(null)
  const [deleteRevision, setDeleteRevision] = useState<string | null>(null)
  const form = useRef<HTMLFormElement>(null)
  const deleteCancel = useRef<HTMLButtonElement>(null)
  const deleteTrigger = useRef<HTMLButtonElement | null>(null)
  const mounted = useRef(false)
  const listController = useRef<AbortController | null>(null)
  const validationController = useRef<AbortController | null>(null)
  const writeController = useRef<AbortController | null>(null)
  const listGeneration = useRef(0)
  const draftGeneration = useRef(0)

  const invalidateValidation = useCallback(() => {
    draftGeneration.current += 1
    validationController.current?.abort()
    validationController.current = null
    setVerified(null)
    setChecking(false)
  }, [])

  const loadConfiguration = useCallback(async () => {
    listController.current?.abort()
    const controller = new AbortController()
    const token = ++listGeneration.current
    listController.current = controller
    setLoading(true)
    setLoadError(null)
    try {
      const value = await request<ProfileConfiguration>('/api/execution-profile-configuration', { signal: controller.signal })
      if (!mounted.current || controller.signal.aborted || token !== listGeneration.current) return
      configurationRef.current = value
      setConfiguration(value)
    } catch (problem) {
      if (mounted.current && !controller.signal.aborted && token === listGeneration.current) {
        setLoadError(problem instanceof Error ? problem.message : 'La configuration est indisponible.')
      }
    } finally {
      if (mounted.current && !controller.signal.aborted && token === listGeneration.current) setLoading(false)
    }
  }, [])

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      listGeneration.current += 1
      draftGeneration.current += 1
      listController.current?.abort()
      validationController.current?.abort()
      writeController.current?.abort()
    }
  }, [])
  useEffect(() => { void loadConfiguration() }, [loadConfiguration, revision])
  useEffect(() => {
    if (verified && verified.revision !== configuration?.revision) {
      invalidateValidation()
      setNotice('La configuration a été actualisée. Vérifiez de nouveau votre saisie avant de l’enregistrer.')
    }
  }, [configuration?.revision, verified, invalidateValidation])
  useEffect(() => { if (deleteTarget) deleteCancel.current?.focus() }, [deleteTarget])
  useEffect(() => {
    if (deleteTarget && deleteRevision && configuration && configuration.revision !== deleteRevision && !operation) {
      setDeleteTarget(null)
      setDeleteRevision(null)
      setNotice('La configuration a été actualisée. Rouvrez la confirmation de suppression depuis la liste à jour.')
      deleteTrigger.current?.focus()
    }
  }, [configuration, deleteTarget, deleteRevision, operation])
  useEffect(() => {
    if (editorVersion) form.current?.querySelector<HTMLInputElement>(editingId ? '[name="label"]' : '[name="id"]')?.focus()
  }, [editorVersion, editingId])

  const update = <K extends keyof Draft>(field: K, value: Draft[K]) => {
    invalidateValidation()
    const next = { ...draftRef.current, [field]: value }
    draftRef.current = next
    setDraft(next)
    setError(null)
    setNotice(null)
    setSaved(null)
    setDeletedLabel(null)
  }

  const setEditor = (profile: ProfileInput | null, id: string | null) => {
    invalidateValidation()
    const next = profile ? fromProfile(profile) : blankDraft()
    draftRef.current = next
    setDraft(next)
    setEditingId(id)
    setEditorVersion(value => value + 1)
  }
  const openEditor = (profile: ManagedProfile | null, copy = false) => {
    if (operationRef.current) return
    setEditor(profile && copy ? { ...profile, id: '' } : profile, copy ? null : profile?.id ?? null)
    setError(null); setNotice(null); setSaved(null); setDeletedLabel(null); setDeleteTarget(null); setDeleteRevision(null)
  }
  const closeDeleteConfirmation = () => {
    setDeleteTarget(null)
    setDeleteRevision(null)
    deleteTrigger.current?.focus()
  }

  const verify = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (operationRef.current || validationController.current || !configurationRef.current || !form.current?.reportValidity()) return
    const profile = asInput(draftRef.current)
    const signature = JSON.stringify(profile)
    const currentRevision = configurationRef.current.revision
    const token = ++draftGeneration.current
    const controller = new AbortController()
    validationController.current = controller
    setChecking(true); setVerified(null); setError(null); setNotice(null); setSaved(null)
    try {
      const report = await request<ProfileValidation>('/api/execution-profiles/validate', {
        method: 'POST', headers: jsonHeaders, body: JSON.stringify(profile), signal: controller.signal,
      })
      if (!mounted.current || controller.signal.aborted || token !== draftGeneration.current) return
      if (currentRevision !== configurationRef.current?.revision) {
        setNotice('La configuration a changé pendant la vérification. Vérifiez de nouveau votre saisie.')
        return
      }
      setVerified({ report, signature, revision: currentRevision })
    } catch (problem) {
      if (mounted.current && !controller.signal.aborted && token === draftGeneration.current) {
        setError(problem instanceof Error ? problem.message : 'La vérification a échoué.')
      }
    } finally {
      if (validationController.current === controller) validationController.current = null
      if (mounted.current && !controller.signal.aborted && token === draftGeneration.current) setChecking(false)
    }
  }

  const stopListRequest = () => {
    listGeneration.current += 1
    listController.current?.abort()
    setLoading(false)
  }

  const recoverWrite = (problem: unknown) => {
    invalidateValidation()
    setError(problem instanceof Error ? problem.message : 'La modification n’a pas pu être confirmée.')
    setNotice(problem instanceof ApiError && problem.status === 409
      ? 'Votre saisie est conservée et la liste est rechargée. Vérifiez de nouveau le profil avant de réessayer.'
      : 'Votre saisie est conservée. Vérifiez de nouveau le profil avant de réessayer.')
    void loadConfiguration()
  }

  const save = async () => {
    const current = configurationRef.current
    if (operationRef.current || !current || !verified?.report.valid || !verified.report.profile
        || verified.revision !== current.revision || verified.signature !== JSON.stringify(asInput(draftRef.current))) return
    operationRef.current = 'save'
    const controller = new AbortController()
    writeController.current = controller
    stopListRequest()
    setOperation('save'); setError(null); setNotice(null); setSaved(null); setDeletedLabel(null)
    try {
      const response = await request<{ revision: string; profile: ManagedProfile }>(
        editingId ? `/api/execution-profiles/${encodeURIComponent(editingId)}` : '/api/execution-profiles',
        { method: editingId ? 'PUT' : 'POST', headers: jsonHeaders,
          body: JSON.stringify({ revision: current.revision, profile: verified.report.profile }), signal: controller.signal },
      )
      if (!mounted.current || controller.signal.aborted) return
      const next = { revision: response.revision,
        profiles: [...current.profiles.filter(profile => profile.id !== response.profile.id), response.profile] }
      configurationRef.current = next
      setConfiguration(next)
      setEditor(response.profile, response.profile.id)
      setSaved(response.profile)
      void loadConfiguration()
    } catch (problem) {
      if (mounted.current && !controller.signal.aborted) recoverWrite(problem)
    } finally {
      operationRef.current = null
      if (mounted.current && !controller.signal.aborted) setOperation(null)
    }
  }

  const remove = async () => {
    const current = configurationRef.current
    if (operationRef.current || !current || !deleteTarget || !deleteRevision) return
    operationRef.current = 'delete'
    const target = deleteTarget
    const controller = new AbortController()
    writeController.current = controller
    stopListRequest()
    setOperation('delete'); setError(null); setNotice(null); setSaved(null)
    try {
      const response = await request<{ revision: string }>(`/api/execution-profiles/${encodeURIComponent(target.id)}`, {
        method: 'DELETE', headers: jsonHeaders, body: JSON.stringify({ revision: deleteRevision }), signal: controller.signal,
      })
      if (!mounted.current || controller.signal.aborted) return
      const next = { revision: response.revision, profiles: current.profiles.filter(profile => profile.id !== target.id) }
      configurationRef.current = next
      setConfiguration(next)
      if (editingId === target.id) setEditor(null, null)
      else invalidateValidation()
      setDeleteTarget(null)
      setDeleteRevision(null)
      setDeletedLabel(target.label)
      document.getElementById('page-title')?.focus()
      void loadConfiguration()
    } catch (problem) {
      if (mounted.current && !controller.signal.aborted) recoverWrite(problem)
    } finally {
      operationRef.current = null
      if (mounted.current && !controller.signal.aborted) setOperation(null)
    }
  }

  const canSave = !operation && !checking && verified?.report.valid && verified.report.profile !== null
    && verified.revision === configuration?.revision && verified.signature === JSON.stringify(asInput(draft))

  return <>
    <PageHeading title="Configurer un projet" description="Un profil réunit un dépôt local, un JDK, Maven et les classes de tests à exécuter." aside={<button className="button button-primary" onClick={() => openEditor(null)} disabled={Boolean(operation)}>Nouveau profil</button>} />
    <div className="profiles-context"><Icon name="projects" /><p>Ces profils alimentent les lancements locaux en mode observation.</p><a href="#/jobs">Lancer des tests</a></div>
    {saved && <div className="profile-success" role="status"><Icon name="check" /><div><strong>Le profil « {saved.label} » est enregistré.</strong><p>Vous pouvez maintenant le sélectionner pour une nouvelle exécution.</p></div><a className="button button-secondary" href={`#/jobs?profile=${encodeURIComponent(saved.id)}`}>Choisir ce profil</a></div>}
    {deletedLabel && <div className="profile-success" role="status"><Icon name="check" /><p>Le profil « {deletedLabel} » a été supprimé. Une sauvegarde locale de la configuration est conservée.</p></div>}
    {error && <div className="job-action-error" role="alert"><Icon name="warning" /><p>{error}</p></div>}
    {notice && <p className="profile-notice" role="status">{notice}</p>}
    {deleteTarget && <section className="profile-delete-confirm" role="alertdialog" aria-modal="false" aria-labelledby="delete-profile-title" aria-describedby="delete-profile-description" onKeyDown={event => { if (event.key === 'Escape' && !operation) closeDeleteConfirmation() }}>
      <div><h2 id="delete-profile-title">Supprimer le profil « {deleteTarget.label} » ?</h2><p id="delete-profile-description">Ce profil sera retiré de la configuration. Une sauvegarde locale permet une restauration manuelle.</p></div>
      <div className="profile-delete-actions"><button ref={deleteCancel} className="button button-secondary" disabled={Boolean(operation)} onClick={closeDeleteConfirmation}>Conserver le profil</button><button className="button button-danger" disabled={Boolean(operation)} onClick={() => { void remove() }}>{operation === 'delete' ? 'Suppression en cours…' : 'Confirmer la suppression'}</button></div>
    </section>}
    <div className="profiles-layout">
      <Panel title="Profils configurés" description="Modifiez un profil ou copiez sa configuration pour en créer un autre.">
        {loading && !configuration && <Loading label="Chargement de la configuration…" />}
        {loadError && <ErrorState message={loadError} retry={() => { void loadConfiguration() }} />}
        {configuration && !configuration.profiles.length && <EmptyState title="Aucun profil configuré" description="Complétez le formulaire puis vérifiez les chemins et les classes avant d’enregistrer." />}
        {configuration && configuration.profiles.length > 0 && <ul className="managed-profiles">{configuration.profiles.map(profile => <li key={profile.id} className={profile.id === editingId ? 'managed-profile editing' : 'managed-profile'}>
          <div className="managed-profile-heading"><h3>{profile.label}</h3><span className={`status ${profile.available ? 'status-success' : 'status-warning'}`}>{profile.available ? 'Disponible' : 'À vérifier'}</span></div>
          <code className="managed-profile-id">{profile.id}</code><p>{profile.description}</p>
          <div className="managed-profile-metadata"><span>{profile.project}</span><span>{number(profile.classes.length)} classes</span></div>
          {!profile.available && profile.unavailableReason && <p className="profile-unavailable">{profile.unavailableReason}</p>}
          <div className="managed-profile-actions"><button className="button button-secondary" aria-label={`Modifier le profil ${profile.label}`} disabled={Boolean(operation)} onClick={() => openEditor(profile)}>Modifier</button><button className="text-button" aria-label={`Copier le profil ${profile.label}`} disabled={Boolean(operation)} onClick={() => openEditor(profile, true)}>Copier</button><button className="text-button delete-link" aria-label={`Supprimer le profil ${profile.label}`} disabled={Boolean(operation)} onClick={event => { deleteTrigger.current = event.currentTarget; setDeleteTarget(profile); setDeleteRevision(configurationRef.current?.revision ?? null); setError(null); setNotice(null) }}>Supprimer</button></div>
        </li>)}</ul>}
        {loading && configuration && <p className="profile-list-refresh" role="status">Actualisation de la liste…</p>}
      </Panel>
      <section className="panel profile-editor" aria-labelledby="profile-editor-title">
        <div className="panel-heading"><div><h2 id="profile-editor-title">{editingId ? 'Modifier le profil' : 'Ajouter un profil'}</h2><p>Vérifiez la configuration puis enregistrez-la explicitement.</p></div><span className="pilot-badge">Observation</span></div>
        <form ref={form} className="profile-editor-form" aria-label={editingId ? 'Modifier un profil' : 'Ajouter un profil'} onSubmit={event => { void verify(event) }}>
          <fieldset disabled={Boolean(operation)}>
            <legend className="sr-only">Configuration du profil</legend>
            <div className="profile-fields-two"><label className="profile-field"><span id="profile-id-label">Identifiant du profil</span><input id="profile-id" name="id" required readOnly={Boolean(editingId)} value={draft.id} onChange={event => update('id', event.target.value)} autoComplete="off" spellCheck={false} aria-labelledby="profile-id-label" aria-describedby="profile-id-help" /><small id="profile-id-help">{editingId ? 'L’identifiant est conservé lors d’une modification.' : 'Choisissez un identifiant unique et stable.'}</small></label><label className="profile-field"><span>Nom affiché</span><input name="label" required value={draft.label} onChange={event => update('label', event.target.value)} autoComplete="off" /></label></div>
            <label className="profile-field"><span>Description</span><textarea name="description" rows={2} value={draft.description} onChange={event => update('description', event.target.value)} /></label>
            <label className="profile-field"><span id="profile-project-label">Identifiant du projet</span><input name="project" required value={draft.project} onChange={event => update('project', event.target.value)} autoComplete="off" spellCheck={false} aria-labelledby="profile-project-label" aria-describedby="profile-project-help" /><small id="profile-project-help">Utilisez le même identifiant pour les profils d’un même projet.</small></label>
            <label className="profile-field"><span>Chemin du dépôt Git</span><input name="repository" required value={draft.repository} onChange={event => update('repository', event.target.value)} placeholder="Chemin absolu du dépôt local" autoComplete="off" spellCheck={false} /></label>
            <label className="profile-field"><span>Chemin du JDK</span><input name="javaHome" required value={draft.javaHome} onChange={event => update('javaHome', event.target.value)} placeholder="Dossier de l’environnement Java" autoComplete="off" spellCheck={false} /></label>
            <label className="profile-field"><span>Exécutable Maven</span><input name="maven" required value={draft.maven} onChange={event => update('maven', event.target.value)} placeholder="Chemin absolu vers mvn ou mvn.cmd" autoComplete="off" spellCheck={false} /></label>
            <label className="profile-field"><span id="profile-classes-label">Classes de tests</span><textarea name="classes" rows={5} required value={draft.classesText} onChange={event => update('classesText', event.target.value)} spellCheck={false} aria-labelledby="profile-classes-label" aria-describedby="profile-classes-help" /><small id="profile-classes-help">Une classe Java qualifiée par ligne, avec son package complet.</small></label>
            <label className="profile-offline"><input type="checkbox" checked={draft.offline} onChange={event => update('offline', event.target.checked)} />Résoudre les dépendances depuis le cache Maven local</label>
          </fieldset>
          <div className="profile-verification-note"><Icon name="file" /><p>La vérification contrôle cette configuration sans exécuter de test.</p></div>
          <div className="profile-editor-actions"><button className="button button-secondary" type="submit" disabled={checking || Boolean(operation) || !configuration}>{checking ? 'Vérification en cours…' : 'Vérifier le profil'}</button><button className="button button-primary" type="button" disabled={!canSave} onClick={() => { void save() }}>{operation === 'save' ? 'Enregistrement en cours…' : 'Enregistrer le profil'}</button></div>
        </form>
        {verified && <section className="profile-verdict" aria-label="Résultat de la vérification"><div role="status" className={`profile-verdict-heading ${verified.report.valid && verified.report.profile ? 'valid' : 'invalid'}`}><Icon name={verified.report.valid && verified.report.profile ? 'check' : 'warning'} /><div><h3>{verified.report.valid && verified.report.profile ? 'Configuration vérifiée' : 'Des points sont à corriger'}</h3><p>Vérification du {date(verified.report.checkedAt, true)}</p></div></div><ul className="profile-checks">{verified.report.checks.map((check, index) => <li key={`${check.key}-${index}`}><span className={`profile-check-icon check-${check.status}`}><Icon name={check.status === 'ok' ? 'check' : 'warning'} /></span><div><strong>{check.label}</strong><p>{check.message}</p></div><span className={`profile-check-status check-${check.status}`}>{check.status === 'ok' ? 'Valide' : check.status === 'error' ? 'À corriger' : 'À vérifier'}</span></li>)}</ul></section>}
      </section>
    </div>
  </>
}
