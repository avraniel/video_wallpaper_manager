$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$target = Join-Path $PSScriptRoot 'mpv_bundle'
if (Test-Path (Join-Path $target 'mpv.exe')) { Write-Host 'MPV present'; exit 0 }
$headers = @{ 'User-Agent' = 'VideoWallpaperManager-Builder' }
$tmp = Join-Path $env:TEMP ('vwm-mpv-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
  $release = Invoke-RestMethod -Uri 'https://api.github.com/repos/shinchiro/mpv-winbuild-cmake/releases/latest' -Headers $headers
  $asset = $release.assets | Where-Object { $_.name -match '(?i)(x86_64|x64|64bit)' -and $_.name -match '(?i)\.(zip|7z)$' -and $_.name -notmatch '(?i)(dev|debug|sdk|source)' } | Sort-Object @{Expression={if ($_.name -match '(?i)\.zip$') {0} else {1}}} | Select-Object -First 1
  if (-not $asset) { throw 'No compatible MPV archive found' }
  $archive = Join-Path $tmp $asset.name
  Invoke-WebRequest -Uri $asset.browser_download_url -Headers $headers -OutFile $archive
  if ((Get-Item $archive).Length -lt 1000000) { throw 'Download unexpectedly small' }
  $unpack = Join-Path $tmp 'unpack'
  New-Item -ItemType Directory -Path $unpack | Out-Null
  if ($asset.name -match '(?i)\.zip$') { Expand-Archive -LiteralPath $archive -DestinationPath $unpack }
  else {
    $seven = Get-Command 7z.exe -ErrorAction SilentlyContinue
    if (-not $seven) { foreach ($path in @("$env:ProgramFiles\7-Zip\7z.exe", "${env:ProgramFiles(x86)}\7-Zip\7z.exe")) { if (Test-Path $path) { $seven = @{Source=$path}; break } } }
    if (-not $seven) { throw '7-Zip required for 7z archives. Install 7-Zip and retry.' }
    & $seven.Source x "-o$unpack" -y $archive | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Extraction failed' }
  }
  $found = Get-ChildItem $unpack -Recurse -File -Filter mpv.exe | Select-Object -First 1
  if (-not $found) { throw 'No mpv.exe in archive' }
  New-Item -ItemType Directory -Force -Path $target | Out-Null
  Copy-Item -Path (Join-Path $found.DirectoryName '*') -Destination $target -Recurse -Force
  if (-not (Test-Path (Join-Path $target 'mpv.exe'))) { throw 'MPV copy failed' }
  Write-Host ('MPV ready: ' + $release.html_url)
} catch { Write-Host ('MPV setup failed: ' + $_.Exception.Message) -ForegroundColor Red; exit 1 }
finally { Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue }
