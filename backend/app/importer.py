"""
Portadas para los libros que llegan de Goodreads.

Un libro importado de Goodreads trae título, autores y (casi siempre) su
ISBN, pero no su portada ni su clave de Open Library. Este módulo los
busca en Open Library DESPUÉS de importarlos, en un hilo aparte:

    importar (routes/imports.py) ──► libros sin clave de Open Library
                                      (ol_key y ol_checked_at NULL)
                                          │
              hilo del buscador ◄─────────┘
              1. /isbn/9788498381498.json → la edición exacta: su portada
                 (la de TU edición, en tu idioma) y la obra a la que pertenece.
              2. search.json → la obra: portada si la edición no tenía,
                 temas (para adivinar el género) y año.
              3. Lo guarda en books y apunta ol_checked_at = ahora.

Va despacio a propósito (medio segundo entre peticiones): Open Library es
gratis y pide no saturarla. Mil libros tardan unos 15 minutos; mientras,
la web enseña la portada provisional con el título.

Si Open Library deja de responder (varios intentos seguidos), el hilo
para y los libros que faltan se quedan sin marcar: se reintentan en la siguiente importación o cuando
el servidor vuelva a arrancar (main.py llama a start()).
"""

import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import psycopg
from psycopg.rows import dict_row

from . import covers
from .config import DATABASE_URL
from .openlibrary import USER_AGENT, WORK_KEY, genre_from_subjects

BASE = "https://openlibrary.org"
TIMEOUT_SECONDS = 20
PAUSE_SECONDS = 0.5      # entre petición y petición
CHUNK = 20               # libros que coge de la base de datos cada vez
MAX_ATTEMPTS = 4         # intentos por libro si Open Library no responde
RETRY_SECONDS = 30       # espera entre intento e intento

log = logging.getLogger("readcrumbs.importer")

_running = threading.Lock()   # que nunca haya dos buscadores a la vez


def start() -> None:
    """Lanza el buscador si no está ya trabajando. Vuelve al momento."""
    if _running.locked():
        return
    threading.Thread(target=_work, name="buscador-de-portadas", daemon=True).start()


def _work() -> None:
    # acquire(blocking=False): si otro hilo se nos ha adelantado, nos vamos.
    if not _running.acquire(blocking=False):
        return
    try:
        while True:
            books = _pending()
            if not books:
                return
            found = []
            for book in books:
                info = _look_up_patiently(book)
                if info is None:
                    return          # Open Library no responde: seguiremos más tarde
                _save(book["id"], info)
                if info.get("cover_id"):
                    found.append((info["cover_id"], "M"))
            # Descarga ya esas portadas, para que salgan al instante.
            covers.prefetch(found)
    except psycopg.Error:
        log.exception("El buscador de portadas ha fallado")
    finally:
        _running.release()


def _look_up_patiently(book: dict) -> dict | None:
    """
    _look_up con paciencia: si la conexión falla (pasa a veces), espera
    medio minuto y lo vuelve a intentar. Tras varios fallos seguidos se
    rinde (None) y el libro se queda para la próxima vez.
    """
    for attempt in range(MAX_ATTEMPTS):
        try:
            return _look_up(book)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
            log.warning("Open Library no responde (intento %s): %s", attempt + 1, error)
            time.sleep(RETRY_SECONDS)
    return None


def _pending() -> list[dict]:
    """Los siguientes libros que nadie ha buscado aún en Open Library."""
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        return conn.execute(
            """SELECT b.id, b.title, b.isbn,
                      (SELECT a.name FROM book_authors ba JOIN authors a ON a.id = ba.author_id
                        WHERE ba.book_id = b.id ORDER BY a.id LIMIT 1) AS author
                 FROM books b
                WHERE b.ol_checked_at IS NULL AND b.ol_key IS NULL
                ORDER BY b.id LIMIT %s""",
            [CHUNK],
        ).fetchall()


def _look_up(book: dict) -> dict:
    """Lo que Open Library sabe de este libro: {work_key, cover_id, pages, year, genre}."""
    info: dict = {}

    # 1. La edición exacta, por su ISBN.
    if book["isbn"]:
        edition = _get_json(f"/isbn/{urllib.parse.quote(book['isbn'])}.json")
        if edition:
            works = edition.get("works") or []
            if works and WORK_KEY.match(works[0].get("key", "")):
                info["work_key"] = works[0]["key"]
            # covers trae números de portada; a veces el primero es -1 (sin imagen).
            info["cover_id"] = next((c for c in edition.get("covers") or [] if c and c > 0), None)
            if isinstance(edition.get("number_of_pages"), int):
                info["pages"] = edition["number_of_pages"]

    # 2. La obra: por su clave si ya la sabemos y, si no, por título y autor.
    params = {"limit": "1", "fields": "key,cover_i,first_publish_year,number_of_pages_median,subject"}
    if info.get("work_key"):
        params["q"] = f'key:"{info["work_key"]}"'
    else:
        params["title"] = book["title"]
        if book["author"]:
            params["author"] = book["author"]
    time.sleep(PAUSE_SECONDS)
    docs = (_get_json("/search.json", params) or {}).get("docs") or []
    if docs:
        doc = docs[0]
        if not info.get("work_key") and WORK_KEY.match(doc.get("key", "")):
            info["work_key"] = doc["key"]
        info["cover_id"] = info.get("cover_id") or doc.get("cover_i")
        info.setdefault("pages", doc.get("number_of_pages_median"))
        info["year"] = doc.get("first_publish_year")
        info["genre"] = genre_from_subjects(doc.get("subject") or [])
    time.sleep(PAUSE_SECONDS)
    return info


def _get_json(path: str, params: dict | None = None) -> dict | None:
    """Pide algo a Open Library. None si no existe (404)."""
    url = f"{BASE}{path}" + (f"?{urllib.parse.urlencode(params)}" if params else "")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def _save(book_id: int, info: dict) -> None:
    """
    Completa el libro con lo encontrado, sin pisar lo que ya tenía
    (coalesce). La clave de Open Library solo se pone si ningún otro libro
    del catálogo la tiene: dos filas con la misma clave serían el mismo
    libro repetido.
    """
    cover = covers.local_url(info["cover_id"]) if info.get("cover_id") else None
    pages = info.get("pages") if isinstance(info.get("pages"), int) and 0 < info["pages"] < 100_000 else None
    year = info.get("year") if isinstance(info.get("year"), int) and 0 <= info["year"] <= 2100 else None
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute(
            """UPDATE books b SET
                   ol_key = CASE WHEN %(key)s::text IS NOT NULL
                                  AND NOT EXISTS (SELECT 1 FROM books o WHERE o.ol_key = %(key)s)
                                 THEN %(key)s ELSE b.ol_key END,
                   cover_url = coalesce(b.cover_url, %(cover)s),
                   pages = coalesce(b.pages, %(pages)s),
                   published_year = coalesce(b.published_year, %(year)s),
                   genre = coalesce(b.genre, (SELECT slug FROM genres WHERE slug = %(genre)s)),
                   ol_checked_at = now()
             WHERE b.id = %(id)s""",
            {"key": info.get("work_key"), "cover": cover, "pages": pages, "year": year,
             "genre": info.get("genre"), "id": book_id},
        )
