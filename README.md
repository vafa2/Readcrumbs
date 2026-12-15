<div align="center">

<img src="frontend/assets/img/icon-192.png" width="88" alt="Readcrumbs logo">

# Readcrumbs

**A reading journal for the web and Windows.**
Track what you read, keep notes and quotes, and see what the world is reading right now.

[**Open the web app**](https://readcrumbs-cakz.onrender.com) · [Download for Windows](https://readcrumbs-cakz.onrender.com/descargar) · [Leer en español](README.es.md)

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Electron](https://img.shields.io/badge/Electron-47848F?logo=electron&logoColor=white)

</div>

---

The name blends *read* and *breadcrumbs*: the trail of crumbs you leave behind with every book, like in Hansel and Gretel. Readcrumbs keeps that trail for you, from the books you want to read to the pages you read today.

## Screenshots

| Home | Library |
|---|---|
| ![Home: what's being read right now](docs/screenshots/home.png) | ![Library shelves and yearly challenge](docs/screenshots/library.png) |
| **Book page** | **Journal** |
| ![Book page with rating and notes](docs/screenshots/book.png) | ![Reading journal with calendar](docs/screenshots/journal.png) |

## Features

- **Home.** The most-read books today, this week, this month, this year or of all time, with live data from [Open Library](https://openlibrary.org). Browse by tags such as Fantasy, Thriller or Poetry, sorted by most read or best rated.
- **For you.** Recommendations with an affinity score and the reason behind each one.
- **Friends.** See what your friends are reading, keep reading streaks together, follow their activity and send each other recommendations.
- **Library.** Your books on shelves (want to read, reading, read and abandoned), page-by-page progress, a yearly reading challenge, a year-in-review and your own collections.
- **Journal.** What you read each day, with notes, quotes and a calendar of crumbs.
- **Book pages.** Ratings in half stars, reviews, personal tags and cover art.
- **Light and dark themes**, a responsive layout for phones, and an installable web app.
- **Desktop app for Windows** that updates itself when a new version is released.

## Tech stack

| Layer | Technology |
|---|---|
| Database | PostgreSQL, with plain SQL migrations applied automatically on startup |
| Backend | Python, FastAPI and psycopg (hand-written SQL, no ORM) |
| Frontend | HTML, CSS and vanilla JavaScript (no framework, no build step) |
| Auth and security | Argon2 password hashing, cookie sessions, CSRF protection, login rate limiting, strict Content Security Policy |
| Book data | Open Library API, cached in memory and in Postgres |
| Desktop | Electron with electron-updater, released through GitHub Actions and GitHub Releases |
| Hosting | Render (web service) and Neon (serverless Postgres) |

## Project structure

```
Readcrumbs/
├── backend/app/        FastAPI application: routes, security, database access
├── frontend/           Pages, styles, scripts, fonts and icons served by the backend
├── db/                 Base schema, migrations and a sample-data script
├── escritorio/         Windows desktop app (Electron)
├── docs/               Step-by-step guide to how everything works (in Spanish)
├── docker-compose.yml  Local Postgres in Docker
├── iniciar.bat         One-click local start on Windows
└── render.yaml         Render deployment blueprint
```

## Running locally

### Requirements

- [Python 3.11 or newer](https://www.python.org/downloads/)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/), or a local PostgreSQL server

### Quick start on Windows

Double-click **`iniciar.bat`**. It creates the `.env` file, starts the database in Docker, sets up a virtual environment the first time, launches the server and opens http://localhost:8000.

### Manual setup

```powershell
# 1. Start PostgreSQL
docker compose up -d

# 2. Configure and install
Copy-Item .env.example .env
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt

# 3. Run the server (tables and migrations are created automatically)
uvicorn backend.app.main:app --reload
```

On macOS or Linux, use `cp .env.example .env` and `source .venv/bin/activate` instead.

If you prefer a local PostgreSQL install over Docker, create the user and database first:

```powershell
psql -U postgres -c "CREATE USER readcrumbs WITH PASSWORD 'readcrumbs';"
psql -U postgres -c "CREATE DATABASE readcrumbs OWNER readcrumbs;"
```

### Sample data

To see every page filled in, load a set of demo readers, books, journal entries and streaks:

```powershell
python db/datos_de_ejemplo.py
```

Then sign in as **demo** with the password **readcrumbs**. The script only runs against a local database.

| URL | What it is |
|---|---|
| http://localhost:8000 | The web app |
| http://localhost:8000/docs | Interactive API documentation |

## Deployment

Readcrumbs runs on free tiers: the FastAPI service on **Render** and the database on **Neon**, both in Frankfurt.

1. Create a Neon project and copy its connection string.
2. Create a Render web service from this repository. `render.yaml` defines the build and start commands.
3. Set the environment variables listed in `.env.example`, in particular `DATABASE_URL` and `SITE_URL`.

Each deploy applies any pending database migrations on startup. The full walkthrough, including search engine setup, is in [docs/05-publicar-en-internet.md](docs/05-publicar-en-internet.md).

## Desktop app

The Windows app in [`escritorio/`](escritorio/) wraps the published web app in its own window and checks GitHub Releases for updates in the background.

```powershell
cd escritorio
npm install
npm start          # run against the published site
npm run local      # run against http://localhost:8000
```

Pushing a tag such as `v1.2.0` triggers the GitHub Actions workflow, which builds the installer and publishes it as a release. Installed copies pick up the new version on their own. Details in [docs/07-app-de-escritorio.md](docs/07-app-de-escritorio.md).

## Documentation

The [`docs/`](docs/) folder explains the whole project step by step, from the database schema to deployment (in Spanish):

0. [How it all fits together](docs/00-como-funciona.md)
1. [Database](docs/01-base-de-datos.md)
2. [Backend](docs/02-backend.md)
3. [Frontend](docs/03-frontend.md)
4. [Accounts and security](docs/04-cuentas-y-seguridad.md)
5. [Deployment and SEO](docs/05-publicar-en-internet.md)
6. [Next steps](docs/06-siguientes-pasos.md)
7. [Desktop app](docs/07-app-de-escritorio.md)

## License

© 2026 Vanesa. All rights reserved. The source code is public for reference; no license is granted to copy, modify or redistribute it.

Book data and covers come from [Open Library](https://openlibrary.org).
