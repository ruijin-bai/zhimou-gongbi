# PowerShell 7. Paths are relative to this script, never the caller's directory.
[CmdletBinding()]
param(
    [ValidateSet('Init','Install','Doctor','Backend','Frontend','Check','DbStop')]
    [string]$Action = 'Doctor',
    [ValidateSet('owner','teammate')][string]$Role = 'owner',
    [switch]$FullBackend
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$backendRoot = Join-Path $repoRoot 'zhimou_gongbi/backend'
$frontendRoot = Join-Path $repoRoot 'zhimou_gongbi/frontend'
$stateRoot = Join-Path $repoRoot '.runtime/team'
$profilePath = Join-Path $stateRoot '.env'
$pythonPath = Join-Path $backendRoot '.venv/Scripts/python.exe'
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed (exit $LASTEXITCODE)." }
}
function Assert-Tools {
    foreach ($toolName in @('git','node','npm','docker')) {
        if (-not (Get-Command $toolName -ErrorAction SilentlyContinue)) { throw "Install $toolName first; see docs/collaboration/README.md." }
    }
    $nodeVersion = (& node --version).Trim().TrimStart('v')
    if ([version]$nodeVersion -lt [version]'24.0.0') { throw 'Use Node.js 24 LTS; unit tests execute TypeScript directly.' }
    if (Test-Path -LiteralPath (Join-Path $backendRoot '.env')) { throw 'This checkout has backend/.env. Use a fresh clone/worktree for team development.' }
}
function Enable-TeamPushGuard {
    $existingHookPath = & git -C $repoRoot config --get core.hooksPath
    if ($existingHookPath -and $existingHookPath -ne '.githooks') { throw 'Existing hooks configuration preserved. Review it before enabling team hooks.' }
    Invoke-Checked git @('-C',$repoRoot,'config','--local','core.hooksPath','.githooks')
}
function Get-PythonExecutable {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($candidate in @('-3.12','-3.11')) {
            $resolvedPython = & py $candidate -c 'import sys; print(sys.executable)' 2>$null
            if ($LASTEXITCODE -eq 0) { return ($resolvedPython | Select-Object -Last 1).Trim() }
        }
    }
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        $resolvedPython = & uv python find 3.12 2>$null
        if ($LASTEXITCODE -eq 0) { return ($resolvedPython | Select-Object -Last 1).Trim() }
    }
    throw 'Install Python 3.11 or 3.12, then rerun Install.'
}
function Read-Profile {
    if (-not (Test-Path -LiteralPath $profilePath)) { throw 'Run Init first.' }
    $profile = @{}
    foreach ($line in Get-Content -LiteralPath $profilePath) {
        if ($line -match '^([A-Z_]+)=(.*)$') { $profile[$Matches[1]] = $Matches[2] }
    }
    $expectedPorts = switch ($profile['TEAM_ROLE']) {
        'owner' { @(55433,8111,3111) }
        'teammate' { @(55434,8112,3112) }
        default { throw 'Invalid team role.' }
    }
    foreach ($entry in @(@('TEAM_DB_PORT',$expectedPorts[0]),@('TEAM_API_PORT',$expectedPorts[1]),@('TEAM_UI_PORT',$expectedPorts[2]))) {
        if ($profile[$entry[0]] -ne [string]$entry[1]) { throw 'Profile ports changed; refusing unverified target.' }
    }
    if ($profile['TEAM_PROJECT'] -notmatch '^zhimou-team-(owner|teammate)-[a-f0-9]{8}$') { throw 'Invalid compose project.' }
    foreach ($keyName in @('POSTGRES_PASSWORD','ZHIMOU_JWT_SECRET','ZHIMOU_ENCRYPTION_KEY','INITIAL_ADMIN_PASSWORD')) {
        if ($profile[$keyName] -notmatch '^[a-f0-9]{64}$') { throw 'Invalid generated credential; use a new checkout.' }
    }
    return $profile
}
function Set-TeamEnvironment($profile) {
    $env:DATABASE_URL = "postgresql+asyncpg://zhimou:$($profile['POSTGRES_PASSWORD'])@127.0.0.1:$($profile['TEAM_DB_PORT'])/zhimou_team"
    $env:DB_PASSWORD = $profile['POSTGRES_PASSWORD']
    $env:ZHIMOU_JWT_SECRET = $profile['ZHIMOU_JWT_SECRET']
    $env:ZHIMOU_ENCRYPTION_KEY = $profile['ZHIMOU_ENCRYPTION_KEY']
    $env:INITIAL_ADMIN_PASSWORD = $profile['INITIAL_ADMIN_PASSWORD']
    $env:DEBUG = 'true'
    $env:SEED_DEMO_DATA = 'false'
    $env:SEED_DEMO_ACCOUNTS = 'false'
    $env:SEED_TEST_ACCOUNTS = 'false'
    $env:OUTBOX_DISPATCH_ENABLED = 'false'
    $env:OUTBOX_WEBHOOK_ENABLED = 'false'
    $env:OUTBOX_WEBHOOK_TARGETS_JSON = '[]'
    $env:ZHIMOU_AI_API_KEY = ''
    $env:AI_API_KEY = ''
    $env:AI_API_BASE_URL = ''
    $env:AI_MODEL = ''
    $env:AI_PROVIDER = 'jiaorong'
    $env:UPLOAD_DIR = (Join-Path $stateRoot 'uploads')
    $env:EFFECT_ATTACHMENT_DIR = (Join-Path $stateRoot 'effect-attachments')
    $env:UPLOAD_REFERENCE_ROOT = $null
    $env:CORS_ORIGINS = "http://127.0.0.1:$($profile['TEAM_UI_PORT']),http://localhost:$($profile['TEAM_UI_PORT'])"
    $env:VITE_API_PROXY_TARGET = "http://127.0.0.1:$($profile['TEAM_API_PORT'])"
    $env:ZHIMOU_TEST_PG_DSN = ''
}
function Invoke-TeamCompose($profile, [string[]]$ComposeArguments) {
    Invoke-Checked docker (@('compose','--project-name',$profile['TEAM_PROJECT'],'--env-file',$profilePath,'-f',(Join-Path $PSScriptRoot 'compose.yml')) + $ComposeArguments)
}
function Assert-FreePort([int]$Port) {
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,$Port)
    try { $listener.Start() } catch { throw "Port $Port occupied. Stop the known service in its own terminal." }
    finally { $listener.Stop() }
}
Assert-Tools
switch ($Action) {
    'Init' {
        Enable-TeamPushGuard
        if (Test-Path -LiteralPath $profilePath) {
            $profile = Read-Profile
            if ($profile['TEAM_ROLE'] -ne $Role) { throw 'Existing role differs; use another checkout.' }
            Write-Output 'Existing team profile preserved.'
            break
        }
        New-Item -ItemType Directory -Force -Path $stateRoot,(Join-Path $stateRoot 'uploads'),(Join-Path $stateRoot 'effect-attachments') | Out-Null
        $ports = if ($Role -eq 'owner') { @(55433,8111,3111) } else { @(55434,8112,3112) }
        $profileLines = @("TEAM_ROLE=$Role","TEAM_PROJECT=zhimou-team-$Role-$([guid]::NewGuid().ToString('N').Substring(0,8))","TEAM_DB_PORT=$($ports[0])","TEAM_API_PORT=$($ports[1])","TEAM_UI_PORT=$($ports[2])")
        foreach ($keyName in @('POSTGRES_PASSWORD','ZHIMOU_JWT_SECRET','ZHIMOU_ENCRYPTION_KEY','INITIAL_ADMIN_PASSWORD')) {
            $randomBytes = [byte[]]::new(32)
            [Security.Cryptography.RandomNumberGenerator]::Fill($randomBytes)
            $profileLines += "$keyName=$([Convert]::ToHexString($randomBytes).ToLowerInvariant())"
        }
        [IO.File]::WriteAllLines($profilePath,$profileLines,[Text.UTF8Encoding]::new($false))
        Invoke-Checked git @('-C',$repoRoot,'check-ignore','--quiet','.runtime/team/.env')
        Write-Output "Local profile created: $profilePath (never share or commit)."
    }
    'Install' {
        $null = Read-Profile
        if (-not (Test-Path -LiteralPath $pythonPath)) { Invoke-Checked (Get-PythonExecutable) @('-m','venv',(Join-Path $backendRoot '.venv')) }
        Invoke-Checked $pythonPath @('-c','import sys; assert sys.version_info[:2] in [(3,11),(3,12)], "Use Python 3.11 or 3.12"')
        Invoke-Checked $pythonPath @('-m','pip','install','-r',(Join-Path $backendRoot 'requirements-dev.txt'))
        Push-Location $frontendRoot
        try { Invoke-Checked npm @('ci') } finally { Pop-Location }
    }
    'Doctor' {
        $profile = Read-Profile
        Write-Output "Branch: $(& git -C $repoRoot branch --show-current)"
        Write-Output "UI: http://127.0.0.1:$($profile['TEAM_UI_PORT']); API: $($profile['TEAM_API_PORT']); isolated PG: $($profile['TEAM_DB_PORT'])"
        Write-Output "Python installed: $(Test-Path -LiteralPath $pythonPath); frontend dependencies: $(Test-Path -LiteralPath (Join-Path $frontendRoot 'node_modules'))"
        Invoke-Checked docker @('info','--format','{{.ServerVersion}}')
        Invoke-Checked $pythonPath @((Join-Path $PSScriptRoot 'guard.py'),'--repo',$repoRoot)
    }
    'Backend' {
        $profile = Read-Profile
        Set-TeamEnvironment $profile
        Assert-FreePort ([int]$profile['TEAM_API_PORT'])
        Invoke-TeamCompose $profile @('up','-d','--wait','--wait-timeout','90','db')
        Push-Location $backendRoot
        try {
            Invoke-Checked $pythonPath @('-m','alembic','upgrade','head')
            Write-Output "Isolated backend; admin password in $profilePath. No demo data or external AI."
            Invoke-Checked $pythonPath @('-m','uvicorn','app.main:app','--host','127.0.0.1','--port',$profile['TEAM_API_PORT'],'--reload')
        } finally { Pop-Location }
    }
    'Frontend' {
        $profile = Read-Profile
        Set-TeamEnvironment $profile
        Assert-FreePort ([int]$profile['TEAM_UI_PORT'])
        Push-Location $frontendRoot
        try { Invoke-Checked npm @('run','dev','--','--host','127.0.0.1','--port',$profile['TEAM_UI_PORT'],'--strictPort') }
        finally { Pop-Location }
    }
    'Check' {
        $profile = Read-Profile
        Set-TeamEnvironment $profile
        $env:DATABASE_URL = 'sqlite+aiosqlite:///:memory:'
        $env:SEED_TEST_ACCOUNTS = 'true'
        $env:INITIAL_ADMIN_PASSWORD = $null
        $env:DEBUG = 'false'
        # Deep Chinese Windows checkout paths can exceed MAX_PATH in file fixtures.
        # This is a fresh, disposable synthetic test root, never a business directory.
        $env:ZHIMOU_TEST_RUNTIME_ROOT = Join-Path ([IO.Path]::GetTempPath()) ('zg-test-' + [guid]::NewGuid().ToString('N').Substring(0,8))
        New-Item -ItemType Directory -Force -Path $env:ZHIMOU_TEST_RUNTIME_ROOT | Out-Null
        $env:ZHIMOU_API_BASE = 'http://127.0.0.1:1/api/v1'
        Invoke-Checked $pythonPath @((Join-Path $PSScriptRoot 'guard.py'),'--repo',$repoRoot)
        Push-Location $frontendRoot
        try { Invoke-Checked npm @('run','lint'); Invoke-Checked npm @('run','build') } finally { Pop-Location }
        if ($FullBackend) {
            Push-Location $backendRoot
            try { Invoke-Checked $pythonPath @('-m','pytest','-m','not live_api','-p','no:cacheprovider','-q','-rs') }
            finally { Pop-Location }
        }
        Write-Output "Check passed. Full backend: $FullBackend. UI changes still need scoped browser acceptance."
    }
    'DbStop' {
        $profile = Read-Profile
        Invoke-TeamCompose $profile @('stop','db')
        Write-Output 'Only this checkout PG stopped; volume retained. Stop UI/API with Ctrl+C in their terminals.'
    }
}
