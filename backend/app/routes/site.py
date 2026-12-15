"""
Rutas de las páginas web (HTML) y de los ficheros que lee Google.

- Las páginas viven en la carpeta frontend/. Al servirlas cambiamos el
  marcador %SITE_URL% por la dirección real de la web: así las etiquetas
  que necesita Google (canonical, Open Graph...) llevan el dominio bueno
  tanto en tu ordenador como en internet.
- robots.txt le dice a los buscadores qué pueden visitar. Solo les
  cerramos /api/. Las páginas de la app (/entrar, /biblioteca...) sí pueden visitarlas,
  pero llevan <meta name="robots" content="noindex">, que es lo que de
  verdad evita que salgan en Google (si las bloqueáramos en robots.txt,
  Google no llegaría a leer ese noindex).
- sitemap.xml les da la lista de páginas públicas que queremos que indexen.
- /descargar lleva al instalador de la app de escritorio.
- "/" es la portada para quien no ha entrado e Inicio para quien sí.
"""

from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from psycopg import Connection

from ..config import DESKTOP_DOWNLOAD_URL, GOOGLE_VERIFICATION_FILE, SITE_URL
from ..db import get_conn
from ..security import optional_user

FRONTEND_DIR = Path(__file__).resolve().parents[3] / "frontend"

router = APIRouter(include_in_schema=False)  # no aparecen en /docs

# Páginas públicas (las que queremos que salgan en Google). La "/" es
# especial: ver portada_o_inicio() más abajo.
PUBLIC_PAGES = {"/": "portada.html", "/privacidad": "privacidad.html"}
# Páginas de la app (no tienen sentido en Google).
APP_PAGES = {
    "/sobre": "portada.html",          # la misma portada, para quien ya ha entrado (enlace del pie)
    "/ajustes": "ajustes.html",
    "/entrar": "entrar.html",
    "/para-ti": "para-ti.html",
    "/amigos": "amigos.html",
    "/biblioteca": "biblioteca.html",
    "/diario": "diario.html",
}


@lru_cache  # lee cada fichero una sola vez y lo guarda en memoria
def render_page(filename: str) -> str:
    html = (FRONTEND_DIR / filename).read_text(encoding="utf-8")
    return html.replace("%SITE_URL%", SITE_URL)


def _page_route(path: str, filename: str) -> None:
    """Registra una ruta GET que devuelve la página HTML indicada."""

    def handler() -> HTMLResponse:
        return HTMLResponse(render_page(filename))

    router.add_api_route(path, handler, methods=["GET"], name=filename)


@router.get("/")
def portada_o_inicio(request: Request, conn: Connection = Depends(get_conn)) -> HTMLResponse:
    """
    La dirección principal enseña una cosa u otra según quién llega:
      - sin sesión (visitantes y Google) → la portada, que presenta
        Readcrumbs y tiene las descargas;
      - con sesión → Inicio, lo más leído ahora (la app de siempre).
    Con la sesión iniciada, la portada sigue en /sobre ("Sobre Readcrumbs"
    en el pie de la app).
    """
    if optional_user(request, conn):
        return HTMLResponse(render_page("index.html"))
    return HTMLResponse(render_page("portada.html"))


for _path, _file in {**PUBLIC_PAGES, **APP_PAGES}.items():
    if _path != "/":
        _page_route(_path, _file)


@router.get("/robots.txt", response_class=PlainTextResponse)
def robots() -> str:
    return (
        "User-agent: *\n"
        "Disallow: /api/\n"
        # Las portadas son de Open Library y sus autores: que no salgan
        # en Google Imágenes como si fueran nuestras.
        "Disallow: /portadas/\n"
        f"Sitemap: {SITE_URL}/sitemap.xml\n"
    )


@router.get("/sitemap.xml")
def sitemap() -> Response:
    urls = "\n".join(
        f"  <url><loc>{SITE_URL}{path}</loc></url>"
        for path in PUBLIC_PAGES
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urls}\n"
        "</urlset>\n"
    )
    return Response(xml, media_type="application/xml")


@router.get("/descargar")
def descargar() -> RedirectResponse:
    """
    Enlace corto y fijo para descargar la app de escritorio: la web enlaza
    siempre a /descargar y aquí se decide adónde lleva. Así, si algún día
    el instalador se mueve de sitio, basta con cambiar DESKTOP_DOWNLOAD_URL.

    El código 302 significa "redirección temporal": el navegador va a la
    otra dirección, pero no la memoriza para siempre.
    """
    return RedirectResponse(DESKTOP_DOWNLOAD_URL, status_code=302)


@router.get("/{filename}.html", response_class=PlainTextResponse)
def google_verification(filename: str) -> str:
    """
    Google Search Console pide subir un archivo googleXXXX.html para
    comprobar que la web es tuya. En vez de crear el archivo, lo
    "fabricamos" aquí a partir de la variable GOOGLE_VERIFICATION_FILE.
    """
    if GOOGLE_VERIFICATION_FILE and f"{filename}.html" == GOOGLE_VERIFICATION_FILE:
        return f"google-site-verification: {GOOGLE_VERIFICATION_FILE}"
    raise HTTPException(status_code=404)
