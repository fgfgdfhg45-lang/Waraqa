$ErrorActionPreference = "Stop"
$dir = Join-Path $env:LOCALAPPDATA "WaraqaPDF"

function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed" } }

$python = $null
foreach ($name in "py", "python") {
    if (Get-Command $name -ErrorAction SilentlyContinue) {
        & $name -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>$null
        if ($LASTEXITCODE -eq 0) { $python = $name; break }
    }
}
if (-not $python) {
    throw "Python 3.10+ not found. Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then run install.bat again."
}

New-Item -ItemType Directory -Force -Path $dir | Out-Null
foreach ($item in "waraqa.py", "canvas.py", "ui.py", "app.ico", "requirements.txt", "fonts") {
    Copy-Item (Join-Path $PSScriptRoot $item) $dir -Recurse -Force
}

Write-Host "Installing (needs internet, a few minutes)..."
& $python -m venv "$dir\venv"; Check "Creating environment"
& "$dir\venv\Scripts\python.exe" -m pip install --upgrade -r "$dir\requirements.txt"; Check "Installing libraries"

$exe = "$dir\venv\Scripts\pythonw.exe"
$script = "$dir\waraqa.py"
$shell = New-Object -ComObject WScript.Shell
foreach ($folder in "Desktop", "Programs") {
    $link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath($folder)) "Waraqa PDF.lnk"))
    $link.TargetPath = $exe
    $link.Arguments = "`"$script`""
    $link.WorkingDirectory = $dir
    $link.IconLocation = "$dir\app.ico"
    $link.Save()
}

# Add to the "Open with" list for .pdf files (current user only)
$prog = "HKCU:\Software\Classes\WaraqaPDF.Document"
New-Item "$prog\shell\open\command" -Force | Out-Null
Set-Item "$prog\shell\open\command" "`"$exe`" `"$script`" `"%1`""
New-Item "$prog\DefaultIcon" -Force | Out-Null
Set-Item "$prog\DefaultIcon" "$dir\app.ico"
New-Item "$prog\Application" -Force | Out-Null
Set-ItemProperty "$prog\Application" -Name ApplicationName -Value "Waraqa PDF"
$list = "HKCU:\Software\Classes\.pdf\OpenWithProgids"
if (-not (Test-Path $list)) { New-Item $list -Force | Out-Null }
New-ItemProperty $list -Name "WaraqaPDF.Document" -Value "" -PropertyType String -Force | Out-Null

Write-Host "Done. Open 'Waraqa PDF' from the desktop." -ForegroundColor Green
