# Windows. Downloads the project into your user folder and starts it. Paste this into PowerShell:
#   irm https://raw.githubusercontent.com/samK777/hpe-workload-behavior-analyzer/main/install.ps1 | iex
# Run it again to get the newest version. Everything stays in that one folder; delete the folder to remove it.
& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'          # the progress bar makes the download many times slower
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $name = 'hpe-workload-behavior-analyzer'
    $branch = if ($env:WBA_BRANCH) { $env:WBA_BRANCH } else { 'main' }
    $folder = if ($env:WBA_FOLDER) { $env:WBA_FOLDER } else { Join-Path $HOME $name }
    $temp = Join-Path ([IO.Path]::GetTempPath()) ("wba" + [Guid]::NewGuid().ToString('N').Substring(0, 8))
    try {
        if (Test-Path (Join-Path $folder '.git')) {
            Write-Host "> Using your own copy in $folder"
        } else {
            Write-Host "> Downloading the project to $folder"
            New-Item -ItemType Directory -Force $temp, $folder | Out-Null
            $zip = Join-Path $temp 'p.zip'
            foreach ($try in 1..3) {
                try { Invoke-WebRequest -UseBasicParsing "https://codeload.github.com/samK777/$name/zip/refs/heads/$branch" -OutFile $zip; break }
                catch { if ($try -eq 3) { throw 'The download did not work. Check the internet connection and try again.' }; Start-Sleep (3 * $try) }
            }
            # unpacked as a whole first, so a broken download never leaves half a project behind
            Expand-Archive $zip (Join-Path $temp 'x') -Force
            $new = (Get-ChildItem (Join-Path $temp 'x') -Directory | Select-Object -First 1).FullName
            Copy-Item (Join-Path $new '*') $folder -Recurse -Force
        }
    } catch {
        Write-Host "`n$($_.Exception.Message)" -ForegroundColor Yellow
        $global:LASTEXITCODE = 1
        return
    } finally {
        if (Test-Path $temp) { Remove-Item $temp -Recurse -Force }
    }
    Write-Host '> Next time, double-click start.bat in that folder'
    & (Join-Path $folder 'start.bat') @args
} @args
