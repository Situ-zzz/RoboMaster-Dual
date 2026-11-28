[CmdletBinding()]
param(
    [string]$Python = 'python',
    [string]$BuildRoot,
    [string]$DistRoot
)
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
if (-not $BuildRoot) { $BuildRoot = Join-Path $projectRoot 'work/windows-build' }
if (-not $DistRoot) { $DistRoot = Join-Path $projectRoot 'dist/windows' }
$BuildRoot = [IO.Path]::GetFullPath($BuildRoot)
$DistRoot = [IO.Path]::GetFullPath($DistRoot)

function Invoke-Checked {
    param([string]$Executable, [string[]]$CommandArguments)
    & $Executable @CommandArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed with exit code ${LASTEXITCODE}: $Executable"
    }
}

if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
    throw 'Build this package on Windows x64.'
}
foreach ($entryName in @('launcher.py', 'tools_launcher.py')) {
    if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot $entryName))) {
        throw "Missing Windows entry point: $entryName"
    }
}
if (-not (Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'vendor') -Filter '*.dll' -File -ErrorAction SilentlyContinue)) {
    throw 'Place the verified official x64 USB DLLs and their licenses in packaging/windows/vendor first.'
}
New-Item -ItemType Directory -Force -Path $BuildRoot, $DistRoot | Out-Null
$originalPythonPath = $env:PYTHONPATH
$originalNoUserSite = $env:PYTHONNOUSERSITE
try {
    # A task-specific venv prevents unrelated globally installed packages from
    # being accidentally included in the executable.
    $env:PYTHONPATH = $null
    $env:PYTHONNOUSERSITE = '1'
    Invoke-Checked -Executable $Python -CommandArguments @('-c', 'import struct,sys; assert sys.platform == "win32" and struct.calcsize("P") == 8; assert sys.version_info >= (3,12)')
    $venvDir = Join-Path $env:LOCALAPPDATA 'RoboMasterDual/build-venv-1.4'
    Invoke-Checked -Executable $Python -CommandArguments @('-m', 'venv', $venvDir)
    $venvPython = Join-Path $venvDir 'Scripts/python.exe'
    Invoke-Checked -Executable $venvPython -CommandArguments @('-m', 'pip', 'install', '--only-binary=:all:', '-r', (Join-Path $projectRoot 'requirements.txt'), '-r', (Join-Path $PSScriptRoot 'requirements-build.txt'))
    Invoke-Checked -Executable $venvPython -CommandArguments @('-m', 'PyInstaller', '--noconfirm', '--clean', '--workpath', (Join-Path $BuildRoot 'pyinstaller'), '--distpath', $DistRoot, (Join-Path $PSScriptRoot 'RoboMaster-Dual.spec'))
    $portableRoot = Join-Path $DistRoot 'RoboMaster-Dual-Windows-x64'
    Copy-Item -LiteralPath (Join-Path $projectRoot 'LICENSE') -Destination (Join-Path $portableRoot 'LICENSE.txt')
    Copy-Item -LiteralPath (Join-Path $projectRoot 'NOTICE.md') -Destination $portableRoot
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'README-portable.txt') -Destination (Join-Path $portableRoot 'README.txt')
    Write-Output ('Built portable application: ' + (Join-Path $DistRoot 'RoboMaster-Dual-Windows-x64'))
} finally {
    $env:PYTHONPATH = $originalPythonPath
    $env:PYTHONNOUSERSITE = $originalNoUserSite
}
