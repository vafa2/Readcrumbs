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
  3. Las listas se preparan POR ADELANTADO (ver "El preparador", abajo):
     un hilo del servidor las renueva cada hora, con sus portadas, sin
     que nadie espere. Open Library a veces tarda 15 segundos en darnos
     la lista del año; así, a ti te llega al momento la que ya teníamos.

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

from . import covers
from .config import DATABASE_URL, SITE_URL

BASE = "https://openlibrary.org"
USER_AGENT = f"Readcrumbs/1.0 ({SITE_URL})"
TIMEOUT_SECONDS = 20             # si alguien está esperando (solo pasa si no hay ninguna copia)
BACKGROUND_TIMEOUT_SECONDS = 60  # en segundo plano no espera nadie: podemos ser pacientes
CACHE_SECONDS = 60 * 60          # una hora

log = logging.getLogger("readcrumbs.openlibrary")


class OpenLibraryError(Exception):
    """Open Library no ha contestado (caído, lento o sin red)."""


# ---------------------------------------------------------------------------
# Periodos y etiquetas
# ---------------------------------------------------------------------------
# Nuestros periodos → los de la API de "trending" de Open Library.
# "Siempre" no usa trending/forever.json, que en Open Library falla a
# menudo (contesta "500 Internal Server Error"). En su lugar pedimos los
# libros que más gente ha marcado como leídos ("already_read"), que es
# justo "lo más leído de siempre" y Open Library lo contesta en un segundo.
PERIODS = {"hoy": "daily", "semana": "weekly", "mes": "monthly", "ano": "yearly", "siempre": None}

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
# El idioma de la app → el código de idioma de Open Library.
OL_LANGUAGES = {"es": "spa", "en": "eng"}

# Pedimos siempre 20 libros más unos cuantos de sobra (luego quitamos los
# que no tienen portada). Que la consulta sea siempre la misma, pidas los
# que pidas, es lo que permite tenerla preparada de antemano.
LIST_SIZE = 20
SPARE = 6


def trending(period: str, limit: int = LIST_SIZE, lang: str = "es") -> list[dict]:
    """
    Lo más leído en Open Library en ese periodo, ya en nuestro formato.
    `lang` ("es" o "en") decide de qué idioma buscamos el título.
    """
    path, params, key = _trending_query(period, lang)
    return _clean_works(_get_json(path, params).get(key, []), lang)[:limit]


def tag_books(slug: str, order: str, limit: int = 12, lang: str = "es") -> list[dict]:
    """Los libros de una etiqueta, los más leídos o los mejor valorados."""
    path, params, key = _tag_query(slug, order, lang)
    works = _clean_works(_get_json(path, params).get(key, []), lang)[:limit]
    genre = TAGS_BY_SLUG[slug][2]
    for work in works:
        work["genre"] = genre
    return works


# Cada lista es una consulta a Open Library: (dirección, parámetros, y en
# qué clave del JSON vienen los libros: "works" en trending, "docs" en search).
def _trending_query(period: str, lang: str = "es") -> tuple[str, dict, str]:
    common = {"limit": LIST_SIZE + SPARE, "lang": lang, "fields": FIELDS}
    if PERIODS[period] is None:          # "siempre": ver la explicación de PERIODS
        return "/search.json", {"q": "already_read_count:[200 TO *]", "sort": "already_read", **common}, "docs"
    return f"/trending/{PERIODS[period]}.json", common, "works"


def _tag_query(slug: str, order: str, lang: str = "es") -> tuple[str, dict, str]:
    _name, query, _genre = TAGS_BY_SLUG[slug]
    sort, extra = ORDERS[order]
    return "/search.json", {"q": query + extra, "sort": sort, "limit": LIST_SIZE + SPARE, "lang": lang, "fields": FIELDS}, "docs"


def _all_queries() -> list[tuple[str, dict, str, str]]:
    """
    Todas las listas de Inicio, en los dos idiomas: 5 periodos + 12
    etiquetas × 2 órdenes = 29 listas por idioma. Cada una lleva al final
    su idioma, que hace falta para elegir el título (y con él, la portada).
    """
    queries = []
    for lang in OL_LANGUAGES:
        # Primero lo que se ve nada más entrar en Inicio: esta semana y la primera etiqueta.
        first = [_trending_query("semana", lang), _tag_query(TAGS[0][0], "leidos", lang)]
        rest = [_trending_query(p, lang) for p in PERIODS] + [_tag_query(s, o, lang) for s in TAGS_BY_SLUG for o in ORDERS]
        queries += [(*q, lang) for q in first + [q for q in rest if q not in first]]
    return queries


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
#      Con el preparador (abajo) esto solo pasa la primerísima vez que
#      arranca el servidor con una base de datos vacía.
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

    return _fetch_once(url, TIMEOUT_SECONDS)


def _fetch_once(url: str, timeout: float, older_than: float | None = None) -> dict:
    """
    Pide la dirección a Open Library, pero solo una vez aunque la pidan
    varios a la vez. Es un "candado" por dirección: si llegan diez visitas
    sin ninguna copia (o el preparador ya la está pidiendo), solo una
    pregunta a Open Library; las demás esperan y usan su respuesta.

    `older_than`: si mientras esperábamos el candado alguien ha traído una
    copia más nueva que esa hora, usamos esa y no volvemos a preguntar.
    """
    with _locks_guard:
        lock = _locks.setdefault(url, threading.Lock())
    with lock:
        saved = _memory.get(url)
        if saved and (older_than is None or saved[0] > older_than):
            return saved[1]
        return _fetch_and_save(url, timeout)


def _fetch_and_save(url: str, timeout: float) -> dict:
    data = _download(url, timeout)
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
            _fetch_once(url, BACKGROUND_TIMEOUT_SECONDS, older_than=time.time() - CACHE_SECONDS)
        except OpenLibraryError:
            log.warning("Open Library no responde; seguimos con la copia anterior")
        finally:
            _refreshing.discard(url)

    threading.Thread(target=refresh, daemon=True).start()


def _download(url: str, timeout: float) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    last_error = None
    for attempt in range(2):              # dos intentos: a veces la conexión se corta
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except (OSError, ValueError) as error:   # sin red, tiempo agotado, JSON roto...
            last_error = error
            time.sleep(1)
    raise OpenLibraryError(str(last_error))


# ---------------------------------------------------------------------------
# El preparador: las listas y sus portadas, listas antes de que las pidas
# ---------------------------------------------------------------------------
# Al arrancar el servidor, start_preparing() lanza un hilo (thread) que da
# vueltas sin fin. En cada vuelta:
#   1. Renueva las listas de Inicio que tengan más de una hora, con
#      paciencia (hasta 60 s por lista: Open Library a veces va lento).
#      Primero TODAS las listas, que es rápido, para que ninguna visita
#      tenga que esperar a Open Library.
#   2. Después descarga las portadas de esas listas que aún no tengamos
#      (covers.prefetch, varias a la vez) y las deja en memoria.
#   3. Hace lo mismo con las portadas de los libros de vuestras bibliotecas.
#   4. Una vez al día, borra las portadas que ya nadie ve.
# Luego duerme 10 minutos y vuelta a empezar.
#
# En Render gratis el servidor "se duerme" si nadie entra en 15 minutos,
# y el hilo se duerme con él. Al despertar, la primera visita ya tiene las
# listas en la base de datos (open_library_cache) y el hilo se pone al día.
PREPARE_EVERY_SECONDS = 10 * 60
_preparing = threading.Event()


def start_preparing() -> None:
    """Arranca el preparador (una sola vez, aunque se llame dos)."""
    if _preparing.is_set():
        return
    _preparing.set()
    threading.Thread(target=_prepare_forever, name="preparador-open-library", daemon=True).start()


def _prepare_forever() -> None:
    last_cleanup = 0.0
    time.sleep(3)                         # dejamos que el servidor termine de arrancar
    while True:
        try:
            prepare_once()
            covers.prefetch_library()
            covers.flush_used()
            if time.time() - last_cleanup > 24 * 60 * 60:
                deleted = covers.cleanup()
                if deleted:
                    log.info("Borradas %s portadas que nadie veía", deleted)
                _forget_old_lists()
                last_cleanup = time.time()
        except Exception:                 # pase lo que pase, el hilo no se muere
            log.exception("El preparador de Open Library ha fallado en esta vuelta")
        time.sleep(PREPARE_EVERY_SECONDS)


def _forget_old_lists() -> None:
    """
    Borra de open_library_cache las consultas que llevan un mes sin
    renovarse: son de listas que ya no usamos (por ejemplo, si cambiamos
    los parámetros de una consulta, la dirección vieja se queda huérfana).
    """
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute("DELETE FROM open_library_cache WHERE fetched_at < now() - interval '30 days'")
    except psycopg.Error:
        log.exception("No se pudieron borrar las listas viejas")


def prepare_once() -> dict:
    """Una vuelta del preparador. Devuelve un pequeño resumen (para pruebas)."""
    summary = {"lists": 0, "renewed": 0, "failed": 0, "covers": 0}
    cover_keys = []
    for path, params, key, lang in _all_queries():
        url = f"{BASE}{path}?{urllib.parse.urlencode(params)}"
        saved = _memory.get(url) or _read_saved(url)
        data = saved[1] if saved else None
        if saved:
            _memory[url] = saved
        if not saved or time.time() - saved[0] > CACHE_SECONDS:
            try:
                data = _fetch_once(url, BACKGROUND_TIMEOUT_SECONDS, older_than=time.time() - CACHE_SECONDS)
                summary["renewed"] += 1
            except OpenLibraryError:
                summary["failed"] += 1    # seguimos con la copia anterior, si la hay
            time.sleep(1)                 # sin prisa: no queremos cargar a Open Library
        if data is None:
            continue
        summary["lists"] += 1
        works = _clean_works(data.get(key, []), lang)[:LIST_SIZE]
        cover_keys += [(w["cover_id"], "M") for w in works]
    # Las portadas, al final: es lo más lento (cada una viene de archive.org).
    summary["covers"] = covers.prefetch(cover_keys)
    if summary["renewed"] or summary["failed"] or summary["covers"]:
        log.info("Open Library preparado: %s", summary)
    return summary


# ---------------------------------------------------------------------------
# De una obra de Open Library a un libro de Readcrumbs
# ---------------------------------------------------------------------------
WORK_KEY = re.compile(r"^/works/OL\d+W$")

# Si la "edición en español" tiene estas palabras, no es el libro sino una
# guía o un resumen sobre él: mejor quedarnos con el título original.
NOT_THE_BOOK = re.compile(r"\b(gu[ií]a|resumen|an[aá]lisis|cuaderno|summary|workbook|study)\b", re.IGNORECASE)


def _clean_works(works: list[dict], lang: str = "es") -> list[dict]:
    result = []
    for work in works:
        key = work.get("key") or ""
        if not WORK_KEY.match(key) or not work.get("title"):
            continue
        title, cover_id = _title_and_cover(work, lang)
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
            "cover_id": int(cover_id),
            "cover_url": covers.local_url(cover_id),     # /portadas/123-M.jpg (ver covers.py)
            "genre": genre_from_subjects(work.get("subject") or []),
            # Lo que dicen los lectores de Open Library:
            "rating": round(work["ratings_average"], 2) if work.get("ratings_average") else None,
            "ratings": work.get("ratings_count") or 0,
            "reading_now": work.get("currently_reading_count") or 0,
            "read": work.get("already_read_count") or 0,
            "want": work.get("want_to_read_count") or 0,
        })
    return result


def _title_and_cover(work: dict, lang: str = "es") -> tuple[str, int | None]:
    """
    El título en el idioma de la app (y su portada) si Open Library tiene
    una edición en ese idioma que parezca el mismo libro; si no, el título
    original. Con lang="es" busca una edición en español; con "en", en inglés.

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
    translated = (edition.get("title") or "").strip()
    if (translated and OL_LANGUAGES.get(lang, "spa") in (edition.get("language") or [])
            and not NOT_THE_BOOK.search(translated)
            and 0.5 <= len(translated) / len(original) <= 2
            and re.findall(r"\d+", translated) == re.findall(r"\d+", original)):
        return translated, edition.get("cover_i") or work.get("cover_i")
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
