# One-command labelled fault test for Windows (about 75 minutes). Run in PowerShell:
#   powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/samK777/hpe-workload-behavior-analyzer/main/backend/eval/run_windows.ps1 | iex"
# When C: is full, keep everything on another drive, here D: (folder D:\hpe-fault-test):
#   powershell -ExecutionPolicy Bypass -c "Set-Item env:FAULT_TEST_DRIVE D; irm https://raw.githubusercontent.com/samK777/hpe-workload-behavior-analyzer/main/backend/eval/run_windows.ps1 | iex"
# It downloads the backend into %USERPROFILE%\hpe-fault-test, sets up Python packages in its own folder, checks that
# uploading to Supabase works and that the laptop can carry the heaviest load (if not, it stops there), runs the test, uploads the readings, scores them with the team
# models and opens a results page.
# Every network step is retried. Readings are saved as they are taken, so whatever was collected is kept and
# uploaded even if something fails later. It changes no system settings.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"          # makes downloads much faster in Windows PowerShell 5.1
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$env:PYTHONUTF8 = "1"                             # names with accents or other scripts in the user folder are fine
$Branch = if ($env:FAULT_TEST_BRANCH) { $env:FAULT_TEST_BRANCH } else { "main" }    # another branch only for the automatic checks
$Zip    = "https://codeload.github.com/samK777/hpe-workload-behavior-analyzer/zip/refs/heads/$Branch"
$Drive  = "$env:FAULT_TEST_DRIVE".Trim().TrimEnd(":", "\").ToUpper()
$MinFree = if ($env:FAULT_TEST_MIN_FREE_GB) { [double]$env:FAULT_TEST_MIN_FREE_GB } else { 5 }    # another amount only for the automatic checks
if ($Drive) {
    if ($Drive -notmatch "^[A-Z]$" -or -not (Test-Path "${Drive}:\")) { Write-Host "There is no drive $Drive on this laptop. Nothing was started." -ForegroundColor Yellow; return }
    $Work = "${Drive}:\hpe-fault-test"
    $Desk = $Work                                   # the copies stay on that drive too
} else {
    $Work = Join-Path $env:USERPROFILE "hpe-fault-test"
    $Desk = [Environment]::GetFolderPath("Desktop")
}
if (-not $Desk) { $Desk = $Work }                   # no Desktop folder found: keep the copies next to the data
$Log    = Join-Path $Work "run_log.txt"

function Say($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Retry([string]$what, [scriptblock]$block, [int]$tries = 4) {
    for ($i = 1; $i -le $tries; $i++) {
        try {
            $global:LASTEXITCODE = 0
            & $block
            if ($LASTEXITCODE -ne 0) { throw "exit code $LASTEXITCODE" }
            return
        } catch {
            if ($i -eq $tries) { throw "$what failed after $tries tries: $_" }
            $wait = [Math]::Min(10 * [Math]::Pow(2, $i - 1), 120)
            Write-Host "  $what failed ($_); retrying in $wait s" -ForegroundColor Yellow
            Start-Sleep -Seconds $wait
        }
    }
}

function FreeGB([string]$letter) { [Math]::Round(([IO.DriveInfo]$letter).AvailableFreeSpace / 1GB, 1) }
$on = $Work.Substring(0, 1)
$free = FreeGB $on
if ($free -lt $MinFree) {
    Say "Not enough free space on ${on}: ($free GB free, $MinFree GB needed), so the test was NOT started"
    $other = [IO.DriveInfo]::GetDrives() | Where-Object { $_.DriveType -eq "Fixed" -and $_.IsReady -and $_.AvailableFreeSpace -ge $MinFree * 1GB } |
             Sort-Object AvailableFreeSpace | Select-Object -Last 1
    if ($other) {
        $o = $other.Name.Substring(0, 1)
        Write-Host "Drive ${o}: has room. Run this instead:" -ForegroundColor Yellow
        Write-Host "powershell -ExecutionPolicy Bypass -c `"Set-Item env:FAULT_TEST_DRIVE $o; irm https://raw.githubusercontent.com/samK777/hpe-workload-behavior-analyzer/main/backend/eval/run_windows.ps1 | iex`""
    } else { Write-Host "Free some space and run the same command again." -ForegroundColor Yellow }
    return
}
New-Item -ItemType Directory -Force -Path $Work | Out-Null
if ($Drive) {                                       # temporary files and pip's downloads go there as well, for this window only
    $env:TEMP = $env:TMP = Join-Path $Work "temp"
    $env:PIP_CACHE_DIR = Join-Path $Work "pip-cache"
    New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null
}
try { Start-Transcript -Path $Log -Append | Out-Null } catch {}

try {
    Say "1/7  Finding Python"
    $pyExe = $null; $pyArgs = @()
    # prefer versions every package has Windows wheels for; any Python 3.9+ still works for the test itself
    foreach ($c in @(@("py", "-3.12"), @("py", "-3.11"), @("py", "-3.13"), @("py", "-3.10"), @("py", "-3"), @("python"))) {
        # 64-bit Intel/AMD builds only: the others lack ready-made packages
        try { $v = & $c[0] @($c | Select-Object -Skip 1) -c "import sys, struct, platform; print('Python', sys.version.split()[0], struct.calcsize('P') * 8, platform.machine())" 2>&1
              if ("$v" -match "Python 3\.(\d+)\S* 64 AMD64" -and [int]$Matches[1] -ge 9) { $pyExe = $c[0]; $pyArgs = @($c | Select-Object -Skip 1); break } } catch {}
    }
    if (-not $pyExe) {
        Say "Python 3.9+ not found - downloading a private copy of Python 3.12 (about 15 MB, nothing is installed on the laptop)"
        # the Python project's own no-install package: only unpacked into $Work, so no installer can fail or ask for rights
        $pyHome = Join-Path $Work "python312"
        $pyExe = Join-Path $pyHome "tools\python.exe"; $pyArgs = @()
        Retry "Python download" {
            $pyZip = Join-Path $Work "python312.zip"
            Invoke-WebRequest -UseBasicParsing -Uri "https://www.nuget.org/api/v2/package/python/3.12.10" -OutFile $pyZip -TimeoutSec 300
            if (Test-Path $pyHome) { Remove-Item -Recurse -Force $pyHome }
            Expand-Archive -Path $pyZip -DestinationPath $pyHome -Force
            $sig = Get-AuthenticodeSignature $pyExe
            if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch "Python Software Foundation") { throw "the Python signature is not valid" }
            & $pyExe -c "import venv, ssl, ctypes"
        }
    }
    Write-Host "using: $pyExe $pyArgs"

    Say "2/7  Downloading the test (team repo, branch $Branch)"
    $zipFile = Join-Path $Work "code.zip"
    Retry "Download" { Invoke-WebRequest -UseBasicParsing -Uri $Zip -OutFile $zipFile -TimeoutSec 300 }
    $src = Join-Path $Work "code"
    if (Test-Path $src) { Remove-Item -Recurse -Force $src }
    Expand-Archive -Path $zipFile -DestinationPath $src -Force
    $backend = Get-ChildItem -Path $src -Directory | ForEach-Object { Join-Path $_.FullName "backend" } | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $backend) { throw "backend folder not found in the download" }

    Say "3/7  Installing psutil, numpy, pandas, python-dotenv (in $Work\venv only)"
    $venv = Join-Path $Work "venv"
    $vpy = Join-Path $venv "Scripts\python.exe"
    if (Test-Path $vpy) {                          # left half-built by an earlier run that was stopped: start again
        $ok = $false
        try { & $vpy -m pip --version | Out-Null; $ok = ($LASTEXITCODE -eq 0) } catch {}
        if (-not $ok) { Remove-Item -Recurse -Force $venv }
    }
    if (-not (Test-Path $vpy)) { Retry "Creating the venv" { & $pyExe @pyArgs -m venv $venv } 2 }
    Retry "pip upgrade" { & $vpy -m pip install --quiet --disable-pip-version-check --upgrade pip }
    Retry "Installing packages" { & $vpy -m pip install --quiet --disable-pip-version-check psutil numpy pandas python-dotenv }
} catch {
    Say "Setup failed before the test started: $_"
    Write-Host "Nothing was measured. Check the internet connection and run the same command again. Log: $Log" -ForegroundColor Yellow
    try { Stop-Transcript | Out-Null } catch {}
    return
}

Write-Host "everything is kept in $Work ($free GB free at the start)"

Say "4/7  Checking that uploading to Supabase works, then 20 seconds of the heaviest load"
$canUpload = $false
Push-Location $backend
try { & $vpy eval/fault_test.py check-upload; $canUpload = ($LASTEXITCODE -eq 0) } catch { Write-Host "upload check: $_" -ForegroundColor Yellow }
finally { Pop-Location }
if (-not $canUpload) {
    Say "The upload to Supabase does not work (reason above), so the test was NOT started"
    Write-Host "Nothing was measured and no time was lost. Check the internet connection and run the same command again. Log: $Log" -ForegroundColor Yellow
    try { Stop-Transcript | Out-Null } catch {}
    return
}
Write-Host "  the upload works, trying the heaviest load" -ForegroundColor Green
$canLoad = $false
Push-Location $backend
try { & $vpy eval/fault_test.py check-load; $canLoad = ($LASTEXITCODE -eq 0) } catch { Write-Host "load check: $_" -ForegroundColor Yellow }
finally { Pop-Location }
if (-not $canLoad) {
    $sys = $env:SystemDrive.Substring(0, 1)
    Say "This laptop cannot run the heaviest load right now (reason above), so the test was NOT started"
    Write-Host "Nothing was measured and no time was lost. Close other apps and free a few GB on ${sys}: ($(FreeGB $sys) GB free now; Windows needs room there when memory fills up), then run the same command again. Log: $Log" -ForegroundColor Yellow
    try { Stop-Transcript | Out-Null } catch {}
    return
}
Write-Host "  the load works, starting the test" -ForegroundColor Green

Say "5/7  Running the test (about 65 minutes, with checkpoints) - leave the laptop alone, plugged in. Downloads up to about 840 MB for the network test"
$results = Join-Path $backend "eval\results"
$statusFile = Join-Path $results "last_status.json"
for ($run = 1; $run -le 2; $run++) {                # if the test cannot even start, it is tried once more
    if (Test-Path $statusFile) { Remove-Item $statusFile -Force }
    Push-Location $backend
    try { & $vpy eval/fault_test.py run --no-score --upload } catch { Write-Host "test stopped: $_" -ForegroundColor Yellow }
    finally { Pop-Location }
    if (Test-Path $statusFile) { break }
    if ($run -eq 1) { Write-Host "  the test did not start properly; trying again in 30 s" -ForegroundColor Yellow; Start-Sleep 30 }
}
$status = $null
if (Test-Path $statusFile) { $status = Get-Content $statusFile -Raw | ConvertFrom-Json }
$csv = Get-ChildItem $results -Filter "run_win_*.csv" -ErrorAction SilentlyContinue |
       Where-Object { $_.Name -notmatch "_round\d" } | Sort-Object LastWriteTime | Select-Object -Last 1
if (-not $csv) {
    Say "FAILED: no readings could be collected. Log: $Log"
    try { Stop-Transcript | Out-Null } catch {}
    return
}
$deskCsv = Join-Path $Desk $csv.Name
Copy-Item $csv.FullName $deskCsv -Force

Say "6/7  Making sure everything is uploaded"
if (-not $status -or -not $status.all_uploaded) {
    $again = @($csv.FullName) + @(Get-ChildItem $results -Filter "*_machine.json" | Sort-Object LastWriteTime | Select-Object -Last 1 | ForEach-Object { $_.FullName })
    Push-Location $backend
    try { & $vpy eval/fault_test.py upload @again } catch { Write-Host "upload problem: $_" -ForegroundColor Yellow }
    finally { Pop-Location }
    # count it as uploaded only if this second pass said so
    $uploadedNow = ($LASTEXITCODE -eq 0)
} else { $uploadedNow = $true }

Say "7/7  Scoring with the team models (installs the backend packages and trains the models: a few minutes)"
$page = $null; $noScore = ""
try {
    Retry "Installing backend packages" { & $vpy -m pip install --quiet --disable-pip-version-check -r (Join-Path $backend "requirements.txt") }
    Push-Location $backend
    try {
        Retry "Training the models" { & $vpy train_models.py } 2
        Retry "Scoring" { & $vpy eval/fault_test.py score --no-open $csv.FullName } 2
    } finally { Pop-Location }
    $html = Get-ChildItem $results -Filter "score_*.html" | Sort-Object LastWriteTime | Select-Object -Last 1
    $page = Join-Path $Desk "fault_test_results_windows.html"
    Copy-Item $html.FullName $page -Force
    Push-Location $backend
    try { & $vpy eval/fault_test.py upload $html.FullName } catch {} finally { Pop-Location }
} catch { $noScore = "$_"; Write-Host "scoring skipped: $_" -ForegroundColor Yellow }

# ---------- final summary ----------
$steps = if ($status) { "$($status.steps_done) of $($status.steps_total) steps, $($status.readings) readings" } else { "readings saved" }
$sent = "NOT uploaded (reason shown above) - send $($csv.Name) from the Desktop by hand"
if ($uploadedNow) { $sent = "uploaded to Supabase on the second try (fault-test-results/windows)" }
if ($status -and $status.all_uploaded) { $sent = "uploaded to Supabase (fault-test-results/windows)" }
if ($status -and $status.complete -and -not $page) {
    Write-Host "`n==================================================" -ForegroundColor Yellow
    Write-Host " TEST FINISHED, BUT NOT SCORED: $steps" -ForegroundColor Yellow
    Write-Host "   - $noScore" -ForegroundColor Yellow
    Write-Host " The readings are complete and can be scored on another computer; no need to run the test again. Data: $sent" -ForegroundColor Yellow
    Write-Host "==================================================" -ForegroundColor Yellow
} elseif ($status -and $status.complete) {
    Write-Host "`n==================================================" -ForegroundColor Green
    Write-Host " FINISHED SUCCESSFULLY: $steps" -ForegroundColor Green
    if ($env:FAULT_TEST_SHORT -eq "1" -and -not $env:FAULT_TEST_SUPABASE_URL) { $sent = "short check, nothing uploaded" }
    Write-Host " Data: $sent" -ForegroundColor Green
    Write-Host "==================================================" -ForegroundColor Green
} else {
    Write-Host "`n==================================================" -ForegroundColor Yellow
    Write-Host " FINISHED WITH PROBLEMS: $steps" -ForegroundColor Yellow
    if ($status) { foreach ($e in $status.errors) { Write-Host "   - $e" -ForegroundColor Yellow } }
    Write-Host " Everything collected was kept. Data: $sent" -ForegroundColor Yellow
    Write-Host "==================================================" -ForegroundColor Yellow
}
Write-Host "Copies in ${Desk}: $($csv.Name)$(if ($page) { ', fault_test_results_windows.html' }). Log: $Log"
try { if ($page) { Start-Process $page } else { Start-Process explorer.exe "/select,`"$deskCsv`"" } } catch {}
try { Stop-Transcript | Out-Null } catch {}
