[CmdletBinding()]
param(
    [Parameter(Position=0)][string]$Target,
    [switch]$CoreOnly,
    [switch]$Yes
)

$ErrorActionPreference = 'Stop'
$package = [IO.Path]::GetFullPath($PSScriptRoot).TrimEnd('\')
$payload = Join-Path $package 'payload'
$backup = $null
$lock = $null
$applied = [Collections.Generic.List[object]]::new()

function Invoke-Checked {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable exited with code $LASTEXITCODE." }
}

function Get-Sha256([string]$Path) {
    $stream = [IO.File]::OpenRead($Path)
    $hash = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($hash.ComputeHash($stream)).Replace('-','') }
    finally { $hash.Dispose(); $stream.Dispose() }
}

function Install-Package([string]$Id) {
    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if (!$winget) { throw "Install Windows App Installer (winget) or install $Id manually, then retry." }
    Invoke-Checked $winget.Source @('install','--id',$Id,'-e','--source','winget',
        '--accept-source-agreements','--accept-package-agreements')
    $paths = @($env:Path,[Environment]::GetEnvironmentVariable('Path','Machine'),
        [Environment]::GetEnvironmentVariable('Path','User'))
    $env:Path = ($paths | Where-Object { $_ }) -join ';'
}

function Find-Python {
    $candidates = @()
    if ($env:LOCALAPPDATA) {
        $candidates += Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
    }
    foreach ($name in @('py.exe','python.exe')) {
        $command = Get-Command $name -ErrorAction SilentlyContinue
        if ($command) {
            if ($name -eq 'py.exe') {
                $candidates += & $command.Source -3 -c "import sys;print(sys.executable)" 2>$null
            } elseif ($command.Source -notmatch '\\WindowsApps\\python.exe$') {
                $candidates += $command.Source
            }
        }
    }
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            & $candidate -c "import sys; raise SystemExit(sys.version_info < (3,10))" 2>$null
            if ($LASTEXITCODE -eq 0) { return $candidate }
        }
    }
}

function Assert-PlainPath([string]$Path) {
    if (Test-Path -LiteralPath $Path) {
        $item = Get-Item -LiteralPath $Path -Force
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "The update will not write through a link or junction: $Path"
        }
    }
}

function Resolve-InstallFile([string]$Relative) {
    if ($Relative -notmatch '^(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_.-]+\.(?:py|js|css|html|txt|bat)$') {
        throw "Unexpected path in the package: $Relative"
    }
    $components = $Relative.Split('/')
    foreach ($part in $components) {
        if ($part.Split('.')[0] -match '^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$') {
            throw "Reserved Windows path in the package: $Relative"
        }
    }
    if ($components.Length -gt 2 -or ($components.Length -eq 2 -and $components[0] -notin @('web','tests'))) {
        throw "Unexpected directory in the package: $Relative"
    }
    $safe = [IO.Path]::GetFullPath((Join-Path $install ($Relative.Replace('/','\'))))
    if (!$safe.StartsWith($install + '\',[StringComparison]::OrdinalIgnoreCase)) {
        throw "The package path is outside the installation: $Relative"
    }
    Assert-PlainPath (Split-Path -Parent $safe)
    Assert-PlainPath $safe
    if (Test-Path -LiteralPath $safe -PathType Container) { throw "Expected a file at $safe." }
    return $safe
}

try {
    if (!$Target) {
        $Target = Read-Host 'Enter the existing installation folder containing studio.py (or drag that folder here)'
    }
    if (!$Target) { throw 'Select the existing app folder to update.' }
    $install = (Resolve-Path -LiteralPath ($Target.Trim().Trim('"'))).ProviderPath.TrimEnd('\')
    if ($install -eq $package -or $install.StartsWith($package + '\',[StringComparison]::OrdinalIgnoreCase)) {
        throw 'Choose the existing installation outside the extracted update package.'
    }
    Assert-PlainPath $install
    if (!(Test-Path -LiteralPath (Join-Path $install 'studio.py') -PathType Leaf) -or
        !(Test-Path -LiteralPath (Join-Path $install 'web\index.html') -PathType Leaf) -or
        !(Test-Path -LiteralPath (Join-Path $install 'START_PLAYTHRU.bat') -PathType Leaf)) {
        throw 'This folder does not look like a PlayThru Studio installation.'
    }

    $manifest = Get-Content -LiteralPath (Join-Path $package 'MANIFEST.json') -Raw | ConvertFrom-Json
    $seen = @{}
    $entries = @(
        foreach ($file in $manifest.files) {
            $relative = [string]$file.path
            $destination = Resolve-InstallFile $relative
            if ($seen.ContainsKey($relative)) { throw "Duplicate file in the package: $relative" }
            $seen[$relative] = $true
            $source = Join-Path $payload ($relative.Replace('/','\'))
            Assert-PlainPath (Split-Path -Parent $source)
            Assert-PlainPath $source
            if (!(Test-Path -LiteralPath $source -PathType Leaf) -or
                (Get-Sha256 $source) -ne $file.sha256) {
                throw "Missing or damaged package file: $relative. Extract the complete ZIP again."
            }
            [pscustomobject]@{ Relative=$relative; Source=$source; Destination=$destination }
        }
    )
    Assert-PlainPath $payload
    foreach ($required in @('studio.py','START_PLAYTHRU.bat','web/index.html','requirements.txt','requirements-ai.txt')) {
        if (!$seen.ContainsKey($required)) { throw "Package is missing $required." }
    }

    Write-Host "Installation: $install"
    Write-Host 'Close PlayThru Studio and wait for any analysis or exports to finish.'
    try {
        $processes = Get-CimInstance Win32_Process -Filter "Name LIKE 'python%.exe' OR Name = 'py.exe'"
        $appProcesses = @($processes | Where-Object { $_.CommandLine -match '(?i)(?:^|[\\/\s"])(studio|ai_server|ai_worker)\.py(?:["\s]|$)' })
        $targetPrefix = $install + '\'
        $running = @($appProcesses | Where-Object {
            ([string]$_.ExecutablePath).StartsWith($targetPrefix,[StringComparison]::OrdinalIgnoreCase) -or
            ([string]$_.CommandLine).IndexOf($targetPrefix,[StringComparison]::OrdinalIgnoreCase) -ge 0
        })
        if (!$running.Count -and $appProcesses.Count) {
            Write-Warning 'Another PlayThru process was detected outside the target or with an unknown working folder. Check that the target app is closed.'
        }
    } catch {
        $running = @()
        Write-Warning 'Windows did not allow checking running app processes. Close PlayThru Studio before continuing.'
    }
    if ($running.Count) { throw 'PlayThru Studio appears to be running. Close its launcher window, then retry.' }
    Write-Host 'Saved profiles, images, preferences, subtitles, models, recordings and exports stay in place.'
    if ($CoreOnly) { Write-Host 'Dependency scope: core video, cinematic detection and FFmpeg.' }
    else { Write-Host 'Dependency scope: core, optional AI/Whisper packages, Ollama and Tesseract. No model downloads.' }
    if (!$Yes -and (Read-Host 'Continue with dependency checks and update? Enter Y') -notmatch '^(y|yes)$') {
        Write-Host 'Update cancelled.'
        exit 0
    }

    $backupFolder = Join-Path $install '_update_backups'
    Assert-PlainPath $backupFolder
    [void][IO.Directory]::CreateDirectory($backupFolder)
    $lockPath = Join-Path $backupFolder '.update.lock'
    Assert-PlainPath $lockPath
    $lock = [IO.File]::Open($lockPath,[IO.FileMode]::OpenOrCreate,[IO.FileAccess]::Write,[IO.FileShare]::None)
    $venvDir = Join-Path $install '.venv'
    $python = Join-Path $venvDir 'Scripts\python.exe'
    Assert-PlainPath $venvDir
    Assert-PlainPath (Split-Path -Parent $python)
    Assert-PlainPath $python
    if (Test-Path -LiteralPath $venvDir) {
        if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
            throw 'The existing .venv is incomplete. Repair it with SETUP_WINDOWS.bat or move it aside before retrying.'
        }
        Invoke-Checked $python @('-c','import sys; raise SystemExit(sys.version_info < (3,10))')
    } else {
        $base = Find-Python
        if (!$base) { Install-Package 'Python.Python.3.12'; $base = Find-Python }
        if (!$base) { throw 'Python 3.10+ was not found after installation. Reopen the updater and retry.' }
        Invoke-Checked $base @('-m','venv',$venvDir)
    }

    $requirements = @('-m','pip','install','--disable-pip-version-check','--only-binary=:all:',
        '-r',(Join-Path $payload 'requirements.txt'))
    if (!$CoreOnly) { $requirements += @('-r',(Join-Path $payload 'requirements-ai.txt')) }
    Invoke-Checked $python $requirements
    Invoke-Checked $python @('-m','pip','check')

    Push-Location -LiteralPath $payload
    try {
        $ffprobe = "import sys; from pathlib import Path; import studio; studio.ROOT=Path(sys.argv[1]); [studio.run_cmd([studio.tool(name),'-version'],check=True,capture_output=True) for name in ('ffmpeg','ffprobe')]"
        & $python -B -c $ffprobe $install 2>$null
        if ($LASTEXITCODE -ne 0) {
            Install-Package 'Gyan.FFmpeg'
            Invoke-Checked $python @('-B','-c',$ffprobe,$install)
        }
        if (!$CoreOnly) {
            if (!(Get-Command ollama.exe -ErrorAction SilentlyContinue) -and
                !(Test-Path -LiteralPath (Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe') -PathType Leaf)) {
                Install-Package 'Ollama.Ollama'
            }
            & $python -B -c "import subtitles; subtitles.tesseract_path()" 2>$null
            if ($LASTEXITCODE -ne 0) {
                Install-Package 'UB-Mannheim.TesseractOCR'
                Invoke-Checked $python @('-B','-c','import subtitles; subtitles.tesseract_path()')
            }
        }
    } finally { Pop-Location }

    $backup = Join-Path $backupFolder ((Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [Guid]::NewGuid().ToString('N').Substring(0,8))
    $originals = Join-Path $backup 'files'
    $staging = Join-Path $backup 'staging'
    [void][IO.Directory]::CreateDirectory($originals)
    [void][IO.Directory]::CreateDirectory($staging)

    $changes = @(
        foreach ($entry in $entries) {
            $dest = Resolve-InstallFile $entry.Relative
            $exists = Test-Path -LiteralPath $dest -PathType Leaf
            if ($exists -and (Get-Sha256 $dest) -eq (Get-Sha256 $entry.Source)) { continue }
            $stage = Join-Path $staging ([Guid]::NewGuid().ToString('N'))
            [IO.File]::Copy($entry.Source,$stage)
            $saved = Join-Path $originals ($entry.Relative.Replace('/','\'))
            if ($exists) {
                [void][IO.Directory]::CreateDirectory((Split-Path -Parent $saved))
                [IO.File]::Copy($dest,$saved)
            }
            [pscustomobject]@{ Destination=$dest; Relative=$entry.Relative; Stage=$stage; Saved=$saved; Existed=$exists }
        }
    )
    ConvertTo-Json -InputObject @($changes | Select-Object Relative,Existed) | Set-Content -LiteralPath (Join-Path $backup 'changes.json') -Encoding UTF8
    $nullPath = [System.Management.Automation.Language.NullString]::Value

    foreach ($change in $changes) {
        $dest = Resolve-InstallFile $change.Relative
        [void][IO.Directory]::CreateDirectory((Split-Path -Parent $dest))
        if ($change.Existed) { [IO.File]::Replace($change.Stage,$dest,$nullPath) }
        else { [IO.File]::Move($change.Stage,$dest) }
        $applied.Add($change)
    }

    Push-Location -LiteralPath $install
    try { Invoke-Checked $python @('-B','-c',"import studio; studio.tool('ffmpeg'); studio.tool('ffprobe')") }
    finally { Pop-Location }
    Write-Host "Updated $($changes.Count) files. Replaced originals: $originals"
    Write-Host 'Start PlayThru Studio from its existing installation folder.'
    exit 0
} catch {
    Write-Host "Update failed: $($_.Exception.Message)" -ForegroundColor Red
    for ($i=$applied.Count-1; $i -ge 0; $i--) {
        $change = $applied[$i]
        try {
            $dest = Resolve-InstallFile $change.Relative
            if ($change.Existed) {
                $restore = Join-Path $staging ([Guid]::NewGuid().ToString('N'))
                [IO.File]::Copy($change.Saved,$restore)
                [IO.File]::Replace($restore,$dest,$nullPath)
            } else { [IO.File]::Delete($dest) }
        } catch { Write-Warning "Could not restore $($change.Relative): $($_.Exception.Message)" }
    }
    if ($backup) { Write-Host "Backup and update records: $backup" }
    exit 1
} finally {
    if ($lock) { $lock.Dispose() }
}

