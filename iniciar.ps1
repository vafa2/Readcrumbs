# =====================================================================
#  Readcrumbs · arrancar todo en tu ordenador con un solo paso
# =====================================================================
#  No hace falta ejecutar este archivo a mano: haz doble clic en
#  iniciar.bat, que lo llama por ti.
#
#  Qué hace, en orden:
#    1. Crea el fichero .env (la configuración) si todavía no existe.
#    2. Arranca la base de datos: con Docker si lo tienes, o comprueba
#       que tu Postgres instalado está encendido.
#    3. Crea el entorno virtual .venv e instala las librerías la primera
#       vez (y otra vez si cambia backend/requirements.txt).
#    4. Arranca el servidor y abre la web en el navegador.
#
#  Para pararlo: pulsa Ctrl + C en la ventana, o ciérrala.
# =====================================================================

# Comprobamos a mano si cada paso ha ido bien ($LASTEXITCODE) y paramos
# con un mensaje claro si algo falla.
$ErrorActionPreference = "Continue"
$url = "http://localhost:8000"

# Trabajamos siempre desde la carpeta del proyecto, la abras desde donde la abras.
Set-Location -Path $PSScriptRoot

function Paso($texto)  { Write-Host "`n> $texto" -ForegroundColor Cyan }
function Fallo($texto) {
    Write-Host "`n$texto" -ForegroundColor Red
    Read-Host "Pulsa Enter para cerrar"
    exit 1
}

# ¿Hay algo escuchando en este puerto de tu ordenador? (sirve para saber
# si Postgres o el servidor ya están encendidos)
function PuertoAbierto([int]$puerto) {
    $cliente = New-Object System.Net.Sockets.TcpClient
    try {
        $intento = $cliente.BeginConnect("127.0.0.1", $puerto, $null, $null)
        return $intento.AsyncWaitHandle.WaitOne(500) -and $cliente.Connected
    } catch { return $false } finally { $cliente.Close() }
}

Write-Host "Readcrumbs · arrancando" -ForegroundColor Yellow

if (PuertoAbierto 8000) {
    Write-Host "Readcrumbs ya está en marcha. Abro el navegador."
    Start-Process $url
    exit 0
}

# ---------------------------------------------------------------------
# 1. Configuración
# ---------------------------------------------------------------------
if (-not (Test-Path ".env")) {
    Paso "Creando .env a partir de .env.example"
    Copy-Item ".env.example" ".env"
}

# ---------------------------------------------------------------------
# 2. Base de datos
# ---------------------------------------------------------------------
$hayDocker = [bool](Get-Command docker -ErrorAction SilentlyContinue)

if ($hayDocker) {
    Paso "Comprobando que Docker Desktop está abierto"
    docker info *> $null
    if ($LASTEXITCODE -ne 0) {
        $dockerDesktop = Join-Path $Env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
        if (Test-Path $dockerDesktop) {
            Write-Host "  Docker no estaba abierto: lo abro y espero a que esté listo (puede tardar un minuto)..."
            Start-Process $dockerDesktop
        } else {
            Fallo "Docker está instalado pero no responde. Abre Docker Desktop y vuelve a ejecutar iniciar.bat."
        }
        $listo = $false
        for ($i = 0; $i -lt 60; $i++) {
            Start-Sleep -Seconds 2
            docker info *> $null
            if ($LASTEXITCODE -eq 0) { $listo = $true; break }
        }
        if (-not $listo) { Fallo "Docker no ha arrancado a tiempo. Ábrelo a mano y vuelve a probar." }
    }

    Paso "Arrancando la base de datos (docker compose up -d)"
    docker compose up -d
    if ($LASTEXITCODE -ne 0) { Fallo "No se ha podido arrancar la base de datos con Docker." }

    # pg_isready es una herramienta de Postgres que dice si ya acepta conexiones.
    Write-Host "  Esperando a que Postgres acepte conexiones..."
    $listo = $false
    for ($i = 0; $i -lt 30; $i++) {
        docker compose exec -T db pg_isready -U readcrumbs *> $null
        if ($LASTEXITCODE -eq 0) { $listo = $true; break }
        Start-Sleep -Seconds 1
    }
    if (-not $listo) { Fallo "Postgres no responde. Mira los mensajes con: docker compose logs db" }
} elseif (PuertoAbierto 5432) {
    Paso "Docker no está instalado, pero hay un Postgres encendido en el puerto 5432: uso ese"
} else {
    Fallo ("No encuentro la base de datos.`n" +
           "Instala Docker Desktop (https://www.docker.com/products/docker-desktop/)`n" +
           "o enciende tu Postgres instalado, y vuelve a ejecutar iniciar.bat.")
}

# ---------------------------------------------------------------------
# 3. Entorno virtual de Python y librerías
# ---------------------------------------------------------------------
$python = ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
        Fallo "No encuentro Python. Instálalo desde https://www.python.org/downloads/ (marca 'Add python.exe to PATH')."
    }
    Paso "Creando el entorno virtual .venv (solo la primera vez)"
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { Fallo "No se ha podido crear el entorno virtual." }
}

# Reinstalamos las librerías solo si requirements.txt ha cambiado desde la
# última vez. Para saberlo, dejamos una "marca" dentro de .venv.
$requisitos = "backend\requirements.txt"
$marca = ".venv\.requisitos-instalados"
if (-not (Test-Path $marca) -or ((Get-Item $requisitos).LastWriteTime -gt (Get-Item $marca).LastWriteTime)) {
    Paso "Instalando las librerías de Python"
    & $python -m pip install --disable-pip-version-check -q -r $requisitos
    if ($LASTEXITCODE -ne 0) { Fallo "Ha fallado la instalación de librerías." }
    New-Item -ItemType File -Path $marca -Force | Out-Null
}

# ---------------------------------------------------------------------
# 4. Servidor y navegador
# ---------------------------------------------------------------------
# Abrimos el navegador "en segundo plano" en cuanto el servidor responda,
# porque el servidor se queda ocupando esta ventana.
Start-Job -ScriptBlock {
    param($url)
    for ($i = 0; $i -lt 60; $i++) {
        try {
            Invoke-WebRequest -Uri "$url/robots.txt" -UseBasicParsing -TimeoutSec 2 | Out-Null
            Start-Process $url
            return
        } catch { Start-Sleep -Seconds 1 }
    }
} -ArgumentList $url | Out-Null

Paso "Arrancando Readcrumbs en $url  (Ctrl + C para parar)"
& $python -m uvicorn backend.app.main:app --reload
