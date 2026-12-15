# Readcrumbs

*Readcrumbs* junta *read* ("leer") y *breadcrumbs* ("migas de pan"): las migas que vas dejando con lo que lees, como en el cuento de Hansel y Gretel. Es un diario de lecturas para la web y para Windows: cada persona tiene su propia biblioteca privada, con los libros que quiere leer, los que está leyendo y los que ha terminado, sus notas del 1 al 5, sus reseñas y sus etiquetas.

También es un **proyecto para aprender**: el código está comentado y la carpeta [`docs/`](docs/) explica cada pieza paso a paso.

## Tecnologías (y por qué)

| Pieza | Tecnología | Qué es | Por qué esta |
|---|---|---|---|
| Base de datos | **PostgreSQL** | Base de datos relacional: tablas, SQL, claves foráneas | Ya la conozco de Arquitectura de Datos y es la más usada en proyectos reales |
| Backend (API) | **Python + FastAPI** | Un framework para crear APIs web: escribes funciones y FastAPI las convierte en rutas HTTP | Ya sé Python; FastAPI es pequeño, moderno y genera documentación interactiva sola |
| Conexión a la BD | **psycopg** | La librería que permite a Python enviar SQL a Postgres | SQL escrito a mano, sin "magia": se ve exactamente qué consulta se ejecuta |
| Contraseñas | **Argon2** | Un algoritmo para guardar contraseñas de forma segura | Es el recomendado hoy para contraseñas |
| Frontend | **HTML + CSS + JavaScript** (sin frameworks) | Lo que ve el navegador | Para entender la base antes de saltar a algo como React |
| Postgres "sin instalar" | **Docker Compose** (opcional) | Arranca Postgres dentro de un contenedor con un solo comando | Evita pelearse con la instalación |
| Publicación | **Render + Neon** (gratis) | Render ejecuta el servidor; Neon guarda la base de datos | Los dos tienen plan gratuito sin caducidad |
| App de escritorio | **Electron** + **electron-updater** | Convierte la web en un programa de Windows que se actualiza solo | Es JavaScript, como el frontend, y las actualizaciones con GitHub Releases son gratis |

## Estructura del proyecto

```
Readcrumbs/
├── db/
│   ├── schema.sql         ← crea las tablas (empieza leyendo esto)
│   └── reset.sql          ← lo borra todo (solo en tu ordenador)
├── backend/
│   ├── requirements.txt   ← librerías de Python necesarias
│   └── app/
│       ├── main.py        ← monta la app: rutas, seguridad, página 404
│       ├── config.py      ← lee la configuración (.env)
│       ├── db.py          ← conexión con Postgres
│       ├── security.py    ← contraseñas, sesiones y cookies
│       ├── ratelimit.py   ← límite de intentos de login
│       ├── schemas.py     ← qué forma tienen los datos que entran y salen
│       └── routes/
│           ├── auth.py    ← registro, entrar, salir, borrar cuenta
│           ├── books.py   ← tu biblioteca
│           └── site.py    ← páginas HTML, robots.txt y sitemap.xml
├── frontend/              ← lo que ve el navegador (HTML, CSS, JS)
├── escritorio/            ← la app de Windows (Electron)
│   ├── package.json       ← versión de la app y configuración del instalador
│   └── src/main.js        ← abre la ventana y busca actualizaciones
├── docs/                  ← guía de aprendizaje paso a paso
├── docker-compose.yml     ← Postgres en Docker (opcional)
├── iniciar.bat            ← doble clic para arrancar todo en tu ordenador
├── iniciar.ps1            ← el script que hace el trabajo (comentado)
├── render.yaml            ← configuración para publicar en Render
└── .env.example           ← plantilla de configuración
```

## Cómo arrancarlo en tu ordenador

### La forma rápida: doble clic en `iniciar.bat`

Solo necesitas tener instalados, una única vez:

- **Python 3.11 o superior** ([descarga](https://www.python.org/downloads/); al instalar, marca *Add python.exe to PATH*).
- **Docker Desktop** ([descarga](https://www.docker.com/products/docker-desktop/)), o un Postgres instalado en tu ordenador.

Después, cada vez que quieras ver la web, haz **doble clic en `iniciar.bat`**. El script:

1. crea el `.env` si no existe;
2. abre Docker Desktop si estaba cerrado y arranca la base de datos;
3. la primera vez, crea el entorno virtual e instala las librerías (tarda un par de minutos; las siguientes veces es inmediato);
4. arranca el servidor y abre http://localhost:8000 en el navegador.

Para pararlo, pulsa `Ctrl + C` en la ventana negra o ciérrala. El código del script está en `iniciar.ps1`, comentado paso a paso.

### A mano, paso a paso

Es lo mismo que hace `iniciar.bat`, por si quieres entender cada paso o algo falla.

#### 1. Base de datos

**Opción A, con Docker** (recomendada). Instala [Docker Desktop](https://www.docker.com/products/docker-desktop/) y, desde la carpeta del proyecto:

```powershell
docker compose up -d
```

**Opción B, Postgres instalado en tu ordenador.** Crea el usuario y la base:

```powershell
psql -U postgres -c "CREATE USER readcrumbs WITH PASSWORD 'readcrumbs';"
psql -U postgres -c "CREATE DATABASE readcrumbs OWNER readcrumbs;"
```

En los dos casos no hace falta crear las tablas: el backend las crea solo la primera vez que arranca.

#### 2. Backend

Estos comandos son para **PowerShell** (la terminal de VS Code en Windows), desde la carpeta del proyecto:

```powershell
Copy-Item .env.example .env          # configuración (no se sube a git)
python -m venv .venv                 # crea un "entorno virtual": un Python aislado para este proyecto
.venv\Scripts\Activate.ps1           # lo activa (verás "(.venv)" al principio de la línea)
pip install -r backend/requirements.txt
uvicorn backend.app.main:app --reload
```

> Si PowerShell dice que "la ejecución de scripts está deshabilitada" al activar el entorno, ejecuta una vez
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` y vuelve a probar.
>
> En macOS/Linux sería `cp .env.example .env` y `source .venv/bin/activate`.

`--reload` hace que el servidor se reinicie solo cada vez que guardas un cambio en el código.

#### 3. Abrir la web

- **La web:** http://localhost:8000
- **La API documentada (puedes probarla desde el navegador):** http://localhost:8000/docs

## Publicarla en internet (gratis)

Paso a paso en [docs/05-publicar-en-internet.md](docs/05-publicar-en-internet.md).

## La app de escritorio

Cómo probarla, compilar el instalador y publicar versiones que se actualizan solas: [docs/07-app-de-escritorio.md](docs/07-app-de-escritorio.md).

## Guía de aprendizaje

0. [Cómo funciona todo junto](docs/00-como-funciona.md)
1. [La base de datos](docs/01-base-de-datos.md)
2. [El backend con FastAPI](docs/02-backend.md)
3. [El frontend](docs/03-frontend.md)
4. [Cuentas y seguridad](docs/04-cuentas-y-seguridad.md)
5. [Publicar en internet y aparecer en Google](docs/05-publicar-en-internet.md)
6. [Ejercicios y siguientes pasos](docs/06-siguientes-pasos.md)
7. [La app de escritorio](docs/07-app-de-escritorio.md)
