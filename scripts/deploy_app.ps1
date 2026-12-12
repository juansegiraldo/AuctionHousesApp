# Publica la app (data/gold/app) en Vercel, detrás de la contraseña de
# deploy/vercel/middleware.js. Correr después de build_artifact.
# La primera vez: npx vercel login, y la contraseña en el env APP_PASSWORD del proyecto.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$site = Join-Path $root 'deploy\vercel'
$pub = Join-Path $site 'public'
if (-not (Test-Path (Join-Path $root 'data\gold\app\index.html'))) { throw 'Falta data/gold/app: corre build_artifact primero.' }
if (Test-Path $pub) { Remove-Item $pub -Recurse -Force }
New-Item -ItemType Directory $pub | Out-Null
Copy-Item (Join-Path $root 'data\gold\app\*') $pub
Push-Location $site
# vercel escribe el progreso por stderr; con 'Stop' PowerShell 5.1 lo toma como fallo.
$ErrorActionPreference = 'Continue'
try { npx --yes vercel deploy --prod --yes } finally { Pop-Location }
if ($LASTEXITCODE -ne 0) { throw "vercel deploy fallo ($LASTEXITCODE)" }
