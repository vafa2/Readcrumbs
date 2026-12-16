"""
El motor de recomendaciones de Para ti.

Decide qué libros enseñarte en "Tu próxima lectura" (la apuesta del día y
"También te pueden gustar"), en "Más de autores que te gustan", en
"¿Qué te apetece hoy?" y en "Porque te gustó..." de Inicio.

¿POR QUÉ NO ELASTICSEARCH?
Elasticsearch es un buscador muy potente, pero es un programa aparte que
necesita su propio servidor y bastante memoria (1-2 GB como poco). En el
plan gratis de Render tenemos 512 MB para todo. Para lo que hace falta
aquí (comparar unos cientos de libros con tus gustos) bastan Postgres y
unas cuentas en Python, que además se pueden leer y entender. La idea de
fondo (TF-IDF, ver el paso 1) es la misma que usa Elasticsearch.

LA IDEA, EN TRES PASOS

1. TU PERFIL: QUÉ TE GUSTA
   Miramos todos los libros de tu biblioteca, no solo los que tienen
   nota, y cada uno cuenta con un peso:
       5 migas ......... +1        leído sin nota ...... +0,5
       4 migas ......... +0,56     leyendo ............. +0,6
       3 migas ......... +0,11     quiero leer ......... +0,3
       2 migas ......... −0,33     abandonado .......... −0,4
       1 miga .......... −0,78     "No me interesa" .... −0,5
   Lo que leíste hace años pesa algo menos que lo de este año, porque
   los gustos cambian.

   De cada libro sabemos sus "rasgos": sus temas de Open Library
   ("magic", "dragons", "time travel"...), sus autores, su serie y su
   género. Sumando los rasgos de todos tus libros, cada uno multiplicado
   por el peso del libro, sale tu perfil. Algo así:
       magic +3,1 · dragons +2,4 · Brandon Sanderson +1,8 · horror −0,7

   No todos los rasgos dicen lo mismo: que un libro sea "fiction" no dice
   casi nada (lo son miles), pero "time travel" dice mucho. Por eso cada
   rasgo pesa más cuantos MENOS libros lo tienen. Eso se llama TF-IDF.

2. LOS CANDIDATOS
   Libros que no tienes: los de nuestro catálogo (las listas de Inicio,
   lo que leen otras personas de Readcrumbs...) y, además, búsquedas en
   Open Library hechas a tu medida: lo mejor valorado de tus temas
   favoritos y lo más leído de tus autores favoritos. Esas búsquedas se
   hacen en segundo plano (nadie espera por ellas) y se guardan unos días.

3. LA PUNTUACIÓN
   Para cada candidato medimos cuánto se parecen sus rasgos a tu perfil
   con la "similitud del coseno": un número entre −1 (lo contrario de lo
   que te gusta) y 1 (justo lo que te gusta). Le sumamos un poco por:
     · lo que opinan en Readcrumbs las personas con gustos parecidos a
       los tuyos (antes era todo el motor; ahora es un ingrediente más,
       porque con pocas cuentas no daba para mucho);
     · su nota en Open Library, para no recomendar libros que gustan poco.
   El % de afinidad compara esa similitud con la de tus libros favoritos:
   un 95 % quiere decir "se parece a tu perfil tanto como los libros que
   más te han gustado".

Y LOS MOTIVOS ("Magia y dragones, como en El Hobbit, que te gustó") salen
de las mismas cuentas: el libro tuyo que más se le parece y los temas
que comparten.

Los temas de cada libro se guardan en las tablas book_subjects y
book_features (migración 006).
"""

import logging
import math
import queue
import threading
import time
from datetime import date

import psycopg
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from . import openlibrary
from .common import affinities, book_cards, sharing_friend_ids
from .config import DATABASE_URL
from .i18n import EN, current_language, genre_name, t

log = logging.getLogger("readcrumbs.recommender")


# ---------------------------------------------------------------------------
# Los números del motor (todos se pueden tocar)
# ---------------------------------------------------------------------------
# Peso de un libro de tu biblioteca SIN nota, según su estado.
STATUS_WEIGHT = {"leido": 0.5, "leyendo": 0.6, "quiero_leer": 0.3, "abandonado": -0.4}
DISMISSED_WEIGHT = -0.5        # "No me interesa"
PROFILE_BOOKS = 400            # como mucho, los 400 libros que más dicen de ti

# Cuánto pesa cada tipo de rasgo (antes de mirar lo raro que es).
KIND_WEIGHT = {"tema": 1.0, "serie": 1.6, "autor": 1.0, "genero": 0.3}

# Cuánto suma cada ingrediente a la similitud (que va de −1 a 1).
QUALITY_BONUS = 0.04           # nota en Open Library
POPULARITY_BONUS = 0.03        # cuánta gente lo ha leído en Open Library
READERS_BONUS = 0.12           # lo que opinan lectores de Readcrumbs con tus gustos
RECOMMENDED_BONUS = 0.06       # un amigo te lo ha recomendado

CANDIDATES = 400               # cuántos candidatos puntuamos como mucho
SHORT_BOOK_PAGES = 220         # a partir de aquí ya no es "un libro corto"
PERSONAL_MAX_AGE = 3 * 24 * 60 * 60   # las búsquedas a tu medida se renuevan cada 3 días
TITLE_LOOKUPS = 10             # libros sin clave de Open Library que buscamos por título en cada vuelta
MIN_READERS = 5                # libros de Open Library con menos lectores no se recomiendan (suelen
                               # ser ediciones repetidas, en otro idioma o revistas)

# Temas demasiado generales para buscar "lo mejor de este tema" en Open Library.
TOO_GENERAL = {"history", "love", "women", "family", "juvenile", "young adult", "classics", "students",
               "social life and customs", "interpersonal relations", "conduct of life", "fiction"}


def rating_weight(rating: float) -> float:
    """De la nota (0,5 a 5) al peso del libro (−1 a +1). El 2,75 es el punto neutro."""
    return max(-1.0, min(1.0, (rating - 2.75) / 2.25))


# ---------------------------------------------------------------------------
# Los ánimos de "¿Qué te apetece hoy?" → temas de Open Library
# ---------------------------------------------------------------------------
# Un libro encaja con un ánimo si alguien de Readcrumbs le puso esa
# etiqueta o si tiene alguno de estos temas (ya limpios, ver
# openlibrary.clean_subjects). El primero es el que buscamos en Open
# Library para tener más donde elegir.
MOOD_SUBJECTS = {
    "divertido": ["humor", "satire", "comedy", "parodies"],
    "engancha": ["suspense", "thriller", "adventure", "mystery", "crime", "action"],
    "inquietante": ["psychological fiction", "horror", "dystopia", "supernatural", "ghosts", "gothic fiction"],
    "lento": ["literary fiction", "classics", "philosophy", "domestic fiction"],
    "ligero": ["romantic comedy", "humor", "romance", "chick lit", "friendship"],
    "llorar": ["grief", "death", "loss", "bereavement", "terminally ill", "cancer"],
    "melancolico": ["loneliness", "memory", "nostalgia", "melancholy", "grief", "solitude"],
    "pensar": ["philosophy", "ethics", "dystopia", "psychology", "social problems", "political fiction"],
    "reconfortante": ["friendship", "family", "kindness", "small town life", "cats", "bookstores"],
}


# ---------------------------------------------------------------------------
# Nombres de los temas para los motivos
# ---------------------------------------------------------------------------
# Los temas de Open Library están en inglés y hay miles. Solo nombramos
# en los motivos los de esta lista, que sabemos decir bien en los dos
# idiomas ("Magia y dragones, como en El Hobbit"). Los demás cuentan
# igual para recomendar; solo que no los nombramos.
SUBJECT_NAMES = {
    "magic": ("magia", "magic"), "wizards": ("magos", "wizards"), "witches": ("brujas", "witches"),
    "dragons": ("dragones", "dragons"), "fantasy": ("fantasía", "fantasy"), "epic fantasy": ("fantasía épica", "epic fantasy"),
    "elves": ("elfos", "elves"), "quests": ("una búsqueda", "a quest"), "mythology": ("mitología", "mythology"),
    "greek mythology": ("mitología griega", "Greek mythology"), "fairy tales": ("cuentos de hadas", "fairy tales"),
    "vampires": ("vampiros", "vampires"), "ghosts": ("fantasmas", "ghosts"), "monsters": ("monstruos", "monsters"),
    "supernatural": ("lo sobrenatural", "the supernatural"), "horror": ("terror", "horror"),
    "science fiction": ("ciencia ficción", "science fiction"), "time travel": ("viajes en el tiempo", "time travel"),
    "space": ("el espacio", "space"), "outer space": ("el espacio", "outer space"),
    "space warfare": ("guerras espaciales", "space warfare"), "interplanetary voyages": ("viajes a otros planetas", "space travel"),
    "artificial intelligence": ("inteligencia artificial", "artificial intelligence"), "robots": ("robots", "robots"),
    "extraterrestrial beings": ("extraterrestres", "aliens"), "life on other planets": ("vida en otros planetas", "life on other planets"),
    "dystopia": ("distopías", "dystopias"), "totalitarianism": ("totalitarismo", "totalitarianism"),
    "post-apocalyptic fiction": ("mundos postapocalípticos", "post-apocalyptic worlds"), "survival": ("supervivencia", "survival"),
    "mystery": ("misterio", "mystery"), "detectives": ("detectives", "detectives"), "private investigators": ("detectives privados", "private investigators"),
    "murder": ("asesinatos", "murder"), "serial murderers": ("asesinos en serie", "serial killers"), "crime": ("crímenes", "crime"),
    "thriller": ("suspense", "thrillers"), "suspense": ("suspense", "suspense"), "police": ("policías", "police"),
    "spies": ("espías", "spies"), "espionage": ("espionaje", "espionage"), "revenge": ("venganza", "revenge"),
    "romance": ("amor", "romance"), "love": ("amor", "love"), "romantic comedy": ("comedia romántica", "romantic comedy"),
    "man-woman relationships": ("relaciones de pareja", "relationships"), "marriage": ("matrimonio", "marriage"),
    "friendship": ("amistad", "friendship"), "family": ("familia", "family"), "sisters": ("hermanas", "sisters"),
    "brothers and sisters": ("hermanos", "siblings"), "mothers and daughters": ("madres e hijas", "mothers and daughters"),
    "fathers and sons": ("padres e hijos", "fathers and sons"), "orphans": ("huérfanos", "orphans"),
    "coming of age": ("hacerse mayor", "coming of age"), "teenagers": ("adolescentes", "teenagers"), "schools": ("el colegio", "school"),
    "boarding schools": ("internados", "boarding schools"), "high schools": ("el instituto", "high school"),
    "grief": ("el duelo", "grief"), "death": ("la muerte", "death"), "loss": ("la pérdida", "loss"),
    "loneliness": ("la soledad", "loneliness"), "memory": ("la memoria", "memory"), "identity": ("la identidad", "identity"),
    "mental illness": ("salud mental", "mental health"), "depression": ("depresión", "depression"),
    "psychological fiction": ("novela psicológica", "psychological fiction"), "psychology": ("psicología", "psychology"),
    "philosophy": ("filosofía", "philosophy"), "ethics": ("ética", "ethics"), "existentialism": ("existencialismo", "existentialism"),
    "religion": ("religión", "religion"), "good and evil": ("el bien y el mal", "good and evil"),
    "humor": ("humor", "humor"), "satire": ("sátira", "satire"),
    "history": ("historia", "history"), "historical fiction": ("novela histórica", "historical fiction"),
    "world war, 1939-1945": ("la Segunda Guerra Mundial", "World War II"), "world war, 1914-1918": ("la Primera Guerra Mundial", "World War I"),
    "holocaust, jewish": ("el Holocausto", "the Holocaust"), "war": ("la guerra", "war"), "civil war": ("guerras civiles", "civil war"),
    "middle ages": ("la Edad Media", "the Middle Ages"), "kings and rulers": ("reyes y reinas", "kings and queens"),
    "princesses": ("princesas", "princesses"), "knights and knighthood": ("caballeros", "knights"),
    "pirates": ("piratas", "pirates"), "adventure": ("aventuras", "adventure"), "voyages and travels": ("viajes", "travel"),
    "sea stories": ("el mar", "the sea"), "islands": ("islas", "islands"),
    "politics": ("política", "politics"), "political fiction": ("novela política", "political fiction"),
    "social problems": ("problemas sociales", "social issues"), "racism": ("racismo", "racism"), "slavery": ("esclavitud", "slavery"),
    "women": ("mujeres", "women"), "feminism": ("feminismo", "feminism"), "social classes": ("clases sociales", "social class"),
    "immigrants": ("inmigración", "immigration"), "poverty": ("pobreza", "poverty"),
    "small town life": ("la vida en un pueblo", "small-town life"), "city and town life": ("la vida en la ciudad", "city life"),
    "authors": ("escritores", "writers"),
    "bookstores": ("librerías", "bookshops"), "libraries": ("bibliotecas", "libraries"),
    "art": ("arte", "art"), "music": ("música", "music"), "cooking": ("cocina", "cooking"), "food": ("comida", "food"),
    "animals": ("animales", "animals"), "cats": ("gatos", "cats"), "dogs": ("perros", "dogs"), "nature": ("naturaleza", "nature"),
    "biography": ("biografías", "biography"), "memoir": ("memorias", "memoir"), "self-help": ("crecimiento personal", "self-help"),
    "success": ("el éxito", "success"), "habits": ("hábitos", "habits"), "happiness": ("la felicidad", "happiness"),
    "poetry": ("poesía", "poetry"), "short stories": ("relatos", "short stories"), "comics": ("cómic", "comics"),
    "classics": ("clásicos", "classics"), "japan": ("Japón", "Japan"), "spain": ("España", "Spain"),
    "england": ("Inglaterra", "England"), "paris": ("París", "Paris"), "new york": ("Nueva York", "New York"),
    "london": ("Londres", "London"), "latin america": ("Latinoamérica", "Latin America"), "mexico": ("México", "Mexico"),
    "magic realism": ("realismo mágico", "magical realism"), "gothic fiction": ("novela gótica", "gothic fiction"),
    "paranormal fiction": ("lo paranormal", "the paranormal"), "witchcraft": ("brujería", "witchcraft"),
    "secrets": ("secretos", "secrets"), "betrayal": ("traiciones", "betrayal"), "courage": ("valentía", "courage"),
}

# Los textos nuevos del motor, en inglés. Se añaden a los de i18n.py al
# arrancar, así que t("...") los traduce igual que cualquier otro.
EN.update({
    "Es de **{autor}**, a quien ya has leído": "It's by **{autor}**, whom you've already read",
    "Es de **{autor}**, a quien estás leyendo ahora": "It's by **{autor}**, whom you're reading right now",
    "Es de **{autor}**, que tienes en «Quiero leer»": "It's by **{autor}**, who's on your Want to read list",
    "Es de la misma serie que **{titulo}**": "It's from the same series as **{titulo}**",
    "{temas}, como en **{titulo}**, que te gustó": "{temas}, like **{titulo}**, which you liked",
    "{temas}, como en **{titulo}**, que ya leíste": "{temas}, like **{titulo}**, which you've read",
    "{temas}, como en **{titulo}**, que estás leyendo": "{temas}, like **{titulo}**, which you're reading",
    "{temas}, como en **{titulo}**, que quieres leer": "{temas}, like **{titulo}**, which you want to read",
    "Se parece a **{titulo}**, que te gustó": "It's similar to **{titulo}**, which you liked",
    "Se parece a **{titulo}**, que ya leíste": "It's similar to **{titulo}**, which you've read",
    "Se parece a **{titulo}**, que estás leyendo": "It's similar to **{titulo}**, which you're reading",
    "Se parece a **{titulo}**, que quieres leer": "It's similar to **{titulo}**, which you want to read",
    "En Open Library lo han leído {n} personas y le dan un {media} de media":
        "{n} people have read it on Open Library, and they give it {media} on average",
    "Estamos mirando de qué van los libros de tu biblioteca para afinar tus recomendaciones. Tarda unos segundos.":
        "We're looking at what the books in your library are about to fine-tune your picks. It takes a few seconds.",
    "Gusta a quien lo leyó": "Loved by those who read it",
    "Comparte temas con **{titulo}**": "Shares themes with **{titulo}**",
})


# ---------------------------------------------------------------------------
# Guardar lo que sabemos de cada libro
# ---------------------------------------------------------------------------
# Para buscar los temas de un libro que ya tenemos (porque lo guardaste
# desde el buscador o llegó de Goodreads) solo pedimos estos campos.
FEATURE_FIELDS = "key,subject,ratings_average,ratings_count,already_read_count,author_key,author_name"


def store_features(conn: Connection, ids: dict[str, int], works: list[dict]) -> None:
    """
    Guarda los temas y la nota de las obras que nos acaba de dar Open
    Library (las listas de Inicio, las búsquedas a tu medida...). Lo llama
    save_works() en routes/trending.py. Solo escribe lo que no teníamos o
    tiene más de un mes: así casi nunca escribe nada.
    """
    book_ids = [ids[w["ol_key"]] for w in works if w["ol_key"] in ids]
    if not book_ids:
        return
    fresh = {r["book_id"] for r in conn.execute(
        "SELECT book_id FROM book_features WHERE book_id = ANY(%s) AND checked_at > now() - interval '30 days'",
        [book_ids],
    ).fetchall()}
    for work in works:
        book_id = ids.get(work["ol_key"])
        if book_id is None or book_id in fresh:
            continue
        fresh.add(book_id)
        _store_one(conn, book_id, work["ol_key"], work.get("subjects") or [],
                   work.get("rating"), work.get("ratings") or 0, work.get("read") or 0,
                   authors=work.get("author_keys") or None)


def _store_one(conn: Connection, book_id: int, ol_work: str | None, subjects: list[str],
               rating, ratings: int, readers: int, found: bool = True, authors: list | None = None) -> None:
    """
    `authors`: las claves de sus autores en Open Library. None quiere decir
    "no las pedimos" (las listas de Inicio no las piden); [] quiere decir
    "las pedimos y no tiene".
    """
    conn.execute(
        """INSERT INTO book_features (book_id, found, ol_work, ol_authors, ol_rating, ol_ratings, ol_readers, checked_at)
           VALUES (%s, %s, %s, %s, %s, %s, %s, now())
           ON CONFLICT (book_id) DO UPDATE SET found = EXCLUDED.found, ol_work = EXCLUDED.ol_work,
               ol_authors = coalesce(EXCLUDED.ol_authors, book_features.ol_authors),
               ol_rating = EXCLUDED.ol_rating, ol_ratings = EXCLUDED.ol_ratings,
               ol_readers = EXCLUDED.ol_readers, checked_at = now()""",
        [book_id, found, ol_work, Jsonb(authors) if authors is not None else None,
         round(rating, 2) if rating else None, ratings, readers],
    )
    conn.execute("DELETE FROM book_subjects WHERE book_id = %s", [book_id])
    if subjects:
        # executemany: la misma orden con muchas filas, de una tacada.
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO book_subjects (book_id, subject) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                            [(book_id, s) for s in subjects])


# Un libro "le falta" al motor si no tiene fila en book_features o si la
# tiene, pero sin las claves de sus autores (las necesita "Más de autores
# que te gustan"; las listas de Inicio no las traen).
MISSING = """(NOT EXISTS (SELECT 1 FROM book_features f WHERE f.book_id = {book})
              OR EXISTS (SELECT 1 FROM book_features f WHERE f.book_id = {book}
                         AND f.found AND f.ol_authors IS NULL AND f.ol_work IS NOT NULL))"""


def fill_features(book_ids: list[int]) -> int:
    """
    Busca en Open Library los temas de estos libros (los que aún no
    tengamos). Los que tienen clave de Open Library se piden de 40 en 40
    en una sola búsqueda; los que no, por título y autor, de uno en uno.
    Tarda: se usa en segundo plano. Devuelve cuántos ha mirado.

    Si Open Library falla dos veces, lo deja para la próxima vuelta.
    """
    if not book_ids:
        return 0
    done = failures = 0
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        books = conn.execute(
            f"""SELECT b.id, b.title, coalesce(b.ol_key, f.ol_work) AS ol_key,
                       (SELECT a.name FROM book_authors ba JOIN authors a ON a.id = ba.author_id
                         WHERE ba.book_id = b.id ORDER BY a.id LIMIT 1) AS author
                FROM books b LEFT JOIN book_features f ON f.book_id = b.id
                WHERE b.id = ANY(%s) AND {MISSING.format(book="b.id")}""",
            [list(book_ids)],
        ).fetchall()

        with_key = [b for b in books if b["ol_key"]]
        without_key = [b for b in books if not b["ol_key"]][:TITLE_LOOKUPS]
        # Los que tienen clave, de 40 en 40; los que no, de uno en uno.
        batches = [with_key[i:i + 40] for i in range(0, len(with_key), 40)] + [[b] for b in without_key]
        for batch in batches:
            if batch[0]["ol_key"]:
                params = {"q": "key:(" + " OR ".join(b["ol_key"] for b in batch) + ")", "limit": 50}
            else:
                # Sin clave: buscamos "título autor", como harías tú en el buscador.
                params = {"q": f"{batch[0]['title']} {batch[0]['author'] or ''}".strip(), "limit": 1}
            try:
                data = openlibrary.fetch_now("/search.json", {**params, "fields": FEATURE_FIELDS})
            except openlibrary.OpenLibraryError:
                failures += 1
                if failures >= 2:
                    break
                continue
            docs = data.get("docs") or []
            by_key = {d.get("key"): d for d in docs}
            for book in batch:
                _store_doc(conn, book["id"], by_key.get(book["ol_key"]) if book["ol_key"] else (docs[0] if docs else None))
                done += 1
            conn.commit()
            time.sleep(1)                  # sin prisa: no queremos cargar a Open Library
    return done


def _store_doc(conn: Connection, book_id: int, doc: dict | None) -> None:
    """Guarda lo que Open Library dice de un libro (o que no lo encontró)."""
    if doc is None:
        # Si ya sabíamos sus temas (de una lista de Inicio), no los borramos:
        # solo apuntamos que no hay claves de autor que buscar.
        updated = conn.execute("UPDATE book_features SET ol_authors = '[]' WHERE book_id = %s AND found",
                               [book_id]).rowcount
        if not updated:
            _store_one(conn, book_id, None, [], None, 0, 0, found=False)
        return
    key = doc.get("key") if openlibrary.WORK_KEY.match(doc.get("key") or "") else None
    authors = [[k, n] for k, n in zip(doc.get("author_key") or [], doc.get("author_name") or [])][:3]
    _store_one(conn, book_id, key, openlibrary.clean_subjects(doc.get("subject") or []),
               doc.get("ratings_average"), doc.get("ratings_count") or 0, doc.get("already_read_count") or 0,
               authors=authors)


def prepare_libraries(limit: int = 120) -> int:
    """
    Para el preparador de openlibrary.py: busca los temas de los libros
    de vuestras bibliotecas que aún no conocemos (por ejemplo, los que
    acaban de llegar de Goodreads). Así, cuando abras Para ti, ya están.
    """
    try:
        with psycopg.connect(DATABASE_URL) as conn:
            ids = [r[0] for r in conn.execute(
                f"""SELECT DISTINCT ub.book_id FROM user_books ub
                    WHERE {MISSING.format(book="ub.book_id")} LIMIT %s""",
                [limit],
            ).fetchall()]
        return fill_features(ids)
    except (psycopg.Error, openlibrary.OpenLibraryError):
        log.warning("No se pudieron buscar los temas de los libros de las bibliotecas")
        return 0


# ---------------------------------------------------------------------------
# El trabajo en segundo plano
# ---------------------------------------------------------------------------
# Las búsquedas a tu medida y los temas que faltan se piden en UN solo
# hilo, de una en una y con calma: si diez personas abren Para ti a la
# vez, Open Library recibe las preguntas en fila, no todas de golpe. Cada
# tarea tiene un nombre; si ya está en la fila, no se repite.
_jobs: "queue.Queue[tuple[str, callable]]" = queue.Queue()
_queued: set[str] = set()
_queued_lock = threading.Lock()
_worker: threading.Thread | None = None


def _enqueue(name: str, job) -> None:
    global _worker
    with _queued_lock:
        if name in _queued:
            return
        _queued.add(name)
        if _worker is None:
            _worker = threading.Thread(target=_work, name="motor-de-recomendaciones", daemon=True)
            _worker.start()
    _jobs.put((name, job))


def _work() -> None:
    while True:
        name, job = _jobs.get()
        try:
            job()
        except openlibrary.OpenLibraryError:
            log.warning("Open Library no responde (%s); lo intentaremos en la próxima visita", name)
        except Exception:                       # pase lo que pase, el hilo sigue
            log.exception("Falló una tarea del motor de recomendaciones (%s)", name)
        finally:
            with _queued_lock:
                _queued.discard(name)
        time.sleep(0.5)


# ---------------------------------------------------------------------------
# Paso 1: los rasgos de cada libro y tu perfil
# ---------------------------------------------------------------------------
def _kind(feature: str) -> str:
    if feature.startswith("autor:"):
        return "autor"
    if feature.startswith("genero:"):
        return "genero"
    if feature.startswith("series:"):
        return "serie"
    return "tema"


_sizes: tuple[float, int, int] = (0.0, 0, 0)   # (cuándo, libros con temas, libros en total)


def _catalog_sizes(conn: Connection) -> tuple[int, int]:
    """Cuántos libros tienen temas y cuántos hay en total (se recuerda 10 minutos)."""
    global _sizes
    if time.time() - _sizes[0] > 600:
        row = conn.execute(
            """SELECT (SELECT count(*) FROM book_features WHERE found) AS featured,
                      (SELECT count(*) FROM books) AS total"""
        ).fetchone()
        _sizes = (time.time(), row["featured"], row["total"])
    return _sizes[1], _sizes[2]


def _idf(conn: Connection, features: set[str]) -> dict[str, float]:
    """
    IDF ("inverse document frequency"): cuánto vale un rasgo según lo raro
    que es. Si lo tienen casi todos los libros vale ~1; si lo tienen muy
    pocos, bastante más. La fórmula es log((N + 1) / (n + 1)) + 1, donde N
    es el número de libros y n cuántos tienen ese rasgo.
    """
    featured, total = _catalog_sizes(conn)
    subjects = [f for f in features if _kind(f) in ("tema", "serie")]
    authors = [int(f[6:]) for f in features if _kind(f) == "autor"]
    genres = [f[7:] for f in features if _kind(f) == "genero"]
    counts: dict[str, int] = {}
    if subjects:
        for r in conn.execute("SELECT subject, count(*) AS n FROM book_subjects WHERE subject = ANY(%s) GROUP BY subject",
                              [subjects]).fetchall():
            counts[r["subject"]] = r["n"]
    if authors:
        for r in conn.execute("SELECT author_id, count(*) AS n FROM book_authors WHERE author_id = ANY(%s) GROUP BY author_id",
                              [authors]).fetchall():
            counts[f"autor:{r['author_id']}"] = r["n"]
    if genres:
        for r in conn.execute("SELECT genre, count(*) AS n FROM books WHERE genre = ANY(%s) GROUP BY genre",
                              [genres]).fetchall():
            counts[f"genero:{r['genre']}"] = r["n"]
    result = {}
    for f in features:
        n_books = featured if _kind(f) in ("tema", "serie") else total
        result[f] = math.log((n_books + 1) / (counts.get(f, 0) + 1)) + 1
    return result


def _vectors(conn: Connection, book_ids: list[int]) -> dict[int, dict[str, float]]:
    """
    Los rasgos de cada libro como un "vector": {rasgo: peso}. El peso es
    el del tipo de rasgo por su IDF, y al final se divide todo para que el
    vector mida 1 ("normalizar"): así un libro con 40 temas no gana a uno
    con 10 solo por tener más.
    """
    if not book_ids:
        return {}
    raw: dict[int, set[str]] = {b: set() for b in book_ids}
    for r in conn.execute("SELECT book_id, subject FROM book_subjects WHERE book_id = ANY(%s)", [book_ids]).fetchall():
        raw[r["book_id"]].add(r["subject"])
    for r in conn.execute("SELECT book_id, author_id FROM book_authors WHERE book_id = ANY(%s)", [book_ids]).fetchall():
        raw[r["book_id"]].add(f"autor:{r['author_id']}")
    for r in conn.execute("SELECT id, genre FROM books WHERE id = ANY(%s) AND genre IS NOT NULL", [book_ids]).fetchall():
        raw[r["id"]].add(f"genero:{r['genre']}")

    idf = _idf(conn, set().union(*raw.values()))
    vectors = {}
    for book_id, features in raw.items():
        vector = {f: KIND_WEIGHT[_kind(f)] * idf[f] for f in features}
        length = math.sqrt(sum(x * x for x in vector.values()))
        vectors[book_id] = {f: x / length for f, x in vector.items()} if length else {}
    return vectors


def _dot(a: dict[str, float], b: dict[str, float]) -> float:
    """Producto escalar: suma de los pesos de los rasgos que tienen los dos, multiplicados."""
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b[f] for f, x in a.items() if f in b)


# El título "en bruto" ("Kafka en la orilla: Novela" → "kafka en la orilla"),
# para saber si dos libros son el mismo. Vive en openlibrary.py porque
# también lo usan las listas de Inicio.
title_key = openlibrary.title_key


def build_profile(conn: Connection, user_id: int) -> dict:
    """
    Tu perfil (el paso 1 de arriba). Devuelve un diccionario con:
      weights   {libro: peso} de tus libros
      mine      {libro: datos} (título, estado, nota) para escribir los motivos
      vectors   los rasgos de tus libros
      vector    tu perfil: {rasgo: peso}, y norm, cuánto mide
      reference la similitud típica de tus favoritos (para el %)
      authors   tus autores favoritos [(id, nombre)]
      owned     libros que no hay que recomendarte (los tuyos y los descartados)
      owned_keys, owned_titles  lo mismo, por clave de Open Library y por título
    """
    today = date.today()
    rows = conn.execute(
        """SELECT ub.book_id, ub.status::text AS status, ub.rating::float AS rating,
                  coalesce(ub.finished_at, ub.rated_at::date, ub.updated_at::date) AS since,
                  b.title, b.title_en, b.ol_key, f.ol_work
           FROM user_books ub JOIN books b ON b.id = ub.book_id
           LEFT JOIN book_features f ON f.book_id = ub.book_id
           WHERE ub.user_id = %s""",
        [user_id],
    ).fetchall()
    dismissed = conn.execute(
        """SELECT d.book_id, b.title, b.title_en, b.ol_key, f.ol_work
           FROM dismissed_books d JOIN books b ON b.id = d.book_id
           LEFT JOIN book_features f ON f.book_id = d.book_id
           WHERE d.user_id = %s""",
        [user_id],
    ).fetchall()

    weights: dict[int, float] = {}
    mine: dict[int, dict] = {}
    for r in rows:
        weight = rating_weight(r["rating"]) if r["rating"] is not None else STATUS_WEIGHT.get(r["status"], 0.3)
        # Lo de hace años pesa menos: a los 365 días, el 80 %; muy antiguo, el 60 %.
        age = (today - r["since"]).days if isinstance(r["since"], date) else 0
        weights[r["book_id"]] = weight * (0.6 + 0.4 * 0.5 ** (max(0, age) / 365))
        mine[r["book_id"]] = {"title": r["title"], "title_en": r["title_en"], "status": r["status"], "rating": r["rating"]}
    for r in dismissed:
        weights.setdefault(r["book_id"], DISMISSED_WEIGHT)

    owned = {r["book_id"] for r in [*rows, *dismissed]}
    owned_keys = {k for r in [*rows, *dismissed] for k in (r["ol_key"], r["ol_work"]) if k}
    owned_titles = {title_key(x) for r in [*rows, *dismissed] for x in (r["title"], r["title_en"]) if x} - {""}

    # Los libros que más dicen de ti: los de más peso (en positivo o negativo).
    chosen = sorted(weights, key=lambda b: -abs(weights[b]))[:PROFILE_BOOKS]
    vectors = _vectors(conn, chosen)
    vector: dict[str, float] = {}
    for book_id in chosen:
        for f, x in vectors[book_id].items():
            vector[f] = vector.get(f, 0.0) + weights[book_id] * x
    norm = math.sqrt(sum(x * x for x in vector.values()))

    # La "similitud típica" de tus favoritos: cuánto se parece cada uno a
    # tu perfil hecho SIN él (si no, se parecería a sí mismo). Con eso
    # sabemos qué similitud es "alta" para ti.
    favourites = sorted((b for b in chosen if weights[b] > 0.25 and vectors[b]), key=lambda b: -weights[b])[:30]
    similarities = []
    for book_id in favourites:
        w = weights[book_id]
        dot = _dot(vector, vectors[book_id])
        rest = math.sqrt(max(1e-9, norm * norm - 2 * w * dot + w * w))
        similarities.append((dot - w) / rest)
    reference = sum(similarities) / len(similarities) if len(similarities) >= 2 else 0.3
    reference = min(0.6, max(0.12, reference))

    # Autores favoritos: suma de los pesos positivos de sus libros. Hace
    # falta haber leído (o estar leyendo) algo suyo, o tener dos o más.
    authors_score: dict[int, float] = {}
    author_names: dict[int, str] = {}
    read_authors: set[int] = set()
    for r in conn.execute(
        """SELECT ba.book_id, a.id, a.name FROM book_authors ba JOIN authors a ON a.id = ba.author_id
           WHERE ba.book_id = ANY(%s)""",
        [list(mine)],
    ).fetchall():
        w = weights.get(r["book_id"], 0)
        if w > 0:
            authors_score[r["id"]] = authors_score.get(r["id"], 0) + w
            author_names[r["id"]] = r["name"]
            book = mine[r["book_id"]]
            if book["status"] in ("leido", "leyendo") or (book["rating"] or 0) >= 3.5:
                read_authors.add(r["id"])
    favourite_authors = [
        (a, author_names[a]) for a in sorted(authors_score, key=lambda a: -authors_score[a])
        if a in read_authors or authors_score[a] >= 0.6
    ][:4]

    return {
        "weights": weights, "mine": mine, "vectors": vectors, "vector": vector, "norm": norm,
        "reference": reference, "authors": favourite_authors,
        "owned": owned, "owned_keys": owned_keys, "owned_titles": owned_titles,
    }


# ---------------------------------------------------------------------------
# Paso 2: los candidatos
# ---------------------------------------------------------------------------
def _personal_queries(profile: dict, lang: str) -> list[tuple[str, dict]]:
    """
    Las búsquedas en Open Library hechas a tu medida: lo mejor valorado de
    tus 3 temas favoritos y de tus 2 primeros juntos. (Las de tus autores
    favoritos las hace from_authors.)
    """
    favourite_books = {b for b, w in profile["weights"].items() if w > 0}
    # Cuántos de tus libros tienen cada tema: preferimos los que se repiten.
    repeated: dict[str, int] = {}
    for book_id in favourite_books:
        for f in profile["vectors"].get(book_id, {}):
            repeated[f] = repeated.get(f, 0) + 1
    needed = 2 if len(favourite_books) >= 3 else 1
    subjects = [
        f for f, x in sorted(profile["vector"].items(), key=lambda kv: -kv[1])
        if x > 0 and _kind(f) == "tema" and "," not in f and len(f) <= 30 and repeated.get(f, 0) >= needed
        and f not in TOO_GENERAL
    ][:3]
    # ratings_count:[10 TO *]: solo libros con al menos 10 notas, para que
    # "lo mejor valorado" no sea un libro con un único 5.
    queries = [f'subject:"{s}" AND ratings_count:[10 TO *]' for s in subjects]
    if len(subjects) >= 2:
        queries.append(f'subject:"{subjects[0]}" AND subject:"{subjects[1]}" AND ratings_count:[10 TO *]')
    return [("/search.json", _search_params(q, "rating", lang)) for q in queries]


def _search_params(query: str, sort: str, lang: str) -> dict:
    # Los mismos campos que las listas de Inicio y, además, las claves de los autores.
    return {"q": query, "sort": sort, "limit": openlibrary.LIST_SIZE + openlibrary.SPARE,
            "lang": lang, "fields": openlibrary.FIELDS + ",author_key,language"}


def _use_search(conn: Connection, path: str, params: dict, lang: str) -> tuple[list[int], bool]:
    """
    Usa la copia de una búsqueda a tu medida, si la hay: mete sus libros en
    el catálogo (save_works) y devuelve sus ids. Si no hay copia, o es de
    hace más de 3 días, la pide en segundo plano. El segundo valor dice si
    faltaba (para avisar a la página de que vuelva a preguntar en un rato).
    """
    # Se importa aquí dentro porque routes/trending.py importa este archivo.
    from .routes.trending import save_works

    # La misma búsqueda en el otro idioma de la app: con las dos sabemos
    # el título de cada libro en español y en inglés (ver openlibrary._get_pair).
    other_params = {**params, "lang": openlibrary.other_language(lang)}
    saved = other = None
    for p in (params, other_params):
        copy = openlibrary.saved_json(path, p)
        if copy is None or time.time() - copy[0] > PERSONAL_MAX_AGE:
            _enqueue(f"busqueda {p['q']} {p['lang']}", lambda p=p: openlibrary.refresh(path, p))
        if p is params:
            saved = copy
        else:
            other = copy
    if saved is None:
        return [], True
    # Fuera las obras que casi nadie ha leído: suelen ser ediciones
    # repetidas, en otro idioma, o revistas donde sale el autor.
    # Y las que no tienen ninguna edición en español ni en inglés (no las
    # podrías leer, y su título saldría en otro idioma): eso ya lo hace
    # clean_works, que también quita los estuches y los repetidos.
    works = [w for w in openlibrary.clean_works(saved[1].get("docs") or [], lang,
                                                other[1].get("docs") or [] if other else None)
             if w["read"] + w["want"] + w["reading_now"] >= MIN_READERS
             and (not w["languages"] or {"spa", "eng"} & set(w["languages"]))]
    ids = save_works(conn, works)
    return [ids[w["ol_key"]] for w in works if w["ol_key"] in ids], other is None


def _warm_up(conn: Connection, user_id: int, profile: dict, lang: str) -> bool:
    """
    Pone en marcha lo que falte para afinar tus recomendaciones y dice si
    falta algo (True) o ya está todo (False):
      · los temas de tus libros que aún no conocemos;
      · las búsquedas a tu medida.
    """
    preparing = False
    missing = [r["book_id"] for r in conn.execute(
        f"""SELECT ub.book_id FROM user_books ub
            WHERE ub.user_id = %s AND {MISSING.format(book="ub.book_id")}""",
        [user_id],
    ).fetchall()]
    if missing:
        preparing = True
        _enqueue(f"temas de {user_id}", lambda: fill_features(missing))
    for path, params in _personal_queries(profile, lang):
        _, was_missing = _use_search(conn, path, params, lang)
        preparing = preparing or was_missing
    return preparing


def _candidate_ids(conn: Connection, user_id: int, profile: dict, mood: str | None, short: bool) -> list[int]:
    """
    Los libros que vale la pena puntuar (como mucho 400): los que comparten
    más temas con tu perfil, los de tus autores favoritos, los que han
    puntuado bien otras personas de Readcrumbs y los que te recomiendan.
    Con `mood`, solo los de ese ánimo; con `short`, solo los cortos.
    """
    owned = list(profile["owned"])
    top = [(f, x) for f, x in sorted(profile["vector"].items(), key=lambda kv: -kv[1]) if x > 0 and _kind(f) in ("tema", "serie")][:80]
    extra, params = "", {"owned": owned, "me": user_id}
    if short:
        extra += " AND b.pages <= %(short)s"
        params["short"] = SHORT_BOOK_PAGES
    if mood:
        extra += """ AND (EXISTS (SELECT 1 FROM book_subjects m WHERE m.book_id = b.id AND m.subject = ANY(%(mood_subjects)s))
                     OR EXISTS (SELECT 1 FROM user_book_moods x WHERE x.book_id = b.id AND x.mood = %(mood)s))"""
        params["mood_subjects"] = MOOD_SUBJECTS.get(mood, [])
        params["mood"] = mood

    ids: list[int] = []
    if top:
        params["subjects"] = [f for f, _ in top]
        params["weights"] = [x for _, x in top]
        # unnest() convierte dos listas en una tabla de dos columnas (tema, peso).
        ids += [r["book_id"] for r in conn.execute(
            f"""SELECT bs.book_id, sum(p.weight) AS score
                FROM book_subjects bs
                JOIN unnest(%(subjects)s::text[], %(weights)s::float8[]) AS p(subject, weight) ON p.subject = bs.subject
                JOIN books b ON b.id = bs.book_id
                WHERE NOT (bs.book_id = ANY(%(owned)s)) {extra}
                GROUP BY bs.book_id ORDER BY score DESC LIMIT {CANDIDATES}""",
            params,
        ).fetchall()]
    params["authors"] = [a for a, _ in profile["authors"]]
    ids += [r["id"] for r in conn.execute(
        f"""SELECT DISTINCT b.id FROM books b JOIN book_authors ba ON ba.book_id = b.id
            WHERE ba.author_id = ANY(%(authors)s) AND NOT (b.id = ANY(%(owned)s)) {extra} LIMIT 60""",
        params,
    ).fetchall()]
    ids += [r["id"] for r in conn.execute(
        f"""SELECT DISTINCT b.id FROM books b JOIN user_books ub ON ub.book_id = b.id
            WHERE ub.user_id <> %(me)s AND ub.rating >= 3.5 AND NOT (b.id = ANY(%(owned)s)) {extra} LIMIT 150""",
        params,
    ).fetchall()]
    ids += [r["id"] for r in conn.execute(
        f"""SELECT b.id FROM recommendations r JOIN books b ON b.id = r.book_id
            WHERE r.to_user = %(me)s AND NOT r.dismissed AND NOT (b.id = ANY(%(owned)s)) {extra}""",
        params,
    ).fetchall()]
    if mood and not top:
        # Aún no sabemos tus gustos: los de ese ánimo mejor valorados en Open Library.
        ids += [r["id"] for r in conn.execute(
            f"""SELECT b.id FROM books b JOIN book_features f ON f.book_id = b.id
                WHERE NOT (b.id = ANY(%(owned)s)) {extra} ORDER BY f.ol_readers DESC LIMIT 60""",
            params,
        ).fetchall()]
    return list(dict.fromkeys(ids))     # sin repetir, en el mismo orden


# ---------------------------------------------------------------------------
# Paso 3: la puntuación
# ---------------------------------------------------------------------------
def _readers(conn: Connection, user_id: int, book_ids: list[int]) -> dict[int, dict]:
    """
    Lo que opinan de cada libro las personas de Readcrumbs, dando más peso
    a quien tiene gustos parecidos a los tuyos (ver common.affinities) y a
    tus amigos. Es el "filtrado colaborativo": "a quien se parece a ti le
    gustó esto". Devuelve {libro: {predicted, votes, friend}}.
    """
    if not book_ids:
        return {}
    aff = affinities(conn, user_id)
    friends = set(sharing_friend_ids(conn, user_id))
    result: dict[int, dict] = {}
    for v in conn.execute(
        """SELECT book_id, user_id, rating::float AS rating FROM user_books
           WHERE rating IS NOT NULL AND user_id <> %s AND book_id = ANY(%s)""",
        [user_id, book_ids],
    ).fetchall():
        a = aff.get(v["user_id"], {}).get("affinity", 50)
        w = (a / 100) ** 2 + 0.05
        item = result.setdefault(v["book_id"], {"total": 0.0, "weighted": 0.0, "votes": 0, "friend": None})
        if v["user_id"] in friends:
            w *= 1.5
            if v["rating"] >= 4 and (item["friend"] is None or a > item["friend"][1]):
                item["friend"] = (v["user_id"], a, v["rating"])
        item["total"] += w
        item["weighted"] += w * v["rating"]
        item["votes"] += 1
    for item in result.values():
        item["predicted"] = item["weighted"] / item["total"]
        # Cuánto nos fiamos: poco si votan pocas personas o personas con
        # las que no sabemos si coincides (afinidad desconocida = 50 %,
        # peso 0,3). Tres personas desconocidas → 0,3; dos amigas con las
        # que coincides en un 90 % → 0,86.
        item["confidence"] = min(1.0, item["total"] / 3)
    return result


def showable(conn: Connection, book_ids: list[int]) -> set[int]:
    """
    De estos libros, los que se pueden recomendar sin miedo a que salgan
    con el título en otro idioma: los que ya tienen sus títulos en español
    e inglés elegidos (titles_checked, ver la migración 007), los que no
    vienen de Open Library, los que están en la biblioteca de alguien y
    los que te ha recomendado un amigo. Los demás entraron antes de que
    eligiéramos los títulos así; se arreglan solos en cuanto vuelven a
    salir en una lista de Open Library.
    """
    if not book_ids:
        return set()
    return {r["id"] for r in conn.execute(
        """SELECT b.id FROM books b
           WHERE b.id = ANY(%s)
             AND (b.ol_key IS NULL OR b.titles_checked
                  OR EXISTS (SELECT 1 FROM user_books ub WHERE ub.book_id = b.id)
                  OR EXISTS (SELECT 1 FROM recommendations r WHERE r.book_id = b.id))""",
        [list(book_ids)],
    ).fetchall()}


def _same_book_keys(card: dict) -> set[tuple[str, str]]:
    """
    Para no recomendar dos veces el mismo libro con títulos distintos (por
    ejemplo, dos fichas de Open Library para la misma obra): sus títulos
    en los dos idiomas, cada uno con su autor.
    """
    author = title_key((card.get("authors") or "").split(",")[0])
    return {(title_key(x), author) for x in (card["title"], card.get("title_en")) if x and title_key(x)}


def recommend(conn: Connection, user_id: int, profile: dict, *, mood: str | None = None,
              short: bool = False, limit: int = 40, min_similarity: float | None = None) -> list[dict]:
    """
    Los mejores libros para ti, de más a menos afinidad. Cada uno lleva
    book (su tarjeta), affinity (el %) y, por dentro (_why), lo necesario
    para escribir los motivos.
    """
    ids = _candidate_ids(conn, user_id, profile, mood, short)
    if not ids:
        return []
    vectors = _vectors(conn, ids)
    readers = _readers(conn, user_id, ids)
    stats = {r["book_id"]: r for r in conn.execute(
        "SELECT book_id, ol_rating::float AS rating, ol_ratings, ol_readers FROM book_features WHERE book_id = ANY(%s)", [ids]
    ).fetchall()}
    recommended = {r["book_id"]: r["display_name"] for r in conn.execute(
        """SELECT r.book_id, u.display_name FROM recommendations r JOIN users u ON u.id = r.from_user
           WHERE r.to_user = %s AND NOT r.dismissed""",
        [user_id],
    ).fetchall()}
    ol_keys = {r["id"]: (r["ol_key"], r["ol_work"]) for r in conn.execute(
        "SELECT b.id, b.ol_key, f.ol_work FROM books b LEFT JOIN book_features f ON f.book_id = b.id WHERE b.id = ANY(%s)", [ids]
    ).fetchall()}
    cards = book_cards(conn, ids)
    allowed = showable(conn, ids)
    norm = profile["norm"] or 1.0

    scored = []
    for book_id in ids:
        card = cards.get(book_id)
        if card is None or book_id not in allowed:
            continue
        # ¿Es otra edición de un libro que ya tienes? (mismo libro en Open Library o mismo título)
        if any(k in profile["owned_keys"] for k in ol_keys.get(book_id, ()) if k):
            continue
        if {title_key(card["title"]), title_key(card.get("title_en"))} & profile["owned_titles"]:
            continue
        if is_bundle(card["title"]) or is_bundle(card.get("title_en")):
            continue                      # un estuche o una trilogía entera, no un libro

        vector = vectors.get(book_id, {})
        similarity = _dot(profile["vector"], vector) / norm      # entre −1 y 1
        if min_similarity is not None and similarity < min_similarity:
            continue

        stat = stats.get(book_id)
        quality = popularity = 0.0
        if stat and stat["rating"]:
            # Media "bayesiana": con pocas notas, se acerca a 3,8 (lo normal).
            bayes = (stat["ol_ratings"] * stat["rating"] + 20 * 3.8) / (stat["ol_ratings"] + 20)
            quality = max(-1.0, min(1.0, (bayes - 3.8) / 0.6))
        if stat and stat["ol_readers"]:
            popularity = min(1.0, math.log10(stat["ol_readers"] + 1) / 3)

        crowd = readers.get(book_id)
        crowd_term = 0.0
        if crowd:
            crowd_term = (crowd["predicted"] - 3) / 2 * crowd["confidence"]    # entre −1 y 1

        if stat and stat["ol_readers"] < MIN_READERS and stat["ol_ratings"] < 3 and not crowd \
                and book_id not in recommended:
            continue                      # casi nadie lo ha leído en Open Library

        score = (similarity + QUALITY_BONUS * quality + POPULARITY_BONUS * popularity
                 + READERS_BONUS * crowd_term + (RECOMMENDED_BONUS if book_id in recommended else 0))
        if score <= 0 and not crowd:
            continue

        # El %: compara la similitud con la de tus favoritos (ratio = 1: "se
        # parece a tu perfil tanto como tus favoritos"). La curva
        # ratio / (ratio + 0,4) sube rápido al principio y luego se frena,
        # para que no salga todo al 98 %: ratio 0,25 → 62 %, 1 → 81 %,
        # 2,5 → 90 %. Y un poco más (o menos) por su nota en Open Library y
        # por lo que opinan aquí.
        ratio = max(0.0, similarity) / profile["reference"]
        percent = 40 + 58 * ratio / (ratio + 0.4) + 3 * quality + 6 * crowd_term
        scored.append({
            "book": card,
            "affinity": round(max(35, min(98, percent))),
            "score": score,
            "_vector": vector,
            "_stat": stat,
            "_crowd": crowd,
            "_recommended_by": recommended.get(book_id),
        })
    scored.sort(key=lambda s: (-s["score"], s["book"]["title"]))
    # El mismo libro dos veces (dos fichas de la misma obra): nos quedamos
    # con el que tiene más puntos, que va primero.
    unique, seen = [], set()
    for item in scored:
        keys = _same_book_keys(item["book"])
        if keys & seen:
            continue
        seen |= keys
        unique.append(item)
    return unique[:limit]


# Los estuches y packs ("Libro 1 / Libro 2", "Box Set"...): ver openlibrary.py.
is_bundle = openlibrary.is_bundle


def diversify(items: list[dict], per_author: int = 1) -> list[dict]:
    """
    Reordena para que no salgan seguidos cinco libros del mismo autor o de
    la misma serie: los que repiten pasan al final de la lista.
    """
    first, later = [], []
    seen: dict[str, int] = {}
    for item in items:
        keys = [f for f in item["_vector"] if _kind(f) in ("autor", "serie")]
        if any(seen.get(k, 0) >= per_author for k in keys):
            later.append(item)
            continue
        for k in keys:
            seen[k] = seen.get(k, 0) + 1
        first.append(item)
    return first + later


# ---------------------------------------------------------------------------
# Los motivos
# ---------------------------------------------------------------------------
def _subject_name(subject: str) -> str | None:
    names = SUBJECT_NAMES.get(subject)
    if not names:
        return None
    return names[1] if current_language() == "en" else names[0]


def _title_of(book: dict) -> str:
    return book["title_en"] if current_language() == "en" and book.get("title_en") else book["title"]


def _number(value: float, decimals: int = 1) -> str:
    """1234 → "1.234" en español y "1,234" en inglés; 4.25 → "4,3" / "4.3"."""
    text = f"{value:,.{decimals}f}" if decimals else f"{round(value):,}"
    if current_language() == "es":
        text = text.replace(",", "_").replace(".", ",").replace("_", ".")
    return text


def reasons(conn: Connection, item: dict, profile: dict) -> list[str]:
    """
    Hasta tres frases que explican por qué te sugerimos este libro. Lo que
    va entre ** se pinta en negrita en el navegador (el frontend parte el
    texto por los ** y usa textContent, así que no se puede colar HTML).
    """
    out: list[str] = []
    vector = item["_vector"]
    mine = profile["mine"]
    weights = profile["weights"]
    positives = [b for b in mine if weights.get(b, 0) > 0 and profile["vectors"].get(b)]

    # 1. Un autor que ya conoces.
    shared_authors = [f for f in vector if _kind(f) == "autor"]
    author_book = None
    for f in shared_authors:
        books = [b for b in positives if f in profile["vectors"][b]]
        if books:
            author_book = max(books, key=lambda b: weights[b])
            name = conn.execute("SELECT name FROM authors WHERE id = %s", [int(f[6:])]).fetchone()["name"]
            book = mine[author_book]
            if (book["rating"] or 0) >= 4:
                out.append(t("Es de **{autor}**, y te gustó lo que leíste suyo", autor=name))
            elif book["status"] == "leyendo":
                out.append(t("Es de **{autor}**, a quien estás leyendo ahora", autor=name))
            elif book["status"] == "leido":
                out.append(t("Es de **{autor}**, a quien ya has leído", autor=name))
            else:
                out.append(t("Es de **{autor}**, que tienes en «Quiero leer»", autor=name))
            break

    # 2. Tu libro que más se le parece (sin contar el autor) y los temas que comparten.
    def without_author(v: dict) -> dict:
        # Solo temas y series: el autor ya tiene su frase y el género dice poco.
        return {f: x for f, x in v.items() if _kind(f) in ("tema", "serie")}

    candidate_topics = without_author(vector)
    best, best_score = None, 0.0
    for b in positives:
        if b == author_book:
            continue
        s = weights[b] * _dot(candidate_topics, without_author(profile["vectors"][b]))
        if s > best_score:
            best, best_score = b, s
    if best is not None and best_score > 0.02:
        book = mine[best]
        title = _title_of(book)
        shared = [f for f in profile["vectors"][best] if f in vector]
        series = [f for f in shared if _kind(f) == "serie"]
        names = []
        for f in sorted(shared, key=lambda f: -(vector[f] * profile["vectors"][best][f])):
            name = _subject_name(f)
            # Sin repetir ni decir lo mismo dos veces ("mitología" y "mitología griega").
            if name and not any(name.lower() in n.lower() or n.lower() in name.lower() for n in names):
                names.append(name)
        topics_in_common = [f for f in shared if _kind(f) == "tema"]
        if series:
            out.append(t("Es de la misma serie que **{titulo}**", titulo=title))
        elif not names and len(topics_in_common) < 2:
            pass                          # se parecen poco: mejor no decir nada
        else:
            # Las frases están enteras en i18n (EN, arriba) para poder traducirlas.
            if (book["rating"] or 0) >= 4:
                kind = "te gustó"
            elif book["status"] == "leido":
                kind = "ya leíste"
            elif book["status"] == "leyendo":
                kind = "estás leyendo"
            else:
                kind = "quieres leer"
            if names:
                topics = t(" y ").join(names[:2])
                topics = topics[0].upper() + topics[1:]
                out.append(t("{temas}, como en **{titulo}**, que " + kind, temas=topics, titulo=title))
            else:
                out.append(t("Se parece a **{titulo}**, que " + kind, titulo=title))

    # 3. Lo que dicen tus amigos y otras personas de Readcrumbs.
    crowd = item["_crowd"]
    if crowd and crowd["friend"]:
        friend_id, affinity, rating = crowd["friend"]
        name = conn.execute("SELECT display_name FROM users WHERE id = %s", [friend_id]).fetchone()["display_name"]
        migas = _number(rating, 1).replace(",0", "").replace(".0", "")
        out.append(t("**{amigo}** le dio {migas} migas y coincidís en un {afinidad} %",
                     amigo=name, migas=migas, afinidad=affinity))
    elif item["_recommended_by"]:
        out.append(t("**{amigo}** te lo ha recomendado", amigo=item["_recommended_by"]))

    # 4. Si aún queda sitio: lo que opinan en Open Library (o aquí).
    stat = item["_stat"]
    if len(out) < 3 and stat and stat["rating"] and stat["ol_ratings"] >= 20 and stat["rating"] >= 3.8:
        out.append(t("En Open Library lo han leído {n} personas y le dan un {media} de media",
                     n=_number(stat["ol_readers"], 0), media=_number(stat["rating"], 1)))
    elif not out and crowd:
        out.append(t("Lo valoran con un {media} de media quienes lo han leído", media=_number(crowd["predicted"], 1)))
    if not out and item["book"]["genre"]:
        row = conn.execute("SELECT name FROM genres WHERE slug = %s", [item["book"]["genre"]]).fetchone()
        if row:
            out.append(genre_name(item["book"]["genre"], row["name"]))
    return out[:3]


def public(item: dict) -> dict:
    """Lo que se manda al navegador (sin lo de por dentro, que empieza por _)."""
    return {"book": item["book"], "affinity": item["affinity"]}


# ---------------------------------------------------------------------------
# Lo que usan las rutas (routes/foryou.py)
# ---------------------------------------------------------------------------
def for_you(conn: Connection, user_id: int) -> dict:
    """
    "Tu próxima lectura" y "Más de autores que te gustan" de una vez.
    Devuelve {profile, picks, by_author, favourite_authors, preparing}.
    """
    lang = current_language()
    profile = build_profile(conn, user_id)
    preparing = _warm_up(conn, user_id, profile, lang) if profile["weights"] else False
    by_author, authors_preparing = from_authors(conn, profile, lang)
    picks = diversify(recommend(conn, user_id, profile, limit=60)) if profile["weights"] else []
    if by_author:
        # Los libros de tus autores favoritos ya tienen su fila ("Más de
        # autores que te gustan"): aquí, mejor descubrir otros.
        favourites = {f"autor:{a}" for a, _ in profile["authors"]}
        others = [p for p in picks if not favourites & set(p["_vector"])]
        if len(others) >= 4:
            picks = others
    if preparing and not profile["norm"]:
        # Aún no sabemos de qué van tus libros: mejor decirlo que enseñarte
        # algo al azar. La página vuelve a preguntar en unos segundos.
        picks = []
    return {
        "profile": profile,
        "picks": picks,
        "by_author": by_author,
        "favourite_authors": [name for _, name in profile["authors"]],
        "preparing": preparing or authors_preparing,
    }


def for_mood(conn: Connection, user_id: int, mood: str | None, short: bool, limit: int = 6) -> list[dict]:
    """"¿Qué te apetece hoy?": los libros de ese ánimo (o cortos) que mejor encajan contigo."""
    lang = current_language()
    profile = build_profile(conn, user_id)
    if mood in MOOD_SUBJECTS:
        # Para tener donde elegir: lo mejor valorado de ese ánimo en Open Library.
        query = f'subject:"{MOOD_SUBJECTS[mood][0]}" AND ratings_count:[10 TO *]'
        _use_search(conn, "/search.json", _search_params(query, "rating", lang), lang)
    items = diversify(recommend(conn, user_id, profile, mood=mood, short=short, limit=30))
    if profile["norm"]:
        # Si ya sabemos qué te gusta, solo los que de verdad encajan contigo.
        items = [i for i in items if i["affinity"] >= 55]
    return [public(item) for item in items[:limit]]


def from_authors(conn: Connection, profile: dict, lang: str) -> tuple[list[dict], bool]:
    """
    "Más de autores que te gustan": lo más leído en Open Library de tus 4
    autores favoritos que aún no tienes. Se van alternando los autores
    (uno de cada) para que no salgan diez del mismo. Devuelve (libros,
    ¿faltaba alguna búsqueda?).

    Buscamos a cada autor por su clave de Open Library (sacada de tus
    libros) y no por su nombre: hay autores, como Murakami, cuyas obras
    principales están a nombre de "村上春樹", y buscando "Haruki Murakami"
    solo salían ediciones sueltas y repetidas.
    """
    preparing = False
    keys = _author_keys(conn, profile)
    per_author: list[tuple[str, list[int]]] = []
    for author_id, name in profile["authors"]:
        if author_id in keys:
            query = f"author_key:{keys[author_id]}"
        else:
            query = 'author:"{}"'.format(name.replace('"', ""))
        ids, was_missing = _use_search(conn, "/search.json", _search_params(query, "already_read", lang), lang)
        preparing = preparing or was_missing
        # Y lo que haya de ese autor en nuestro catálogo (de otras bibliotecas).
        ids += [r["book_id"] for r in conn.execute(
            """SELECT ba.book_id FROM book_authors ba JOIN book_features f ON f.book_id = ba.book_id
               WHERE ba.author_id = %s AND f.ol_readers >= %s ORDER BY f.ol_readers DESC LIMIT 20""",
            [author_id, MIN_READERS],
        ).fetchall()]
        per_author.append((name, list(dict.fromkeys(ids))))

    all_ids = [b for _, ids in per_author for b in ids]
    cards = book_cards(conn, all_ids)
    allowed = showable(conn, all_ids)
    ol_keys = {r["id"]: (r["ol_key"], r["ol_work"]) for r in conn.execute(
        "SELECT b.id, b.ol_key, f.ol_work FROM books b LEFT JOIN book_features f ON f.book_id = b.id WHERE b.id = ANY(%s)",
        [all_ids],
    ).fetchall()}

    def wanted(book_id: int, seen_titles: set[str]) -> bool:
        card = cards.get(book_id)
        if card is None or book_id in profile["owned"] or book_id not in allowed:
            return False
        if is_bundle(card["title"]) or is_bundle(card.get("title_en")):
            return False
        if any(k in profile["owned_keys"] for k in ol_keys.get(book_id, ()) if k):
            return False
        titles = {title_key(card["title"]), title_key(card.get("title_en"))} - {""}
        if titles & (profile["owned_titles"] | seen_titles):
            return False
        seen_titles.update(titles)
        return True

    seen: set[str] = set()
    queues = [[(name, b) for b in ids if wanted(b, seen)] for name, ids in per_author]
    result = []
    while any(queues) and len(result) < 12:
        for q in queues:
            if q and len(result) < 12:
                name, book_id = q.pop(0)
                result.append({"book": cards[book_id], "author": name})
    return result, preparing


def _author_keys(conn: Connection, profile: dict) -> dict[int, str]:
    """
    {autor nuestro: su clave en Open Library}, sacada de los libros de tu
    biblioteca. Si un libro tiene varios autores, elegimos la clave cuyo
    nombre coincide con el nuestro.
    """
    author_ids = [a for a, _ in profile["authors"]]
    if not author_ids:
        return {}
    rows = conn.execute(
        """SELECT ba.author_id, a.name, f.ol_authors FROM book_authors ba
           JOIN authors a ON a.id = ba.author_id
           JOIN book_features f ON f.book_id = ba.book_id
           WHERE ba.author_id = ANY(%s) AND ba.book_id = ANY(%s)
             AND f.ol_authors IS NOT NULL AND jsonb_array_length(f.ol_authors) > 0""",
        [author_ids, list(profile["mine"])],
    ).fetchall()
    votes: dict[int, dict[str, int]] = {}
    for r in rows:
        pairs = r["ol_authors"]
        if len(pairs) == 1:
            key = pairs[0][0]
        else:
            ours = set(title_key(r["name"]).split())
            key = next((k for k, n in pairs if ours & set(title_key(n).split())), None)
        if key:
            votes.setdefault(r["author_id"], {}).setdefault(key, 0)
            votes[r["author_id"]][key] += 1
    return {a: max(v, key=v.get) for a, v in votes.items()}


def similar_to(conn: Connection, user_id: int, seed_id: int, limit: int = 10) -> list[dict]:
    """
    "Porque te gustó X" (Inicio): los libros que más se parecen a X por
    sus temas, autores y serie, entre los que no tienes.
    """
    profile = build_profile(conn, user_id)
    seed = _vectors(conn, [seed_id]).get(seed_id, {})
    if not seed:
        return []
    # Un perfil hecho solo con ese libro: así recommend() busca "parecidos a X".
    single = {**profile, "vector": seed, "norm": 1.0, "reference": 0.35}
    items = diversify(recommend(conn, user_id, single, limit=30, min_similarity=0.08), per_author=2)[:limit]
    return [{**public(item), "_vector": item["_vector"]} for item in items]


def book_vector(conn: Connection, book_id: int) -> dict[str, float]:
    """Los rasgos de un libro (para comparar con otros)."""
    return _vectors(conn, [book_id]).get(book_id, {})


def shared_topic(a: dict[str, float], b: dict[str, float]) -> str | None:
    """El tema con nombre que más comparten dos libros ("Magia"), o None."""
    for f in sorted((f for f in a if f in b), key=lambda f: -(a[f] * b[f])):
        name = _subject_name(f)
        if name:
            return name[0].upper() + name[1:]
    return None
