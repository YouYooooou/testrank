export type RunStatus = 'passed' | 'failed' | 'no_reports' | 'running' | 'aborted'

export interface RunSummary {
  id: string
  project: string
  commitSha: string
  startedAt: string
  finishedAt: string | null
  state: string
  status: RunStatus
  exitCode: number | null
  reportCount: number
  classCount: number
  testCount: number
  failures: number
  errors: number
  skipped: number
  durationSeconds: number | null
  decisionAvailable: boolean
}

export interface ActivityDay { date: string; runs: number; tests: number; failures: number; errors: number }
export interface Overview {
  projectCount: number
  runCount: number
  completedRunCount: number
  failedRunCount: number
  noReportRunCount: number
  classObservationCount: number
  testCount: number
  failureCount: number
  errorCount: number
  skippedCount: number
  recentRuns: RunSummary[]
  dailyActivity: ActivityDay[]
  source: { registryName: string; readOnly: boolean }
}
export interface Project {
  id: string; name: string; owner: string; runCount: number; testCount: number
  failureCount: number; errorCount: number; classObservationCount: number
  lastRunAt: string | null; failedRunCount: number
}
export interface RunPage { items: RunSummary[]; total: number; page: number; size: number }
export interface Testcase { name: string; status: string; durationSeconds: number | null }
export interface Observation {
  classname: string; testCount: number; failures: number; errors: number; skipped: number
  durationSeconds: number | null; status: string; testcases: Testcase[]
}
export interface RunDetail extends RunSummary {
  repository: string; decisionSha256: string | null; decisionRecordedAt: string | null
  observedAvailableAt: string | null; candidateClasses: string[]; observations: Observation[]
  mode: 'shadow' | 'reorder' | 'historical'
}
export interface Model {
  status: string; featureCount: number; trainingRows: number; positiveTrainingRows: number
  validationRows: number; testRows: number; validationPositiveRows: number; testPositiveRows: number
  sha256: string; limitations: string[]
}
export interface Health { status: string; registryAvailable: boolean; rankingServiceAvailable: boolean; readOnly: boolean }
export interface Ranking {
  runId: string; modelSha256: string; decisionSha256: string; snapshotSha256: string
  order: string[]; scores: { classname: string; score: number }[]; kind: 'replay'; calculatedAt: string
}

export interface ExecutionProfile {
  id: string
  label: string
  description: string
  project: string
  repository: string
  javaHome: string
  classes: string[]
  mode: 'shadow'
  offline: boolean
  available: boolean
  unavailableReason: string | null
}

export interface ProfileInput {
  id: string
  label: string
  description: string
  project: string
  repository: string
  javaHome: string
  maven: string
  classes: string[]
  offline: boolean
}

export interface ManagedProfile extends ProfileInput {
  mode: 'shadow'
  available: boolean
  unavailableReason: string | null
}

export interface ProfileConfiguration {
  revision: string
  profiles: ManagedProfile[]
}

export interface ProfileValidation {
  valid: boolean
  profile: ProfileInput | null
  checks: { key: string; label: string; status: 'ok' | 'error' | 'warning'; message: string }[]
  checkedAt: string
}

export type JobStatus = 'queued' | 'running' | 'cancelling' | 'succeeded' | 'tests_failed' | 'failed' | 'cancelled' | 'interrupted'

export interface JobCounts {
  observations: number
  tests: number
  failures: number
  errors: number
  skipped: number
}

export interface PreExecutionRanking {
  kind: 'pre_execution'
  runId: string
  decisionSha256: string
  modelSha256: string
  recordedAt: string
  status: 'ranked' | 'unavailable'
  scores: { classname: string; score: number }[]
  order: string[]
}

export interface JobResult {
  schemaVersion: 1
  status: string
  runId: string | null
  message: string | null
  manualCleanupRequired: boolean
  counts: JobCounts
  observations: Observation[]
  ranking: PreExecutionRanking | null
  decisionRecordedAt: string | null
  processStartedAt: string | null
}

export interface Job {
  id: string
  profileId: string
  profileLabel: string
  project: string
  status: JobStatus
  createdAt: string
  startedAt: string | null
  finishedAt: string | null
  exitCode: number | null
  message: string | null
  runId: string | null
  counts: JobCounts | null
  cancelRequested: boolean
  manualCleanupRequired: boolean
  logText: string
  result: JobResult | null
}
