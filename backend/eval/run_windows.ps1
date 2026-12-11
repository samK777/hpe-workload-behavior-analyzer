# One-command labelled fault test for Windows (about 40 minutes in total).
# Run in PowerShell:
#   powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/samK777/hpe-workload-behavior-analyzer/ujjwal/backend/backend/eval/run_windows.ps1 | iex"
# It downloads the backend into %USERPROFILE%\hpe-fault-test, sets up Python packages in its own folder, runs the
# test, scores it with the team models and opens a results page. It changes no system settings.
$ErrorActionPreference = "Stop"
$Branch = "ujjwal/backend"
$Zip    = "https://codeload.github.com/samK777/hpe-workload-behavior-analyzer/zip/refs/heads/$Branch"
$Home2  = Join-Path $env:USERPROFILE "hpe-fault-test"

function Say($t) { Write-Host "`n== $t" -ForegroundColor Cyan }

Say "1/4  Finding Python"
$pyExe = $null; $pyArgs = @()
foreach ($c in @(@("py", "-3"), @("python"))) {
    try { $v = & $c[0] @($c | Select-Object -Skip 1) --version 2>&1
          if ("$v" -match "Python 3\.(\d+)" -and [int]$Matches[1] -ge 9) { $pyExe = $c[0]; $pyArgs = @($c | Select-Object -Skip 1); break } } catch {}
}
if (-not $pyExe) {
    Say "Python 3.9+ not found - installing Python 3.12 for this user (winget)"
    winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
    $pyExe = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"; $pyArgs = @()
    if (-not (Test-Path $pyExe)) { throw "Python install did not finish - install Python 3.12 from python.org, then run this again" }
}
Write-Host "using: $pyExe $pyArgs"

Say "2/4  Downloading the test (team repo, branch $Branch)"
New-Item -ItemType Directory -Force -Path $Home2 | Out-Null
$zipFile = Join-Path $Home2 "code.zip"
Invoke-WebRequest -UseBasicParsing -Uri $Zip -OutFile $zipFile
$src = Join-Path $Home2 "code"
if (Test-Path $src) { Remove-Item -Recurse -Force $src }
Expand-Archive -Path $zipFile -DestinationPath $src
$backend = Get-ChildItem -Path $src -Directory | ForEach-Object { Join-Path $_.FullName "backend" } | Select-Object -First 1

Say "3/4  Installing psutil, numpy, pandas (in $Home2\venv only)"
$venv = Join-Path $Home2 "venv"
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) {
    & $pyExe @pyArgs -m venv $venv
}
$vpy = Join-Path $venv "Scripts\python.exe"
& $vpy -m pip install --quiet --upgrade pip
& $vpy -m pip install --quiet psutil numpy pandas

Say "4/5  Running the test (about 30 minutes) - please leave the laptop alone, plugged in"
Push-Location $backend
try { & $vpy eval/fault_test.py run --no-score } finally { Pop-Location }

$results = Join-Path $backend "eval\results"
$csv = Get-ChildItem $results -Filter "run_win_*.csv" | Sort-Object LastWriteTime | Select-Object -Last 1
$desk = [Environment]::GetFolderPath("Desktop")
Copy-Item $csv.FullName (Join-Path $desk $csv.Name) -Force
Write-Host "readings saved: $(Join-Path $desk $csv.Name)"

Say "5/5  Scoring with the saved team models (installs the backend packages, trains the models: a few minutes)"
try {
    & $vpy -m pip install --quiet -r (Join-Path $backend "requirements.txt")
    Push-Location $backend
    try {
        & $vpy train_models.py
        & $vpy eval/fault_test.py score $csv.FullName
    } finally { Pop-Location }
    $html = Get-ChildItem $results -Filter "score_*.html" | Sort-Object LastWriteTime | Select-Object -Last 1
    $page = Join-Path $desk "fault_test_results_windows.html"
    Copy-Item $html.FullName $page -Force
    Say "Done. Results page opened. Send back: $($csv.Name) (on the Desktop)"
    Start-Process $page
} catch {
    Say "The test readings are saved, but scoring failed here: $_"
    Say "Send back $($csv.Name) from the Desktop - it can be scored on the Mac."
    Start-Process explorer.exe "/select,`"$(Join-Path $desk $csv.Name)`""
}
