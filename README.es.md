<div align="center">

<img src="frontend/assets/img/icon-192.png" width="88" alt="Logo de Readcrumbs">

# Readcrumbs

**Un diario de lecturas para la web y Windows.**
Apunta lo que lees, guarda notas y citas, y descubre qué se está leyendo ahora mismo.

[**Abrir la web**](https://readcrumbs-cakz.onrender.com) · [Descargar para Windows](https://readcrumbs-cakz.onrender.com/descargar) · [Read in English](README.md)

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Electron](https://img.shields.io/badge/Electron-47848F?logo=electron&logoColor=white)

</div>

---

El nombre junta *read* ("leer") y *breadcrumbs* ("migas de pan"): las migas que vas dejando con cada libro, como en el cuento de Hansel y Gretel. Readcrumbs guarda ese camino por ti, desde los libros que quieres leer hasta las páginas que has leído hoy.

## Capturas

| Inicio | Biblioteca |
|---|---|
| ![Inicio: lo más leído ahora](docs/screenshots/home.png) | ![Estanterías de la biblioteca y reto del año](docs/screenshots/library.png) |
| **Ficha del libro** | **Diario** |
| ![Ficha de un libro con nota y notas](docs/screenshots/book.png) | ![Diario de lectura con calendario](docs/screenshots/journal.png) |

## Funciones

- **Inicio.** Los libros más leídos hoy, esta semana, este mes, este año o de siempre, con datos reales de [Open Library](https://openlibrary.org). Explora por etiquetas como Fantasía, Thriller o Poesía, ordenadas por más leídos o mejor valorados.
- **Para ti.** Recomendaciones con su porcentaje de afinidad y el porqué de cada una.
- **Amigos.** Qué están leyendo tus amigos, rachas de lectura juntos, su actividad y recomendaciones entre vosotros.
- **Biblioteca.** Tus libros en estanterías (quiero leer, leyendo, leídos y abandonados), el progreso por páginas, el reto del año, el resumen de tu año y tus colecciones.
- **Diario.** Lo que lees cada día, con notas, citas y un calendario de migas.
- **Fichas de libro.** Notas en medias estrellas, reseñas, etiquetas personales y portadas.
- **Tema claro y oscuro**, diseño adaptado al móvil y web instalable.
- **App de escritorio para Windows** que se actualiza sola cuando sale una versión nueva.

## Tecnologías

| Parte | Tecnología |
|---|---|
| Base de datos | PostgreSQL, con migraciones en SQL que se aplican solas al arrancar |
| Backend | Python, FastAPI y psycopg (SQL escrito a mano, sin ORM) |
| Frontend | HTML, CSS y JavaScript sin frameworks ni paso de compilación |
| Cuentas y seguridad | Contraseñas con Argon2, sesiones con cookies, protección CSRF, límite de intentos de acceso y una Content Security Policy estricta |
| Datos de libros | API de Open Library, con caché en memoria y en Postgres |
| Escritorio | Electron con electron-updater, publicado con GitHub Actions y GitHub Releases |
| Alojamiento | Render (servidor web) y Neon (Postgres en la nube) |

## Estructura del proyecto

```
Readcrumbs/
├── backend/app/        Aplicación FastAPI: rutas, seguridad y acceso a la base de datos
├── frontend/           Páginas, estilos, scripts, fuentes e iconos que sirve el backend
├── db/                 Esquema base, migraciones y script de datos de ejemplo
├── escritorio/         App de escritorio para Windows (Electron)
├── docs/               Guía paso a paso de cómo funciona todo
├── docker-compose.yml  Postgres local en Docker
├── iniciar.bat         Arranque en local con un doble clic en Windows
└── render.yaml         Configuración del despliegue en Render
```

## Cómo ejecutarlo en local

### Requisitos

- [Python 3.11 o superior](https://www.python.org/downloads/)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/), o un servidor PostgreSQL instalado

### Arranque rápido en Windows

Haz doble clic en **`iniciar.bat`**. Crea el archivo `.env`, arranca la base de datos en Docker, prepara el entorno virtual la primera vez, lanza el servidor y abre http://localhost:8000.

### Paso a paso

```powershell
# 1. Arrancar PostgreSQL
docker compose up -d

# 2. Configurar e instalar
Copy-Item .env.example .env
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt

# 3. Arrancar el servidor (las tablas y migraciones se crean solas)
uvicorn backend.app.main:app --reload
```

En macOS o Linux, usa `cp .env.example .env` y `source .venv/bin/activate`.

Si prefieres un PostgreSQL instalado en vez de Docker, crea antes el usuario y la base de datos:

```powershell
psql -U postgres -c "CREATE USER readcrumbs WITH PASSWORD 'readcrumbs';"
psql -U postgres -c "CREATE DATABASE readcrumbs OWNER readcrumbs;"
```

### Datos de ejemplo

Para ver todas las páginas llenas, carga lectores, libros, entradas de diario y rachas de prueba:

```powershell
python db/datos_de_ejemplo.py
```

Después entra como **demo** con la contraseña **readcrumbs**. El script solo funciona con una base de datos local.

| Dirección | Qué es |
|---|---|
| http://localhost:8000 | La web |
| http://localhost:8000/docs | Documentación interactiva de la API |

## Despliegue

Readcrumbs funciona con planes gratuitos: el servicio FastAPI en **Render** y la base de datos en **Neon**, ambos en Frankfurt.

1. Crea un proyecto en Neon y copia su cadena de conexión.
2. Crea un servicio web en Render a partir de este repositorio. `render.yaml` define los comandos de compilación y arranque.
3. Configura las variables de entorno de `.env.example`, sobre todo `DATABASE_URL` y `SITE_URL`.

Cada despliegue aplica al arrancar las migraciones pendientes de la base de datos. La guía completa, con la configuración para buscadores, está en [docs/05-publicar-en-internet.md](docs/05-publicar-en-internet.md).

## App de escritorio

La app de Windows de [`escritorio/`](escritorio/) abre la web publicada en su propia ventana y busca actualizaciones en GitHub Releases en segundo plano.

```powershell
cd escritorio
npm install
npm start          # contra la web publicada
npm run local      # contra http://localhost:8000
```

Al subir una etiqueta como `v1.2.0`, GitHub Actions compila el instalador y lo publica como versión nueva. Las copias instaladas se actualizan solas. Más detalles en [docs/07-app-de-escritorio.md](docs/07-app-de-escritorio.md).

## Documentación

La carpeta [`docs/`](docs/) explica todo el proyecto paso a paso, desde el esquema de la base de datos hasta el despliegue:

0. [Cómo funciona todo junto](docs/00-como-funciona.md)
1. [La base de datos](docs/01-base-de-datos.md)
2. [El backend](docs/02-backend.md)
3. [El frontend](docs/03-frontend.md)
4. [Cuentas y seguridad](docs/04-cuentas-y-seguridad.md)
5. [Publicar en internet y SEO](docs/05-publicar-en-internet.md)
6. [Siguientes pasos](docs/06-siguientes-pasos.md)
7. [La app de escritorio](docs/07-app-de-escritorio.md)

## Licencia

© 2026 Vanesa. Todos los derechos reservados. El código es público para consulta; no se concede permiso para copiarlo, modificarlo ni redistribuirlo.

Los datos y portadas de libros vienen de [Open Library](https://openlibrary.org).
