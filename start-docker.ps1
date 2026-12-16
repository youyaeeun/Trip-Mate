$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw 'Docker Desktop을 설치하고 PowerShell을 다시 열어 주세요.'
}
docker info --format '{{.OSType}}'
if ($LASTEXITCODE -ne 0) { throw 'Docker Desktop을 실행하고 엔진 시작을 기다려 주세요.' }
if (-not (Test-Path -LiteralPath 'server/.env')) {
    Copy-Item -LiteralPath 'server/.env.example' -Destination 'server/.env'
}
docker compose up -d --build --wait
if ($LASTEXITCODE -ne 0) { throw '컨테이너 시작 실패. docker compose logs --tail 80 명령으로 확인하세요.' }
$tripHealth = Invoke-RestMethod 'http://127.0.0.1:8000/health'
if ($tripHealth.database -ne 'postgresql') {
    throw '8000 포트에서 PostgreSQL 서버를 확인하지 못했습니다.'
}
Write-Host 'Trip Mate 실행 완료. http://127.0.0.1:8000/docs'
