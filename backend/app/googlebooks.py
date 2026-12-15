"""
Sinopsis en tu idioma, sacadas de Google Books.

Las sinopsis de Open Library casi siempre están escritas en inglés. Google
Books, en cambio, tiene las ediciones en español de muchos libros con el
texto de la contraportada que escribe la editorial. Así que, si la web
está en español, buscamos allí la edición en español y usamos su sinopsis.

    ficha de un libro ──► /api/catalog/123/synopsis ──► ¿la tenemos guardada?
                                                        sí → la devolvemos
                                                        no → Google Books
                                                             y la guardamos

Cada sinopsis se pide UNA vez y se guarda en la tabla book_synopses
(migración 005), también cuando Google no tiene ninguna, para no gastar
consultas: con una clave gratuita, Google deja hacer unas 1.000 al día.

La clave se escribe en la variable de entorno GOOGLE_BOOKS_KEY (en .env y
en Render). Sin clave, esto no pregunta nada a Google y la web sigue
enseñando la sinopsis de Open Library, como antes.
"""

import html
import json
import logging
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from psycopg import Connection

from .config import GOOGLE_BOOKS_KEY, SITE_URL

API = "https://www.googleapis.com/books/v1/volumes"
USER_AGENT = f"Readcrumbs/1.0 ({SITE_URL})"
TIMEOUT_SECONDS = 8
RETRY_DAYS = 30      # si Google no tenía sinopsis, volvemos a mirar al cabo de un mes
MIN_LENGTH = 80      # menos que esto no es una sinopsis ("Novela." no nos sirve)

log = logging.getLogger("readcrumbs.googlebooks")


def synopsis(conn: Connection, book: dict, language: str) -> str | None:
    """
    La sinopsis de `book` en `language` ("es" o "en"), o None si no hay.

    `book` necesita id, title, title_en, authors e isbn (una fila de book_cards).
    """
    saved = conn.execute(
        """SELECT text, checked_at > now() - make_interval(days => %s) AS fresh
             FROM book_synopses WHERE book_id = %s AND language = %s""",
        [RETRY_DAYS, book["id"], language],
    ).fetchone()
    # Si la tenemos, la usamos. Si guardamos que NO había, solo volvemos a
    # preguntar cuando ha pasado un mes (puede que Google la haya añadido).
    if saved and (saved["text"] or saved["fresh"]):
        return saved["text"]
    if not GOOGLE_BOOKS_KEY:
        return None

    try:
        text = _search(book, language)
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as error:
        # Google no responde o ya hemos gastado las consultas de hoy (error
        # 429). No guardamos nada: mañana se volverá a intentar.
        log.warning("Google Books no responde: %s", error)
        return None

    conn.execute(
        """INSERT INTO book_synopses (book_id, language, text) VALUES (%s, %s, %s)
           ON CONFLICT (book_id, language) DO UPDATE SET text = EXCLUDED.text, checked_at = now()""",
        [book["id"], language, text],
    )
    return text


# ---------------------------------------------------------------------------
# Buscar en Google Books
# ---------------------------------------------------------------------------
def _search(book: dict, language: str) -> str | None:
    """
    Dos intentos, del más exacto al más amplio:

    1. Por ISBN: si el libro viene de una edición concreta (por ejemplo,
       importado de Goodreads) y esa edición está en tu idioma.
    2. Por título y autor, solo entre libros en tu idioma (langRestrict).
    """
    title = (book.get("title_en") if language == "en" else None) or book["title"]
    # En la base de datos los autores van juntos: "Ana López, Luis Gil".
    authors = book.get("authors") or ""
    authors = authors.split(", ") if isinstance(authors, str) else authors

    if book.get("isbn"):
        found = _pick(_query(f"isbn:{book['isbn']}", language=None), language, title=None)
        if found:
            return found

    query = f'intitle:"{_short_title(title)}"'
    if authors:
        # Con el apellido basta, y así "J. K. Rowling" y "J.K. Rowling" coinciden.
        query += f' inauthor:"{authors[0].split()[-1]}"'
    return _pick(_query(query, language=language), language, title=title)


def _query(q: str, language: str | None) -> list[dict]:
    params = {"q": q, "printType": "books", "maxResults": "10", "key": GOOGLE_BOOKS_KEY}
    if language:
        params["langRestrict"] = language
    request = urllib.request.Request(f"{API}?{urllib.parse.urlencode(params)}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return json.load(response).get("items") or []


def _pick(items: list[dict], language: str, title: str | None) -> str | None:
    """
    De los resultados, la primera sinopsis que:
    - esté en el idioma que buscamos (Google a veces cuela otros),
    - sea de verdad este libro (el título empieza igual), y
    - sea lo bastante larga para contar algo.
    """
    for item in items:
        info = item.get("volumeInfo") or {}
        if info.get("language") != language:
            continue
        if title and not _same_title(title, info.get("title") or ""):
            continue
        text = _clean(info.get("description") or "")
        if len(text) >= MIN_LENGTH:
            return text
    return None


# ---------------------------------------------------------------------------
# Limpiar textos
# ---------------------------------------------------------------------------
def _clean(text: str) -> str:
    """
    Las sinopsis de Google traen a veces etiquetas HTML (<p>, <b>, <br>).
    Las quitamos: en la web se pintan como texto, nunca como HTML.
    """
    text = re.sub(r"<\s*(br|/p)\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    # Espacios repetidos fuera; como mucho una línea en blanco seguida.
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def _plain(text: str) -> str:
    """'¡Papá Rico!' → 'papa rico': sin tildes, sin signos y en minúsculas."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", text))


def _short_title(title: str) -> str:
    """El título sin subtítulo: 'Kokoro: novela' → 'Kokoro'."""
    return re.split(r"[:(\[]", title)[0].strip().replace('"', "") or title


def _same_title(ours: str, theirs: str) -> bool:
    """¿Es el mismo libro? Comparamos el principio de los dos títulos."""
    a, b = _plain(_short_title(ours)), _plain(theirs)
    return bool(a) and bool(b) and (b.startswith(a) or a.startswith(b))
