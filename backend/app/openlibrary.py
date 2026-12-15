"""
Open Library desde el servidor: lo que de verdad se está leyendo ahora.

Mientras Readcrumbs tenga pocas cuentas, un ranking hecho solo con
nuestras notas saldría casi vacío. Por eso Inicio enseña lo que se lee y
se valora en Open Library (openlibrary.org), un catálogo abierto y
gratuito con millones de lectores. Su lista de "trending" mide la
actividad real (gente que marca un libro como "leyendo", "quiero leerlo",
que lo puntúa...) en las últimas horas, días, semanas...

¿Por qué lo pide el SERVIDOR y no el navegador, como el buscador?
  1. Guardamos la respuesta (en memoria y en la tabla open_library_cache):
     mil visitas a Inicio son UNA petición a Open Library por hora, no
     mil. Lo piden así en sus normas de uso. Y si Open Library se cae o
     va lento, seguimos enseñando la última lista que nos dio.
  2. Cada libro que llega se guarda en nuestro catálogo (tabla books),
     con lo que tiene un id nuestro: la ficha y "+ Quiero leer" funcionan
     igual que con cualquier otro libro.

Normas de Open Library que cumplimos: nos identificamos en la cabecera
User-Agent con el nombre de la app y su web, hacemos pocas peticiones
y guardamos las respuestas.

Solo usamos la librería estándar de Python (urllib), sin instalar nada.
"""

import json
import logging
import re
import threading
import time
import urllib.parse
import urllib.request

import psycopg
from psycopg.types.json import Jsonb

from .config import DATABASE_URL, SITE_URL

BASE = "https://openlibrary.org"
USER_AGENT = f"Readcrumbs/1.0 ({SITE_URL})"
TIMEOUT_SECONDS = 8
CACHE_SECONDS = 60 * 60          # una hora

log = logging.getLogger("readcrumbs.openlibrary")


class OpenLibraryError(Exception):
    """Open Library no ha contestado (caído, lento o sin red)."""


# ---------------------------------------------------------------------------
# Periodos y etiquetas
# ---------------------------------------------------------------------------
# Nuestros periodos → los de la API de "trending" de Open Library.
PERIODS = {"hoy": "daily", "semana": "weekly", "mes": "monthly", "ano": "yearly", "siempre": "forever"}

# Las etiquetas de Inicio. Son "temas" (subjects) reales de Open Library:
# los ponen bibliotecarios y lectores al catalogar cada libro. El tercer
# valor es la búsqueda en Open Library; el cuarto, el género de nuestro
# catálogo que le corresponde (para guardar el libro ya clasificado).
TAGS = [
    ("fantasia",        "Fantasía",              "subject_key:fantasy",                   "fantasia"),
    ("romantica",       "Romántica",             "subject_key:romance",                   "romantica"),
    ("thriller",        "Thriller y misterio",   "subject_key:(thrillers OR mystery_and_detective_stories)", "misterio"),
    ("ciencia-ficcion", "Ciencia ficción",       "subject_key:science_fiction",           "ciencia-ficcion"),
    ("terror",          "Terror",                "subject_key:horror",                    "terror"),
    ("historica",       "Novela histórica",      "subject_key:historical_fiction",        "historica"),
    ("clasicos",        "Clásicos",              "subject_key:classic_literature",        "clasicos"),
    ("juvenil",         "Juvenil",               "subject_key:young_adult_fiction",       "juvenil"),
    ("crecimiento",     "Crecimiento personal",  "subject_key:self-help",                 "divulgacion"),
    ("biografias",      "Biografías",            "subject_key:biography",                 "biografias"),
    ("poesia",          "Poesía",                "subject_key:poetry",                    "poesia"),
    ("filosofia",       "Filosofía",             "subject_key:philosophy",                "ensayo"),
]
TAGS_BY_SLUG = {slug: (name, query, genre) for slug, name, query, genre in TAGS}

# Cómo se ordenan los libros de una etiqueta:
#   "leidos":    los que más se han movido en las últimas 24 horas;
#   "valorados": los de mejor nota... entre los que tienen bastantes notas
#                (si no, gana cualquier libro con un solo 5).
ORDERS = {
    "leidos": ("trending_score_hourly_sum", ""),
    "valorados": ("rating", " AND ratings_count:[25 TO *]"),
}

# Los campos que pedimos de cada obra. "editions" con lang=es nos trae,
# si existe, una edición en español: de ahí sale el título en español.
FIELDS = ",".join([
    "key", "title", "author_name", "first_publish_year", "number_of_pages_median", "cover_i", "subject",
    "ratings_average", "ratings_count", "currently_reading_count", "already_read_count", "want_to_read_count",
    "editions", "editions.title", "editions.cover_i", "editions.language",
])


# ---------------------------------------------------------------------------
# Lo que se usa desde las rutas
# ---------------------------------------------------------------------------
def trending(period: str, limit: int = 20) -> list[dict]:
    """Lo más leído en Open Library en ese periodo, ya en nuestro formato."""
    data = _get_json(f"/trending/{PERIODS[period]}.json", {"limit": limit, "lang": "es", "fields": FIELDS})
    return _clean_works(data.get("works", []))


def tag_books(slug: str, order: str, limit: int = 12) -> list[dict]:
    """Los libros de una etiqueta, los más leídos o los mejor valorados."""
    _name, query, genre = TAGS_BY_SLUG[slug]
    sort, extra = ORDERS[order]
    data = _get_json("/search.json", {"q": query + extra, "sort": sort, "limit": limit + 6, "lang": "es", "fields": FIELDS})
    # Pedimos unos cuantos de más porque luego quitamos los que no tienen portada.
    works = _clean_works(data.get("docs", []))[:limit]
    for work in works:
        work["genre"] = genre
    return works


# ---------------------------------------------------------------------------
# Peticiones con caché
# ---------------------------------------------------------------------------
# Cada respuesta se guarda en dos sitios:
#   - en memoria (_memory), lo más rápido, pero se borra al reiniciar;
#   - en la tabla open_library_cache, que sobrevive a los reinicios.
#
# Al pedir algo:
#   1. Si tenemos una copia de hace menos de una hora → la usamos.
#   2. Si la copia es más antigua → la usamos YA (la página no espera) y
#      en segundo plano pedimos una nueva a Open Library para la próxima
#      visita. Esto se llama "stale-while-revalidate".
#   3. Si no hay ninguna copia → no queda otra que esperar a Open Library.
_memory: dict[str, tuple[float, dict]] = {}     # {dirección: (cuándo la pedimos, datos)}
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()
_refreshing: set[str] = set()                   # direcciones que se están renovando ahora


def _get_json(path: str, params: dict) -> dict:
    url = f"{BASE}{path}?{urllib.parse.urlencode(params)}"

    saved = _memory.get(url) or _read_saved(url)
    if saved:
        _memory[url] = saved
        fetched_at, data = saved
        if time.time() - fetched_at > CACHE_SECONDS:
            _refresh_in_background(url)
        return data

    # Un "candado" por dirección: si llegan diez visitas a la vez sin
    # ninguna copia, solo la primera pregunta a Open Library; las demás
    # esperan y usan su respuesta.
    with _locks_guard:
        lock = _locks.setdefault(url, threading.Lock())
    with lock:
        if url in _memory:
            return _memory[url][1]
        return _fetch_and_save(url)


def _fetch_and_save(url: str) -> dict:
    data = _download(url)
    _memory[url] = (time.time(), data)
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute(
                """INSERT INTO open_library_cache (url, data, fetched_at) VALUES (%s, %s, now())
                   ON CONFLICT (url) DO UPDATE SET data = EXCLUDED.data, fetched_at = now()""",
                [url, Jsonb(data)],
            )
    except psycopg.Error:
        log.exception("No se pudo guardar la copia de Open Library")
    return data


def _read_saved(url: str) -> tuple[float, dict] | None:
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            row = conn.execute(
                "SELECT extract(epoch FROM fetched_at) AS t, data FROM open_library_cache WHERE url = %s", [url]
            ).fetchone()
    except psycopg.Error:
        return None
    return (float(row[0]), row[1]) if row else None


def _refresh_in_background(url: str) -> None:
    """Pide una copia nueva en otro hilo (thread) sin hacer esperar a nadie."""
    with _locks_guard:
        if url in _refreshing:
            return
        _refreshing.add(url)

    def refresh():
        try:
            _fetch_and_save(url)
        except OpenLibraryError:
            log.warning("Open Library no responde; seguimos con la copia anterior")
        finally:
            _refreshing.discard(url)

    threading.Thread(target=refresh, daemon=True).start()


def _download(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    last_error = None
    for attempt in range(3):              # hasta tres intentos: a veces la conexión se corta
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return json.loads(response.read().decode("utf-8"))
        except (OSError, ValueError) as error:   # sin red, tiempo agotado, JSON roto...
            last_error = error
            time.sleep(0.5)
    raise OpenLibraryError(str(last_error))


# ---------------------------------------------------------------------------
# De una obra de Open Library a un libro de Readcrumbs
# ---------------------------------------------------------------------------
WORK_KEY = re.compile(r"^/works/OL\d+W$")

# Si la "edición en español" tiene estas palabras, no es el libro sino una
# guía o un resumen sobre él: mejor quedarnos con el título original.
NOT_THE_BOOK = re.compile(r"\b(gu[ií]a|resumen|an[aá]lisis|cuaderno|summary|workbook|study)\b", re.IGNORECASE)


def _clean_works(works: list[dict]) -> list[dict]:
    result = []
    for work in works:
        key = work.get("key") or ""
        if not WORK_KEY.match(key) or not work.get("title"):
            continue
        title, cover_id = _spanish_title_and_cover(work)
        if not cover_id:
            continue                       # sin portada queda feo en Inicio
        if not re.search(r"[A-Za-zÀ-ÿ]", title):
            continue                       # título solo en otro alfabeto (japonés, ruso...): no se podría leer
        result.append({
            "ol_key": key,
            "title": title[:300],
            "authors": [a for a in (work.get("author_name") or [])[:3] if a],
            "published_year": _year(work.get("first_publish_year")),
            "pages": _pages(work.get("number_of_pages_median")),
            "cover_url": f"https://covers.openlibrary.org/b/id/{int(cover_id)}-M.jpg",
            "genre": genre_from_subjects(work.get("subject") or []),
            # Lo que dicen los lectores de Open Library:
            "rating": round(work["ratings_average"], 2) if work.get("ratings_average") else None,
            "ratings": work.get("ratings_count") or 0,
            "reading_now": work.get("currently_reading_count") or 0,
            "read": work.get("already_read_count") or 0,
            "want": work.get("want_to_read_count") or 0,
        })
    return result


def _spanish_title_and_cover(work: dict) -> tuple[str, int | None]:
    """
    El título en español (y su portada) si Open Library tiene una edición
    en español que parezca el mismo libro; si no, el título original.

    "Parecer el mismo libro" es una comprobación sencilla, porque los
    datos de Open Library los mete gente y a veces hay errores:
      - que no sea una guía o un resumen del libro;
      - que no mida menos de la mitad ni más del doble que el original;
      - que tenga los mismos números ("Las 48 leyes del poder" sí, para
        "The 48 Laws of Power"; "Mil novecientos ochenta y cuatro" no,
        para "1984": nos quedamos con "1984").
    """
    original = work["title"]
    editions = (work.get("editions") or {}).get("docs") or []
    edition = editions[0] if editions else {}
    spanish = (edition.get("title") or "").strip()
    if (spanish and "spa" in (edition.get("language") or [])
            and not NOT_THE_BOOK.search(spanish)
            and 0.5 <= len(spanish) / len(original) <= 2
            and re.findall(r"\d+", spanish) == re.findall(r"\d+", original)):
        return spanish, edition.get("cover_i") or work.get("cover_i")
    return original, work.get("cover_i")


def _year(value) -> int | None:
    return value if isinstance(value, int) and 0 <= value <= 2100 else None


def _pages(value) -> int | None:
    return value if isinstance(value, int) and 0 < value < 20000 else None


# Lo mismo que generoDesdeTemas() en frontend/assets/js/openlibrary.js:
# adivina uno de nuestros géneros a partir de los temas en inglés.
# El orden importa: lo más concreto primero.
GENRE_HINTS = [
    ("comic", r"graphic novel|comic|manga"),
    ("poesia", r"poetry|poems|poesía"),
    ("terror", r"horror|ghost stories"),
    ("fantasia", r"fantasy|magic|dragons"),
    ("ciencia-ficcion", r"science fiction|dystopia|space"),
    ("misterio", r"mystery|detective|thriller|crime|suspense"),
    ("romantica", r"romance|love stories"),
    ("historica", r"historical fiction|history, fiction"),
    ("juvenil", r"juvenile|young adult|children"),
    ("biografias", r"biography|autobiography|memoir"),
    ("divulgacion", r"popular works|science|psychology|economics|self-help"),
    ("ensayo", r"essays|philosophy|criticism"),
    ("clasicos", r"classic"),
    ("novela", r"fiction|novel|novela"),
]


def genre_from_subjects(subjects: list[str]) -> str | None:
    text = " | ".join(subjects[:40]).lower()
    for genre, pattern in GENRE_HINTS:
        if re.search(pattern, text):
            return genre
    return None
