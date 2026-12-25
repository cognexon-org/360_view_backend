# Runs the studio, the backend and the file store together on one address. Used by start.bat, share.bat and stop.bat.
param([string]$Action = 'start')
Set-Location (Split-Path $PSScriptRoot -Parent)

function Fail([string]$Text) { Write-Host ''; Write-Host $Text -ForegroundColor Yellow; exit 1 }
function New-Secret {
    $bytes = New-Object byte[] 24
    $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $random.GetBytes($bytes)
    return (($bytes | ForEach-Object { $_.ToString('x2') }) -join '')
}
function Get-Setting([string]$Name) {
    $found = @(Get-Content '.env' | Where-Object { $_ -match "^$Name=" })
    if ($found.Count -eq 0) { return '' }
    return ($found[-1] -replace "^$Name=", '').Trim()
}
# The version of the studio in a folder, or 0.0.0 when the folder is not the studio.
function Get-StudioVersion([string]$Folder) {
    $file = Join-Path $Folder 'package.json'
    if (Test-Path -LiteralPath $file) {
        $text = Get-Content -LiteralPath $file -Raw
        if ($text -match '"propertytour360-designer-studio"' -and $text -match '"version":\s*"(\d+\.\d+\.\d+)') { return [version]$Matches[1] }
    }
    return [version]'0.0.0'
}
# Older copies often sit in the same place, so take the newest. The nearest wins when two are the same.
function Find-Studio {
    $best = [version]'0.0.0'
    $newest = ''
    foreach ($base in @('..', (Join-Path '..' '..'))) {
        foreach ($outer in @(Get-ChildItem -LiteralPath $base -Directory -Filter 'Designer_Studio*' -ErrorAction SilentlyContinue)) {
            $folders = @($outer) + @(Get-ChildItem -LiteralPath $outer.FullName -Directory -Filter 'Designer_Studio*' -ErrorAction SilentlyContinue)
            foreach ($folder in $folders) {
                $version = Get-StudioVersion $folder.FullName
                if ($version -gt $best) { $best = $version; $newest = $folder.FullName }
            }
        }
    }
    return $newest
}
function Get-LanAddress {
    # Asks the system which card leads to the internet. Nothing is sent.
    try {
        $probe = New-Object System.Net.Sockets.UdpClient
        $probe.Connect('1.1.1.1', 53)
        $address = $probe.Client.LocalEndPoint.Address.ToString()
        $probe.Close()
        return $address
    } catch { return '' }
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Fail 'Docker is not installed. Install Docker Desktop from https://www.docker.com/products/docker-desktop and run this again.' }
docker info *> $null
if ($LASTEXITCODE -ne 0) { Fail 'Docker is not running. Open Docker Desktop, wait until it says it is running, and run this again.' }
docker compose version *> $null
if ($LASTEXITCODE -ne 0) { Fail 'This Docker is too old. Update Docker Desktop and run this again.' }

if (-not (Test-Path '.env')) {
    $text = [System.IO.File]::ReadAllText((Join-Path (Get-Location) '.env.example'))
    foreach ($name in @('JWT_SECRET', 'OTP_SECRET', 'VISION_SHARED_SECRET', 'MINIO_ROOT_PASSWORD')) {
        $text = [regex]::Replace($text, "(?m)^$name=[^\r\n]*", ($name + '=' + (New-Secret)))
    }
    [System.IO.File]::WriteAllText((Join-Path (Get-Location) '.env'), $text)
    Write-Host 'Made .env with new passwords.'
}
if (-not $env:STUDIO_FOLDER) {
    $env:STUDIO_FOLDER = Find-Studio
    if ($Action -ne 'stop') {
        if (-not $env:STUDIO_FOLDER) { Fail 'The studio folder was not found. Unzip Designer_Studio next to this folder and run this again.' }
        # 4.0.1 is the first studio that can share this address.
        if ((Get-StudioVersion $env:STUDIO_FOLDER) -lt [version]'4.0.1') { Fail "Only an older studio was found, in $env:STUDIO_FOLDER. This needs studio 4.0.1 or newer. Unzip the new one next to this folder and run this again." }
    }
}
if (-not $env:STUDIO_FOLDER) { $env:STUDIO_FOLDER = '.' }  # stopping works without it
if ($Action -ne 'stop') {
    if (-not (Test-Path -LiteralPath (Join-Path $env:STUDIO_FOLDER 'package.json'))) { Fail "There is no studio in $env:STUDIO_FOLDER. Correct STUDIO_FOLDER, or leave it out to let this file find the studio." }
    Write-Host "Studio folder: $env:STUDIO_FOLDER"
}
if (-not $env:PT360_PORT) { $env:PT360_PORT = Get-Setting 'PT360_PORT' }
if (-not $env:PT360_PORT) { $env:PT360_PORT = '8088' }
$port = $env:PT360_PORT
$compose = @('compose', '-f', 'docker-compose.yml', '-f', 'docker-compose.all.yml')
if ($env:PT360_GPU -eq '1' -or (Get-Setting 'PT360_GPU') -eq '1') { $compose += @('-f', 'docker-compose.gpu.yml') }
$share = @('--profile', 'share')

if ($Action -eq 'stop') {
    & docker @compose @share down
    if ($LASTEXITCODE -eq 0) { Write-Host 'Stopped. Your projects are kept for next time.' }
    exit $LASTEXITCODE
}
if ($Action -ne 'start' -and $Action -ne 'share') { Fail 'Use start, share or stop.' }

# A public link from an earlier "share" must not stay open unnoticed.
if ($Action -ne 'share') { & docker @compose @share rm -sf tunnel *> $null }
Write-Host 'Starting. The first time downloads about 2 GB, so it can take a while.'
if ($Action -eq 'share') { & docker @compose @share up -d --build } else { & docker @compose up -d --build }
if ($LASTEXITCODE -ne 0) { Fail 'Something did not start. The lines above say what. If the port is in use, put PT360_PORT=8090 in the .env file and run this again.' }

$ready = $false
for ($i = 0; $i -lt 90 -and -not $ready; $i++) {
    try { $ready = (Invoke-WebRequest -Uri "http://localhost:$port/health" -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200 } catch { Start-Sleep -Seconds 2 }
}
if (-not $ready) { Fail 'It started, but does not answer yet. See why with: docker compose -p pt360 logs api vision gateway' }

Write-Host ''
Write-Host 'Ready.' -ForegroundColor Green
Write-Host "  On this computer:  http://localhost:$port"
$lan = Get-LanAddress
if ($lan) {
    Write-Host "  On the same Wi-Fi: http://${lan}:$port"
    Write-Host "  In the phone app:  type ${lan}:$port as the server address"
}
if ((Get-Setting 'DEV_OTP_EXPOSE') -eq 'true') { Write-Host 'Sign in with any mobile number. This is a test set-up, so the code appears on the screen.' }

if ($Action -eq 'share') {
    $link = ''
    for ($i = 0; $i -lt 45 -and -not $link; $i++) {
        $log = (& docker @compose @share logs --no-color tunnel 2>$null) -join "`n"
        $found = [regex]::Matches($log, 'https://[a-z0-9-]+\.trycloudflare\.com')
        if ($found.Count -gt 0) { $link = $found[$found.Count - 1].Value } else { Start-Sleep -Seconds 2 }
    }
    Write-Host ''
    if ($link) {
        Write-Host "  Public link:       $link" -ForegroundColor Green
        Write-Host 'It works while this computer is on, and changes each time you share.'
        Write-Host 'Anyone with the link can sign in, because the code appears on the screen. Use it with sample data only.'
    } else {
        Write-Host 'The public link did not come up. The tunnel says:'
        & docker @compose @share logs --no-color --tail 5 tunnel
    }
} elseif (-not $env:PT360_NO_BROWSER) { Start-Process "http://localhost:$port" }
