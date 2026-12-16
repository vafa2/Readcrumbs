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
    works, other = _get_pair(path, params, key)
    return clean_works(works, lang, other)[:limit]


def tag_books(slug: str, order: str, limit: int = 12, lang: str = "es") -> list[dict]:
    """Los libros de una etiqueta, los más leídos o los mejor valorados."""
    path, params, key = _tag_query(slug, order, lang)
    works, other = _get_pair(path, params, key)
    works = clean_works(works, lang, other)[:limit]
    genre = TAGS_BY_SLUG[slug][2]
    for work in works:
        work["genre"] = genre
    return works


def other_language(lang: str) -> str:
    """El otro idioma de la app: "es" → "en" y "en" → "es"."""
    return "en" if lang == "es" else "es"


def _get_pair(path: str, params: dict, key: str) -> tuple[list[dict], list[dict] | None]:
    """
    La misma lista en los DOS idiomas de la app.

    ¿Por qué dos? Open Library guarda cada libro como una "obra" con muchas
    ediciones (en español, en inglés, en francés...). Al pedir una lista
    con lang=es nos dice cuál es su mejor edición en español, pero no cuál
    es la inglesa, y al revés. Con las dos sabemos el título en español Y
    en inglés de cada libro (ver clean_works). No cuesta casi nada: el
    preparador ya tiene las dos copias de cada lista de Inicio.

    Si la del otro idioma falla, devolvemos None en su lugar y seguimos.
    """
    works = _get_json(path, params).get(key, [])
    try:
        other = _get_json(path, {**params, "lang": other_language(params.get("lang", "es"))}).get(key, [])
    except OpenLibraryError:
        other = None
    return works, other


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
    url = _url(path, params)

    saved = _memory.get(url) or _read_saved(url)
    if saved:
        _memory[url] = saved
        fetched_at, data = saved
        if time.time() - fetched_at > CACHE_SECONDS:
            _refresh_in_background(url)
        return data

    return _fetch_once(url, TIMEOUT_SECONDS)


def saved_json(path: str, params: dict) -> tuple[float, dict] | None:
    """
    La copia que tengamos de esa consulta, SIN preguntar nunca a Open
    Library: (cuándo la pedimos, datos) o None si no hay ninguna.

    La usa el motor de recomendaciones (recommender.py), que prefiere
    enseñarte YA lo que tiene y pedir lo que falta en segundo plano.
    """
    url = _url(path, params)
    saved = _memory.get(url) or _read_saved(url)
    if saved:
        _memory[url] = saved
    return saved


def refresh(path: str, params: dict) -> dict:
    """
    Pide la consulta a Open Library AHORA (con la paciencia del segundo
    plano) y guarda la copia. Lanza OpenLibraryError si no contesta.
    """
    return _fetch_once(_url(path, params), BACKGROUND_TIMEOUT_SECONDS, older_than=time.time() - 60)


def fetch_now(path: str, params: dict) -> dict:
    """
    Pregunta a Open Library sin mirar ni guardar copias. Para consultas que
    solo se hacen una vez (por ejemplo, "¿de qué temas es este libro?",
    cuya respuesta guarda el motor en su propia tabla). Lanza
    OpenLibraryError si no contesta.
    """
    return _download(_url(path, params), BACKGROUND_TIMEOUT_SECONDS)


def _url(path: str, params: dict) -> str:
    return f"{BASE}{path}?{urllib.parse.urlencode(params)}"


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
#   3. Busca los temas de los libros de vuestras bibliotecas que aún no
#      conozca el motor de recomendaciones (ver recommender.py).
#   4. Descarga las portadas de los libros de vuestras bibliotecas.
#   5. Una vez al día, borra las portadas que ya nadie ve.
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
            # Los temas de los libros de vuestras bibliotecas que aún no
            # conocemos (los necesita el motor de recomendaciones). Se
            # importa aquí dentro porque recommender.py importa este archivo.
            from . import recommender
            recommender.prepare_libraries()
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
    ready = []                            # (datos, en qué clave vienen, idioma, parámetros)
    for path, params, key, lang in _all_queries():
        url = _url(path, params)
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
        ready.append((path, params, key, lang, data))
    # Con las dos versiones de cada lista (español e inglés) ya sabemos el
    # título, y por tanto la portada, que se verá en cada idioma.
    by_url = {_url(path, params): data for path, params, _key, _lang, data in ready}
    for path, params, key, lang, data in ready:
        other = by_url.get(_url(path, {**params, "lang": other_language(lang)}))
        works = clean_works(data.get(key, []), lang, other.get(key, []) if other else None)[:LIST_SIZE]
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
# Letras japonesas, chinas, coreanas, cirílicas, griegas, árabes y hebreas.
OTHER_ALPHABETS = re.compile(r"[\u0370-\u03ff\u0400-\u04ff\u0590-\u06ff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")

# Si la "edición en español" tiene estas palabras, no es el libro sino una
# guía o un resumen sobre él: mejor quedarnos con el título original.
NOT_THE_BOOK = re.compile(r"\b(gu[ií]a|resumen|an[aá]lisis|cuaderno|summary|workbook|study)\b", re.IGNORECASE)


def clean_works(works: list[dict], lang: str = "es", other: list[dict] | None = None) -> list[dict]:
    """
    Las obras de una lista de Open Library, ya como libros de Readcrumbs.

    `works` es la lista pedida en el idioma de la app (`lang`) y `other`,
    la MISMA lista pedida en el otro idioma (ver _get_pair), o None si no
    la tenemos. Con las dos sabemos el título de cada libro en español y
    en inglés (ver _titles). Se quedan fuera:
      · los estuches y packs de varios libros (ver is_bundle);
      · los libros sin edición ni en español ni en inglés: su título
        saldría en francés, en alemán...;
      · los repetidos: a veces Open Library tiene la misma obra dos veces
        (por ejemplo, una ficha aparte para la traducción francesa). Si
        dos obras comparten título (en español o en inglés) y autor, nos
        quedamos con la primera, que es la más leída.
    """
    others = {w.get("key"): w for w in (other or [])}
    result = []
    seen = set()
    for work in works:
        key = work.get("key") or ""
        if not WORK_KEY.match(key) or not work.get("title"):
            continue
        if is_bundle(work["title"]):
            continue                       # un estuche: "Libro 1 / Libro 2 / Libro 3", "Box set"...
        twin = others.get(key)
        complete = other is not None and twin is not None
        es_work, en_work = (work, twin) if lang == "es" else (twin, work)
        title_es, title_en, cover_es, cover_en = _titles(work["title"], es_work, en_work)
        if lang == "es":
            title, cover_id = (title_es, cover_es) if title_es else (title_en, cover_en)
        else:
            title, cover_id = (title_en, cover_en) if title_en else (title_es, cover_es)
        if not title:
            continue                       # ni en español ni en inglés: no lo podrías leer
        cover_id = cover_id or work.get("cover_i")
        if not cover_id:
            continue                       # sin portada queda feo en Inicio
        if any(is_bundle(x) or _unreadable(x) for x in (title, title_es, title_en) if x):
            continue                       # título (o parte) en otro alfabeto (japonés, ruso...), o un estuche
        authors = [a for a in (work.get("author_name") or [])[:3] if a]
        author = title_key(authors[0]) if authors else ""
        same = {(title_key(x), author) for x in (title, title_es, title_en) if x}
        if same & seen:
            continue                       # el mismo libro otra vez (otra ficha de la misma obra)
        seen |= same
        result.append({
            "ol_key": key,
            "title": title[:300],          # el título que se ve, en el idioma de la app
            # Los dos títulos, para guardarlos en books.title y books.title_en.
            # Si no tenemos la lista en el otro idioma, el de ese idioma no lo
            # sabemos (None) y `complete` lo dice.
            "title_es": (title_es or title_en or "")[:300] or None,
            "title_en": (title_en or "")[:300] or None,
            "complete": complete,
            "original_title": work["title"][:300],
            "authors": authors,
            "published_year": _year(work.get("first_publish_year")),
            "pages": _pages(work.get("number_of_pages_median")),
            "cover_id": int(cover_id),
            "cover_url": covers.local_url(cover_id),     # /portadas/123-M.jpg (ver covers.py)
            "genre": genre_from_subjects(work.get("subject") or []),
            # Los temas, ya limpios: los usa el motor de recomendaciones.
            "subjects": clean_subjects(work.get("subject") or []),
            # Las claves de sus autores en Open Library, [(clave, nombre)],
            # si se pidieron (el motor las pide para "Más de autores...").
            "author_keys": _author_keys(work),
            # En qué idiomas tiene ediciones ("spa", "eng"...), si se pidió.
            "languages": work.get("language"),
            # Lo que dicen los lectores de Open Library:
            "rating": round(work["ratings_average"], 2) if work.get("ratings_average") else None,
            "ratings": work.get("ratings_count") or 0,
            "reading_now": work.get("currently_reading_count") or 0,
            "read": work.get("already_read_count") or 0,
            "want": work.get("want_to_read_count") or 0,
        })
    return result


def _unreadable(title: str) -> bool:
    """¿Tiene letras de otro alfabeto (japonés, ruso...) o ninguna letra?"""
    return not re.search(r"[A-Za-zÀ-ÿ]", title) or bool(OTHER_ALPHABETS.search(title))


AUTHOR_KEY = re.compile(r"^OL\d+A$")


def _author_keys(work: dict) -> list[list[str]]:
    keys = work.get("author_key") or []
    names = work.get("author_name") or []
    return [[k, n] for k, n in zip(keys, names) if isinstance(k, str) and AUTHOR_KEY.match(k) and n][:3]


def _titles(original: str, es_work: dict | None, en_work: dict | None) -> tuple[str | None, str | None, int | None, int | None]:
    """
    El título del libro en español y en inglés, con la portada de cada
    edición: (título_es, título_en, portada_es, portada_en). None donde no
    hay edición en ese idioma (o no lo sabemos).

    `es_work` es la obra tal y como llega en la lista pedida con lang=es
    (su "mejor edición" es la española, si existe) y `en_work`, la de la
    lista con lang=en.
    """
    title_es, cover_es = _edition_title(es_work, "spa", original)
    title_en, cover_en = _edition_title(en_work, "eng", original)
    return title_es, title_en, cover_es, cover_en


def _edition_title(work: dict | None, language: str, original: str) -> tuple[str | None, int | None]:
    """
    El título de la edición de `work` en ese idioma ("spa" o "eng") si
    Open Library la tiene y parece el mismo libro; si no, (None, None).

    "Parecer el mismo libro" es una comprobación sencilla, porque los
    datos de Open Library los mete gente y a veces hay errores:
      - que no sea una guía o un resumen del libro;
      - que no mida menos de la mitad ni más del doble que el original;
      - que tenga los mismos números ("Las 48 leyes del poder" sí, para
        "The 48 Laws of Power"; "Mil novecientos ochenta y cuatro" no,
        para "1984").
    Si la edición es de ese idioma pero no pasa la comprobación, usamos el
    título original de la obra ("1984"): sabemos que hay edición en ese
    idioma, solo que su título está mal escrito o es otra cosa.
    """
    if not work:
        return None, None
    editions = (work.get("editions") or {}).get("docs") or []
    edition = editions[0] if editions else {}
    if language not in (edition.get("language") or []):
        return None, None
    translated = (edition.get("title") or "").strip()
    cover = edition.get("cover_i") or work.get("cover_i")
    if (translated and not NOT_THE_BOOK.search(translated)
            and 0.5 <= len(translated) / len(original) <= 2
            and re.findall(r"\d+", translated) == re.findall(r"\d+", original)):
        return translated, cover
    return original, work.get("cover_i")


# ---------------------------------------------------------------------------
# Estuches y packs
# ---------------------------------------------------------------------------
# Open Library también tiene "obras" que en realidad son varios libros
# vendidos juntos: "A Court of Thorns and Roses / A Court of Mist and Fury
# / ...", "Harry Potter Box Set", "The Hunger Games Trilogy", "Books 1-3"...
# No son un libro que puedas marcar como leído, así que no los enseñamos
# en ninguna lista. Esto los reconoce por el título:
BUNDLE = re.compile(
    r"\s/\s"                                             # "Libro 1 / Libro 2"
    r"|\b(box(ed)?[ -]?sets?|boxset|slipcase|gift set|set of \d+|trilog(y|ía|ia)|tetralog(y|ía|ia)"
    r"|saga completa|obra completa|complete (series|saga|set|collection)|collection|colecci[oó]n"
    r"|omnibus|estuche|bundle)\b"
    r"|\b(books?|libros?|vol(ume)?s?\.?|tomos?|novels?|novelas?) ?#?\d+ ?(-|–|&|y|and|to|a) ?#?\d+\b"   # "Books 1-3", "Libros 1 y 2"
    r"|\b\d+ ?[-–] ?\d+\)|\b1 ?[-–] ?[2-9]\b"              # "(1-3)", "Harry Potter 1-7"
    r"|\b\d+[- ]in[- ](1|one)\b|\b\d+ (books|libros|novels|novelas)\b"  # "3-in-1", "7 books"
    r"|\(series\)",
    re.IGNORECASE,
)


def is_bundle(title: str | None) -> bool:
    """¿Es un pack ("Libro 1 / Libro 2", "Box Set", "Trilogy", "Books 1-3"...) y no un libro suelto?"""
    return bool(BUNDLE.search(title or ""))


def title_key(title: str | None) -> str:
    """
    El título "en bruto", para saber si dos libros son el mismo aunque
    estén escritos distinto: sin tildes, sin mayúsculas, sin signos y sin
    subtítulo. "Kafka en la orilla: Novela" → "kafka en la orilla".
    """
    import unicodedata
    text = unicodedata.normalize("NFKD", (title or "").split(":")[0].lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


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


# ---------------------------------------------------------------------------
# Los temas (subjects), limpios
# ---------------------------------------------------------------------------
# Los temas de Open Library los escribe mucha gente distinta, así que
# vienen revueltos. Por ejemplo, los de "Harry Potter y la piedra
# filosofal" incluyen "Magic", "Magic in fiction", "Magic, fiction",
# "MAGIA", "Reading Level-Grade 9", "New York Times bestseller",
# "Fiction, fantasy, general"... clean_subjects() los deja así:
#   · en minúsculas y sin tildes ("magia" y "MAGIA" son lo mismo);
#   · sin coletillas: "Magic in fiction" y "Magic, fiction" → "magic";
#     "Fiction, fantasy, general" → "fantasy";
#   · con los sinónimos más comunes juntos: "Fantasy fiction" → "fantasy";
#   · sin los que no dicen nada del libro ("Fiction", "Large type books",
#     "Reading Level-Grade 9", "In library"...).
# Las series se guardan como "series:harry potter": que te guste un libro
# de una serie es una pista muy buena para el siguiente.
MAX_SUBJECTS = 40

SUBJECT_ALIASES = {
    "fantasy fiction": "fantasy", "fantasy & magic": "fantasy", "fantasy literature": "fantasy",
    "horror fiction": "horror", "horror tales": "horror", "horror stories": "horror",
    "detective and mystery stories": "mystery", "mystery and detective stories": "mystery",
    "mystery fiction": "mystery", "detective and mystery fiction": "mystery", "mysteries": "mystery",
    "thrillers": "thriller", "suspense fiction": "suspense", "thrillers & suspense": "thriller",
    "love stories": "romance", "romance fiction": "romance", "romantic fiction": "romance",
    "science-fiction": "science fiction", "sci-fi": "science fiction",
    "historical": "historical fiction", "psychological": "psychological fiction",
    "juvenile fiction": "juvenile", "juvenile literature": "juvenile", "juvenile works": "juvenile",
    "children's fiction": "juvenile", "children's stories": "juvenile", "children's literature": "juvenile",
    "ficcion juvenil": "juvenile", "novela juvenil": "juvenile", "child and youth fiction": "juvenile",
    "literature and fiction, juvenile": "juvenile", "romans, nouvelles, etc. pour la jeunesse": "juvenile",
    "young adult fiction": "young adult", "young adult literature": "young adult",
    "humorous fiction": "humor", "humorous stories": "humor", "wit and humor": "humor", "humour": "humor",
    "humorous": "humor", "dystopias": "dystopia", "dystopian fiction": "dystopia", "dystopian": "dystopia",
    "adventure stories": "adventure", "adventure and adventurers": "adventure", "action & adventure": "adventure",
    "graphic novels": "comics", "comic books, strips": "comics", "cartoons and comics": "comics",
    "comics & graphic novels": "comics", "classic literature": "classics", "classic": "classics",
    "families": "family", "family life": "family",
    "self-help techniques": "self-help", "self-actualization": "self-help", "personal growth": "self-help",
    "autobiography": "biography", "biographies": "biography", "memoirs": "memoir",
    "short stories (single author)": "short stories",
    # Algunos temas vienen en español: los juntamos con su versión inglesa,
    # que es la que usa casi todo el catálogo.
    "magia": "magic", "magos": "wizards", "brujas": "witches", "dragones": "dragons", "vampiros": "vampires",
    "fantasmas": "ghosts", "fantasia": "fantasy", "ciencia ficcion": "science fiction", "misterio": "mystery",
    "terror": "horror", "novela historica": "historical fiction", "poesia": "poetry", "cuentos": "short stories",
    "amistad": "friendship", "familia": "family", "amor": "love", "muerte": "death", "guerra": "war",
    "historia": "history", "mujeres": "women", "hermanas": "sisters", "hermanos": "brothers and sisters",
    "estudiantes": "students", "escuelas": "schools", "relaciones hombre-mujer": "man-woman relationships",
    "relaciones familiares": "family relationships", "viajes en el tiempo": "time travel", "soledad": "loneliness",
    "memoria": "memory", "duelo": "grief", "humor": "humor", "biografia": "biography", "autobiografia": "biography",
    "filosofia": "philosophy", "psicologia": "psychology", "novela psicologica": "psychological fiction",
    "novela policiaca": "mystery", "novela romantica": "romance", "adolescentes": "teenagers",
}

SUBJECT_JUNK = {
    "fiction", "general", "literature", "novel", "novels", "roman", "romans", "romans, nouvelles",
    "novela", "novelas", "ficcion", "nonfiction", "non-fiction", "readers", "texts", "specimens",
    "spanish", "english", "english language", "english literature", "american literature",
    "english fiction", "american fiction", "british and irish fiction", "continental european fiction",
    "contemporary", "literary", "adaptations", "histoire", "history and criticism",
    "criticism and interpretation", "early works to 1800", "manuscripts", "pictorial works",
    "open_syllabus_project", "long now manual for civilization", "new york times reviewed",
    "accessible book", "protected daisy", "in library", "lending library", "fiction in english",
    "translations", "large print", "audiobooks", "ebooks", "e-books", "drama", "juvenile audience",
    "spanish fiction", "spanish literature", "french literature", "german literature",
    "literature and fiction", "fiction and literature", "american", "british",
}

SUBJECT_JUNK_PATTERN = re.compile(
    r"reading level|grade \d|nyt:|collectionid|translations? (into|from)|award|staff picks|bestseller"
    r"|large (type|print)|language materials|in library|protected daisy|accessible book|internet archive"
    r"|overdrive|^\d+$|\bpopular print\b|^[^a-z]*$|publication type|fictional works|language books"
)


def clean_subjects(raw: list[str]) -> list[str]:
    """Los temas de una obra de Open Library, limpios y sin repetir (como mucho 40)."""
    result: list[str] = []
    seen: set[str] = set()
    for subject in raw:
        clean = _clean_subject(subject)
        if clean and clean not in seen:
            seen.add(clean)
            result.append(clean)
            if len(result) >= MAX_SUBJECTS:
                break
    return result


def _clean_subject(subject: str) -> str | None:
    if not isinstance(subject, str):
        return None
    text = subject.strip()
    if text.lower().startswith("series:"):            # "series:Harry_Potter" → "series:harry potter"
        name = _plain(text[7:].replace("_", " "))
        return f"series:{name}" if 2 <= len(name) <= 60 else None
    text = _plain(text)
    text = re.sub(r"\s*\([^)]*\)", "", text)            # fuera los paréntesis: "(Fictitious character)"
    text = text.replace(" / ", ", ").strip(" ,.;:-")
    if text.startswith("fiction, "):                   # "fiction, fantasy, general" → "fantasy"
        parts = [p for p in text.split(", ")[1:] if p and p != "general"]
        if not parts:
            return None
        text = parts[0]
    text = re.sub(r"(,| in) fiction$", "", text)        # "magic in fiction", "magic, fiction" → "magic"
    text = re.sub(r", juvenile (fiction|literature)$", "", text)
    text = SUBJECT_ALIASES.get(text, text)
    if text in SUBJECT_JUNK or SUBJECT_JUNK_PATTERN.search(text):
        return None
    if not 3 <= len(text) <= 50:
        return None
    return text


def _plain(text: str) -> str:
    """En minúsculas, sin tildes y con un solo espacio entre palabras: "Ficción  Juvenil" → "ficcion juvenil"."""
    import unicodedata
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip()
