"""
Configuración de la app.

Todo lo que cambia entre tu ordenador y el servidor de internet (la
dirección de la base de datos, el dominio...) se lee de "variables de
entorno". En tu ordenador vienen del fichero .env; en el hosting se
escriben en su panel de configuración. Así el código es el mismo en
los dos sitios y las contraseñas nunca acaban en git.
"""

import os

from dotenv import load_dotenv

# Lee el fichero .env (si existe) y mete sus valores en os.environ.
load_dotenv()


def _bool(name: str, default: bool) -> bool:
    """Convierte "true"/"false" (texto) en True/False de Python."""
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "si", "sí")


DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://readcrumbs:readcrumbs@localhost:5432/readcrumbs"
)

# Dirección pública de la web, sin la barra final. rstrip("/") la quita
# por si alguien la escribe con barra.
SITE_URL = os.environ.get("SITE_URL", "http://localhost:8000").rstrip("/")

# En producción (HTTPS) las cookies deben ser "Secure". Si no se dice nada,
# se activa sola cuando la web está en una dirección https://
COOKIE_SECURE = _bool("COOKIE_SECURE", SITE_URL.startswith("https://"))

# true cuando la app está detrás de un proxy (Render): entonces la IP real
# del visitante viene en la cabecera X-Forwarded-For (ver ratelimit.py).
TRUST_PROXY = _bool("TRUST_PROXY", False)

# Permite cerrar el registro de cuentas nuevas sin tocar código.
ALLOW_SIGNUPS = _bool("ALLOW_SIGNUPS", True)

# Cuánto dura una sesión antes de tener que volver a entrar.
SESSION_DAYS = 30
# Con HTTPS, la cookie de sesión lleva el prefijo __Host-: el navegador
# solo la acepta si es Secure, sin dominio y con path=/, así que ninguna
# otra web (ni un subdominio) puede pisarla.
SESSION_COOKIE = "__Host-readcrumbs_session" if COOKIE_SECURE else "readcrumbs_session"
CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"

# Código que da Google Search Console para demostrar que la web es tuya
# (método "archivo HTML"): el nombre del archivo, p. ej. google1a2b3c4d5e6f.html
# Ver docs/05-publicar-en-internet.md. Vacío = desactivado.
GOOGLE_VERIFICATION_FILE = os.environ.get("GOOGLE_VERIFICATION_FILE", "").strip()

# Dónde se descarga la app de escritorio para Windows. La dirección /descargar
# de la web redirige aquí (ver routes/site.py). Por defecto es el instalador
# de la última versión publicada en GitHub Releases: GitHub entiende
# "latest" como "la más reciente", así que no hay que cambiarla en cada versión.
# Ver docs/07-app-de-escritorio.md
DESKTOP_DOWNLOAD_URL = os.environ.get(
    "DESKTOP_DOWNLOAD_URL",
    "https://github.com/vafa2/Readcrumbs/releases/latest/download/Readcrumbs-Setup.exe",
)

# Clave de Google Books, para enseñar las sinopsis en español (ver
# backend/app/googlebooks.py y docs/02-backend.md). Es gratis: se crea en
# console.cloud.google.com con la "Books API" habilitada. Vacía = no se
# pregunta a Google y se usa la sinopsis de Open Library.
GOOGLE_BOOKS_KEY = os.environ.get("GOOGLE_BOOKS_KEY", "").strip()
