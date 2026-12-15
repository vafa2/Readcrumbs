"""
Punto de entrada de Readcrumbs: aquí se monta la aplicación FastAPI.

¿Qué es una API? Un conjunto de "direcciones" (rutas) a las que el frontend
hace peticiones HTTP para leer o cambiar datos. Cada ruta combina:
  - un MÉTODO HTTP, que dice qué quieres hacer:
        GET = leer · POST = crear · PATCH = modificar parte ·
        PUT = crear o reemplazar · DELETE = borrar
  - una RUTA (path), como /api/books/3
Y responde con JSON, el formato de texto que entienden Python y JavaScript.

Las rutas están repartidas en la carpeta routes/:
  - routes/auth.py        → cuentas (registro, entrar, salir)
  - routes/books.py       → tu biblioteca y tu progreso
  - routes/catalog.py     → ranking, géneros, ánimos y ficha de cada libro (públicas)
  - routes/journal.py     → el diario
  - routes/stats.py       → reto anual, cifras y "Tu año en migas"
  - routes/collections.py → colecciones
  - routes/friends.py     → amigos, rachas, actividad y recomendaciones
  - routes/foryou.py      → Para ti
  - routes/trending.py    → lo más leído y las etiquetas (datos de Open Library)
  - routes/covers.py      → las portadas guardadas, en /portadas/123-M.jpg
  - routes/site.py        → páginas HTML, robots.txt y sitemap.xml

Los textos que escribe el servidor (errores, motivos de Para ti) salen en
español o en inglés según el idioma de cada persona: ver i18n.py.

Para arrancar el servidor (desde la carpeta raíz del proyecto):
    uvicorn backend.app.main:app --reload
"""

import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import COOKIE_SECURE, CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE
from .db import ensure_schema
from .i18n import LANGUAGE_COOKIE, language_from, set_language, t
from . import importer
from .openlibrary import start_preparing
from .routes import auth, books, catalog, collections, covers, foryou, friends, imports, journal, site, stats, trending


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Código que se ejecuta UNA vez al arrancar el servidor (antes del yield)."""
    ensure_schema()
    # Un hilo que tiene preparadas las listas de Inicio y sus portadas
    # (ver "El preparador" en openlibrary.py).
    start_preparing()
    # Si quedaron libros importados de Goodreads sin portada (por ejemplo,
    # porque el servidor se durmió a medias), el buscador sigue con ellos.
    importer.start()
    yield


app = FastAPI(title="Readcrumbs", version="0.3.0", lifespan=lifespan)

for module in (auth, books, catalog, trending, covers, journal, stats, collections, friends, foryou, imports, site):
    app.include_router(module.router)

# Los ficheros estáticos (CSS, JavaScript, imágenes, fuentes) se sirven tal cual.
app.mount("/assets", StaticFiles(directory=site.FRONTEND_DIR / "assets"), name="assets")


# ---------------------------------------------------------------------------
# Cabeceras de seguridad
# ---------------------------------------------------------------------------
# Un "middleware" es código que se ejecuta en TODAS las peticiones, antes y
# después de la ruta. Lo usamos para añadir cabeceras que piden al navegador
# que sea más estricto. La más importante es la Content-Security-Policy:
# una lista de orígenes desde los que la página puede cargar cosas. Si
# alguien consiguiera inyectar un <script> de otra web, el navegador no lo
# ejecutaría.
CSP = "; ".join(
    [
        "default-src 'self'",
        # Las portadas las servimos nosotros (/portadas/..., ver covers.py),
        # así que las imágenes solo pueden venir de nuestra propia web.
        "img-src 'self' data:",
        "connect-src 'self' https://openlibrary.org",
        "style-src 'self'",
        "font-src 'self'",
        "script-src 'self'",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "form-action 'self'",
    ]
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    # Nadie puede pedir la cámara, el micrófono ni la ubicación: la web no
    # los usa (escanear códigos de barras será cosa de la app del móvil).
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    # HSTS: "a partir de ahora, entra siempre por HTTPS". Solo en producción.
    if COOKIE_SECURE:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    response.headers.setdefault("Cache-Control", cache_control(request.url.path))
    return response


def cache_control(path: str) -> str:
    """
    Cuánto tiempo puede guardar el navegador cada respuesta (su "caché").

    Sin esta cabecera, el navegador decide por su cuenta y puede seguir
    usando un base.css viejo durante horas después de publicar uno nuevo:
    la página nueva sale con los estilos de antes y parece rota.

    - API: no-store. Son datos personales; no se guardan nunca.
    - HTML, CSS y JS: no-cache. Se pueden guardar, pero ANTES de usarlos el
      navegador pregunta "¿ha cambiado?" (con la ETag, una huella del
      fichero). Si no ha cambiado, el servidor contesta 304 sin enviar nada
      y va igual de rápido; si ha cambiado, llega el nuevo al momento.
    - Fuentes e imágenes: un día. Cambian muy poco y, cuando cambian, suelen
      cambiar también de nombre.
    """
    if path.startswith("/api/"):
        return "no-store"
    if path.startswith("/assets/fonts/") or path.startswith("/assets/img/"):
        return "public, max-age=86400"
    return "no-cache"


# ---------------------------------------------------------------------------
# Protección CSRF (ver la explicación en security.py)
# ---------------------------------------------------------------------------
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

# Entrar y crear cuenta no necesitan token: son justo las rutas que DAN la
# sesión y el token. Si el navegador guardara una cookie de sesión vieja
# (caducada, o de antes de salir) sin su csrf_token, exigirlo aquí dejaría
# a la persona sin poder volver a entrar. Siguen protegidas: piden JSON, y
# otra web no puede mandar JSON a Readcrumbs sin que el navegador lo frene.
CSRF_EXEMPT = {"/api/auth/login", "/api/auth/signup"}


@app.middleware("http")
async def csrf_protect(request: Request, call_next):
    """
    En peticiones que cambian algo y que llevan cookie de sesión, exige que
    la cabecera X-CSRF-Token coincida con la cookie csrf_token.
    """
    if (
        request.method in UNSAFE_METHODS
        and request.url.path.startswith("/api/")
        and request.url.path not in CSRF_EXEMPT
        and SESSION_COOKIE in request.cookies
    ):
        cookie = request.cookies.get(CSRF_COOKIE)
        header = request.headers.get(CSRF_HEADER)
        if not cookie or not header or not secrets.compare_digest(cookie, header):
            return JSONResponse({"detail": t("Falta el token CSRF o no coincide")}, status_code=403)
    return await call_next(request)


# ---------------------------------------------------------------------------
# Idioma de cada petición (ver i18n.py)
# ---------------------------------------------------------------------------
# Va definido el último para que sea el primero en ejecutarse: así el
# idioma ya está decidido cuando los otros middlewares escriben errores.
@app.middleware("http")
async def language(request: Request, call_next):
    set_language(language_from(request.headers.get("X-Idioma"), request.cookies.get(LANGUAGE_COOKIE)))
    return await call_next(request)


# ---------------------------------------------------------------------------
# Página 404 bonita para las direcciones que no existen
# ---------------------------------------------------------------------------
@app.exception_handler(StarletteHTTPException)
async def not_found(request: Request, exc: StarletteHTTPException):
    # En la API seguimos respondiendo JSON; en la web, una página HTML.
    if exc.status_code == 404 and not request.url.path.startswith("/api/"):
        return HTMLResponse(site.render_page("404.html"), status_code=404)
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)
