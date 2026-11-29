[CmdletBinding()]
param(
    [switch]$Build,
    [switch]$NoBrowser,
    [int]$Port = 8091,
    [int]$RankingPort = 8765,
    [string]$Registry,
    [string]$JavaHome = 'C:\Program Files\Java\jdk-17',
    [string]$Python,
    [string]$Maven = 'mvn.cmd'
)

$ErrorActionPreference = 'Stop'
$testRankRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (-not $Python) {
    $Python = Join-Path $testRankRoot 'data\processed\tools\rank-api-venv\Scripts\python.exe'
}
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Python du service absent. Creer l'environnement et installer ml/requirements-ranking.txt, ou fournir -Python."
}
$testRankArguments = @('-B', (Join-Path $PSScriptRoot 'run_dashboard.py'), '--home', $testRankRoot,
    '--java-home', $JavaHome, '--port', $Port.ToString(), '--ranking-port', $RankingPort.ToString(), '--maven', $Maven)
if ($Registry) { $testRankArguments += @('--registry', $Registry) }
if ($Build) { $testRankArguments += '--build' }
if ($NoBrowser) { $testRankArguments += '--no-browser' }
& $Python @testRankArguments
exit $LASTEXITCODE
