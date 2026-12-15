"""
Portadas guardadas en Readcrumbs: salen al momento, sin esperar a nadie.

Open Library tiene millones de portadas, pero servirlas le cuesta: cuando
el navegador pide https://covers.openlibrary.org/b/id/123-M.jpg, Open
Library no envía la imagen, sino que le "redirige" a archive.org, que la
saca de dentro de un .zip. Son dos o tres viajes, y a veces tarda varios
segundos. Mientras tanto, en la página se ve un hueco.

Por eso las portadas se piden UNA vez desde el servidor y se guardan en
la tabla covers (migración 004). Después:

    tu navegador ──► /portadas/123-M.jpg ──► nuestro servidor
                                             (memoria → base de datos →
                                              y solo si no la tiene,
                                              Open Library)

1. Si la tenemos en memoria, sale al instante.
2. Si no, la leemos de la base de datos (y queda en memoria).
3. Si tampoco, la descargamos de Open Library, la guardamos y la enviamos.
   Así cada portada se descarga una sola vez, la pida quien la pida.

Además, el navegador la guarda un año (Cache-Control "immutable"): el
número de una portada de Open Library nunca cambia de imagen, así que en
la segunda visita ni siquiera la pide.

Para que casi nunca haga falta el paso 3, openlibrary.py descarga por
adelantado las portadas de Inicio, y prefetch_library() las de los libros
que tenéis en vuestras bibliotecas.

¿Y el espacio? Una portada mediana ocupa unos 15-30 KB. Las que nadie ha
visto en 60 días y no están en ninguna biblioteca se borran (cleanup):
si alguien vuelve a necesitarlas, se descargan otra vez.
"""

import logging
import re
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import psycopg

from .config import DATABASE_URL, SITE_URL

USER_AGENT = f"Readcrumbs/1.0 ({SITE_URL})"
TIMEOUT_SECONDS = 20
MAX_BYTES = 2_000_000                # una portada mediana pesa mucho menos; esto frena sorpresas
MEMORY_BYTES = 40_000_000            # hasta ~40 MB de portadas en memoria (unas 2.000)
KEEP_DAYS = 60                       # las que nadie ve en 60 días se pueden borrar
PREFETCH_WORKERS = 4                 # cuántas descarga a la vez el preparador

log = logging.getLogger("readcrumbs.covers")

# Una portada se nombra por su número en Open Library y su tamaño:
# S (pequeña), M (mediana, la que usamos) o L (grande).
NAME = re.compile(r"^(\d{1,12})-([SML])\.jpg$")
OPEN_LIBRARY_URL = re.compile(r"^https://covers\.openlibrary\.org/b/id/(\d{1,12})-([SML])\.jpg$")
LOCAL_URL = re.compile(r"^/portadas/(\d{1,12})-([SML])\.jpg$")


# ---------------------------------------------------------------------------
# Direcciones
# ---------------------------------------------------------------------------
def local_url(cover_id: int, size: str = "M") -> str:
    """La dirección de una portada en Readcrumbs: /portadas/123-M.jpg"""
    return f"/portadas/{int(cover_id)}-{size}.jpg"


def normalize_url(url: str | None) -> str | None:
    """
    La dirección que guardamos en books.cover_url.

    - Si es de Open Library (https://covers.openlibrary.org/b/id/123-M.jpg),
      la cambiamos por la nuestra (/portadas/123-M.jpg).
    - Si ya es nuestra, se queda igual.
    - Cualquier otra cosa que no empiece por https:// se descarta (no
      queremos guardar direcciones raras que luego se pinten en una <img>).
    """
    url = (url or "").strip()
    match = OPEN_LIBRARY_URL.match(url)
    if match:
        return local_url(int(match[1]), match[2])
    if LOCAL_URL.match(url) or url.startswith("https://"):
        return url
    return None


def parse_local_url(url: str | None) -> tuple[int, str] | None:
    """(123, "M") a partir de /portadas/123-M.jpg; None si no es nuestra."""
    match = LOCAL_URL.match(url or "")
    return (int(match[1]), match[2]) if match else None


# ---------------------------------------------------------------------------
# Leer una portada (lo que usa la ruta /portadas/...)
# ---------------------------------------------------------------------------
# _memory es un "LRU" (least recently used): un diccionario ordenado en el
# que cada portada que se usa pasa al final. Cuando se llena, se tiran las
# del principio, que son las que hace más tiempo que nadie pide.
_memory: "OrderedDict[tuple[int, str], bytes]" = OrderedDict()
_memory_bytes = 0
_memory_lock = threading.Lock()

# Un candado por portada: si veinte visitas piden a la vez una que aún no
# tenemos, solo la primera la descarga; las demás esperan y usan esa.
_download_locks: dict[tuple[int, str], threading.Lock] = {}
_download_locks_guard = threading.Lock()

# Las que Open Library no nos ha dado: {portada: cuándo}. Durante una hora
# no volvemos a preguntar por ellas (así un libro sin portada no hace que
# preguntemos a Open Library en cada visita).
_missing: dict[tuple[int, str], float] = {}
MISSING_SECONDS = 60 * 60

# Las que se han visto hoy, para apuntarlo en la base de datos de una vez
# (ver flush_used). Así no escribimos en la base de datos en cada visita.
_seen: set[tuple[int, str]] = set()


def from_memory(cover_id: int, size: str) -> bytes | None:
    """La portada si está en memoria; None si no. Nunca hace esperar."""
    _seen.add((cover_id, size))
    return _from_memory((cover_id, size))


def get(cover_id: int, size: str) -> bytes | None:
    """La imagen JPEG de una portada, o None si no existe o no se puede bajar."""
    key = (cover_id, size)
    _seen.add(key)

    image = _from_memory(key)
    if image is not None:
        return image

    image = _from_database(key)
    if image is not None:
        _to_memory(key, image)
        return image

    with _download_locks_guard:
        lock = _download_locks.setdefault(key, threading.Lock())
    with lock:
        image = _from_memory(key)          # quizá la ha bajado otra visita mientras esperábamos
        if image is not None:
            return image
        if time.time() - _missing.get(key, 0) < MISSING_SECONDS:
            return None                    # hace poco que no nos la dieron
        image = _download(cover_id, size)
        if image is None:
            _missing[key] = time.time()
            return None
        _missing.pop(key, None)
        _save(key, image)
        _to_memory(key, image)
        return image


def _from_memory(key):
    with _memory_lock:
        image = _memory.get(key)
        if image is not None:
            _memory.move_to_end(key)       # la acabamos de usar: al final de la cola
        return image


def _to_memory(key, image: bytes) -> None:
    global _memory_bytes
    with _memory_lock:
        if key in _memory:
            return
        _memory[key] = image
        _memory_bytes += len(image)
        while _memory_bytes > MEMORY_BYTES and _memory:
            _old_key, old = _memory.popitem(last=False)    # la que hace más que nadie pide
            _memory_bytes -= len(old)


def _from_database(key) -> bytes | None:
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            row = conn.execute("SELECT image FROM covers WHERE cover_id = %s AND size = %s", list(key)).fetchone()
    except psycopg.Error:
        log.exception("No se pudo leer la portada de la base de datos")
        return None
    return bytes(row[0]) if row else None


def _save(key, image: bytes) -> None:
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute(
                """INSERT INTO covers (cover_id, size, image) VALUES (%s, %s, %s)
                   ON CONFLICT (cover_id, size) DO NOTHING""",
                [key[0], key[1], image],
            )
    except psycopg.Error:
        log.exception("No se pudo guardar la portada")


def _download(cover_id: int, size: str) -> bytes | None:
    """
    Pide la portada a Open Library. urllib sigue solo la redirección a
    archive.org. "?default=false" hace que, si la portada no existe,
    Open Library conteste "404 no encontrada" en vez de una imagen en blanco.
    """
    url = f"https://covers.openlibrary.org/b/id/{cover_id}-{size}.jpg?default=false"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                image = response.read(MAX_BYTES + 1)
            # Comprobamos que de verdad es un JPEG (empieza por FF D8) y que
            # no es enorme, antes de guardarlo y enviarlo como imagen.
            if len(image) > MAX_BYTES or not image.startswith(b"\xff\xd8"):
                return None
            return image
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None                # esa portada no existe: no insistimos
        except (OSError, ValueError):
            pass                           # sin red o tiempo agotado: un intento más
        time.sleep(1)
    log.warning("Open Library no nos ha dado la portada %s-%s", cover_id, size)
    return None


# ---------------------------------------------------------------------------
# Por adelantado (lo llama el "preparador" de openlibrary.py)
# ---------------------------------------------------------------------------
def prefetch(keys: list[tuple[int, str]]) -> int:
    """
    Descarga las portadas que falten de esa lista y las deja en memoria.
    Devuelve cuántas ha descargado.

    Va de PREFETCH_WORKERS en PREFETCH_WORKERS con un ThreadPoolExecutor
    (un grupo de hilos que se reparten el trabajo): cada portada tarda uno
    o dos segundos en llegar de archive.org, y de una en una las ~800 de
    Inicio tardarían media hora. Cuatro a la vez es bastante más rápido y
    sigue siendo poco para Open Library (pedir portadas por su número no
    tiene límite).
    """
    keys = list(dict.fromkeys(keys))       # sin repetidas, en el mismo orden
    if not keys:
        return 0
    _seen.update(keys)
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            rows = conn.execute(
                """SELECT cover_id, size, image FROM covers
                   WHERE (cover_id, size) IN (SELECT * FROM unnest(%s::bigint[], %s::text[]))""",
                [[k[0] for k in keys], [k[1] for k in keys]],
            ).fetchall()
    except psycopg.Error:
        log.exception("No se pudo consultar qué portadas tenemos")
        return 0
    have = set()
    for cover_id, size, image in rows:
        have.add((cover_id, size))
        _to_memory((cover_id, size), bytes(image))     # despiertan ya en memoria

    def download(key) -> bool:
        ok = get(*key) is not None
        time.sleep(0.2)                    # una pequeña pausa entre portada y portada
        return ok

    missing = [key for key in keys if key not in have]
    with ThreadPoolExecutor(max_workers=PREFETCH_WORKERS) as pool:
        return sum(pool.map(download, missing))


def prefetch_library(limit: int = 200) -> int:
    """Las portadas de los libros que están en alguna biblioteca y aún no tenemos."""
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            urls = [r[0] for r in conn.execute(
                """SELECT DISTINCT b.cover_url
                   FROM books b JOIN user_books ub ON ub.book_id = b.id
                   WHERE b.cover_url LIKE '/portadas/%%'
                     AND NOT EXISTS (
                         SELECT 1 FROM covers c
                         WHERE '/portadas/' || c.cover_id || '-' || c.size || '.jpg' = b.cover_url)
                   LIMIT %s""",
                [limit],
            ).fetchall()]
    except psycopg.Error:
        log.exception("No se pudo consultar las portadas de las bibliotecas")
        return 0
    return prefetch([key for key in map(parse_local_url, urls) if key])


# ---------------------------------------------------------------------------
# Limpieza
# ---------------------------------------------------------------------------
def flush_used() -> None:
    """Apunta en la base de datos qué portadas se han visto (columna used_on)."""
    if not _seen:
        return
    keys = list(_seen)
    _seen.clear()
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            conn.execute(
                """UPDATE covers SET used_on = current_date
                   WHERE used_on < current_date
                     AND (cover_id, size) IN (SELECT * FROM unnest(%s::bigint[], %s::text[]))""",
                [[k[0] for k in keys], [k[1] for k in keys]],
            )
    except psycopg.Error:
        log.exception("No se pudo apuntar el uso de las portadas")


def cleanup() -> int:
    """
    Borra las portadas que nadie ha visto en KEEP_DAYS días y que no son
    de ningún libro guardado en una biblioteca. Devuelve cuántas ha borrado.
    """
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            deleted = conn.execute(
                """DELETE FROM covers c
                   WHERE c.used_on < current_date - %s
                     AND NOT EXISTS (
                         SELECT 1 FROM books b JOIN user_books ub ON ub.book_id = b.id
                         WHERE b.cover_url = '/portadas/' || c.cover_id || '-' || c.size || '.jpg')""",
                [KEEP_DAYS],
            ).rowcount
    except psycopg.Error:
        log.exception("No se pudo limpiar las portadas viejas")
        return 0
    return deleted
