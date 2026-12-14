<#
.SYNOPSIS
Crea o actualiza el acceso directo "NovelaViva Studio.lnk" en el Escritorio de Windows.
Apunta al Panel de Control GUI (scripts/lanzar_studio_windows.py) usando el entorno virtual local .venv.
#>

param(
    [switch]$AllowSystemPython
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$LauncherScript = Join-Path $RepoRoot "scripts\lanzar_studio_windows.py"
if (-not (Test-Path $LauncherScript)) {
    throw "No se encontró el lanzador en: $LauncherScript"
}

$VenvCandidates = @(
    (Join-Path $RepoRoot ".venv\Scripts\pythonw.exe"),
    (Join-Path $RepoRoot "venv\Scripts\pythonw.exe"),
    (Join-Path $RepoRoot ".venv\Scripts\python.exe"),
    (Join-Path $RepoRoot "venv\Scripts\python.exe")
) | Where-Object { $_ -and (Test-Path $_) }

$PythonExec = $VenvCandidates | Select-Object -First 1
if (-not $PythonExec) {
    $SystemCandidates = @(
        (Get-Command "pythonw.exe" -All -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
        (Get-Command "python.exe" -All -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source)
    ) | Where-Object { $_ -and (Test-Path $_) -and ($_ -notlike "*\WindowsApps\*") }
    $PythonExec = $SystemCandidates | Select-Object -First 1
}

if (-not $PythonExec) {
    throw (
        "No se encontró el entorno virtual .venv\Scripts\pythonw.exe ni venv\Scripts\pythonw.exe en '$RepoRoot'. " +
        "Crea el entorno primero con: python -m venv .venv && .\.venv\Scripts\pip install -r requirements.txt " +
        "(o usa -AllowSystemPython si tus dependencias están instaladas globalmente)."
    )
}

$DesktopDir = [Environment]::GetFolderPath("Desktop")
$ShortcutPath = Join-Path $DesktopDir "NovelaViva Studio.lnk"

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $PythonExec
$Shortcut.Arguments = "`"$LauncherScript`""
$Shortcut.WorkingDirectory = $RepoRoot
$Shortcut.Description = "Panel de Control de NovelaViva Studio"
$Shortcut.IconLocation = "$env:SystemRoot\System32\shell32.dll,13"
$Shortcut.WindowStyle = 1
$Shortcut.Save()

Write-Output "SHORTCUT_PATH=$ShortcutPath"
Write-Output "TARGET_PATH=$PythonExec"
Write-Output "ARGUMENTS=$($Shortcut.Arguments)"
Write-Output "WORKING_DIRECTORY=$($Shortcut.WorkingDirectory)"
