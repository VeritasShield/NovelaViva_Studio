<#
.SYNOPSIS
Crea o actualiza el acceso directo "NovelaViva Studio.lnk" en el Escritorio de Windows.
Apunta al lanzador silencioso scripts/lanzar_studio_windows.py sin ventana de consola.
#>

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$LauncherScript = Join-Path $RepoRoot "scripts\lanzar_studio_windows.py"
if (-not (Test-Path $LauncherScript)) {
    throw "No se encontró el lanzador en: $LauncherScript"
}

$PythonCandidates = @(
    (Join-Path $RepoRoot ".venv\Scripts\pythonw.exe"),
    (Join-Path $RepoRoot "venv\Scripts\pythonw.exe"),
    (Get-Command "pythonw.exe" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -First 1),
    (Join-Path $RepoRoot ".venv\Scripts\python.exe"),
    (Get-Command "python.exe" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -First 1)
) | Where-Object { $_ -and (Test-Path $_) }

$PythonExec = $PythonCandidates | Select-Object -First 1
if (-not $PythonExec) {
    throw "No se encontró pythonw.exe ni python.exe (.venv ni sistema)."
}

$DesktopDir = [Environment]::GetFolderPath("Desktop")
$ShortcutPath = Join-Path $DesktopDir "NovelaViva Studio.lnk"

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $PythonExec
$Shortcut.Arguments = "`"$LauncherScript`""
$Shortcut.WorkingDirectory = $RepoRoot
$Shortcut.Description = "Iniciar NovelaViva Studio Web UI sin consola"
$Shortcut.IconLocation = "$env:SystemRoot\System32\shell32.dll,13"
$Shortcut.WindowStyle = 7
$Shortcut.Save()

Write-Output "SHORTCUT_PATH=$ShortcutPath"
Write-Output "TARGET_PATH=$PythonExec"
Write-Output "ARGUMENTS=$($Shortcut.Arguments)"
Write-Output "WORKING_DIRECTORY=$($Shortcut.WorkingDirectory)"
