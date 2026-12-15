"""
Traer tus libros de Goodreads.

Goodreads deja descargar toda tu biblioteca en un fichero CSV (una hoja de
cálculo en texto: una fila por libro y columnas separadas por comas). En
Ajustes → Tus datos eliges ese fichero y:

1. Tu navegador lo lee y lo convierte en filas (ver goodreads.js). No se
   sube el fichero entero: solo los datos que nos interesan.
2. Las envía aquí en grupos de 100. Cada grupo es una transacción: si algo
   falla, ese grupo no se guarda a medias.
3. Aquí cada fila se convierte en un libro de tu biblioteca: estante,
   nota, fechas, estanterías propias (como etiquetas) y reseña.
4. Los libros nuevos llegan sin portada. Un hilo del servidor los busca
   después en Open Library, uno a uno, y les pone portada (importer.py).

Los libros importados NO se cuentan a tus amigos como actividad: si no,
les llegarían de golpe cientos de "Vane ha terminado...".
"""

import html
import re
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from psycopg import Connection
from pydantic import BaseModel, Field

from .. import importer
from ..db import get_conn
from ..security import current_user
from .books import _clean, _find_existing, _get_or_create, _set_tags

router = APIRouter(prefix="/api/import", tags=["importar"])

BATCH_SIZE = 100   # filas por petición (goodreads.js las manda así)


class GoodreadsRow(BaseModel):
    """Una fila del CSV de Goodreads, ya leída por el navegador."""
    title: str = Field(min_length=1, max_length=500)
    authors: list[Annotated[str, Field(max_length=200)]] = Field(min_length=1, max_length=10)
    isbn: str | None = Field(default=None, max_length=20)
    rating: int | None = Field(default=None, ge=0, le=5)        # 0 = sin nota en Goodreads
    pages: int | None = Field(default=None, ge=0, lt=100_000)
    published_year: int | None = Field(default=None, ge=0, le=2100)
    date_read: date | None = None
    date_added: date | None = None
    shelf: str = Field(default="to-read", max_length=100)       # el estante "exclusivo"
    shelves: list[Annotated[str, Field(max_length=100)]] = Field(default=[], max_length=50)
    review: str | None = Field(default=None, max_length=30_000)
    spoiler: bool = False


class GoodreadsBatch(BaseModel):
    rows: list[GoodreadsRow] = Field(min_length=1, max_length=BATCH_SIZE)


# Los tres estantes de siempre de Goodreads y a qué estante nuestro van.
STATUS_FOR_SHELF = {"read": "leido", "currently-reading": "leyendo", "to-read": "quiero_leer"}
# Estantes que la gente crea para lo que deja a medias: "dnf", "abandonados"...
ABANDONED = re.compile(r"\b(dnf|did[-_ ]?not[-_ ]?finish|abandon|abandonad|dejad)", re.IGNORECASE)
# Goodreads pone la saga en el título: "Trono de cristal (Trono de cristal, #1)".
# La quitamos para que el título sea el del libro.
SERIES = re.compile(r"\s*\([^()]*#\s*\d+(\.\d+)?\)\s*$")


@router.post("/goodreads")
def import_goodreads(batch: GoodreadsBatch, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """
    Guarda un grupo de libros de Goodreads en tu biblioteca.
    Devuelve cuántos se han añadido y cuántos ya tenías.
    """
    added = already = 0
    for row in batch.rows:
        if _import_row(conn, user, row):
            added += 1
        else:
            already += 1
    # Los libros nuevos necesitan portada: que el buscador se ponga a ello
    # (si ya estaba trabajando, no hace nada).
    importer.start()
    return {"added": added, "already": already}


def _import_row(conn: Connection, user: dict, row: GoodreadsRow) -> bool:
    """Mete un libro en tu biblioteca. False si ya lo tenías."""
    title = SERIES.sub("", row.title).strip() or row.title.strip()
    authors = _clean(row.authors)
    isbn = re.sub(r"[^0-9Xx]", "", row.isbn or "") or None

    book_id = _find_existing(conn, None, isbn) or _find_by_title(conn, title, authors[0])
    if book_id is None:
        book_id = conn.execute(
            """INSERT INTO books (title, published_year, pages, isbn) VALUES (%s, %s, %s, %s) RETURNING id""",
            [title, row.published_year, row.pages or None, isbn],
        ).fetchone()["id"]
        for name in authors:
            conn.execute(
                "INSERT INTO book_authors (book_id, author_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                [book_id, _get_or_create(conn, "authors", name)],
            )
    elif conn.execute("SELECT 1 FROM user_books WHERE user_id = %s AND book_id = %s",
                      [user["id"], book_id]).fetchone():
        return False   # ya estaba en tu biblioteca: no lo tocamos

    status = _status(row.shelf)
    rating = row.rating or None                  # en Goodreads, 0 estrellas = sin nota
    finished = row.date_read if status == "leido" else None
    conn.execute(
        """INSERT INTO user_books (user_id, book_id, status, rating, rated_at, finished_at, added_at, current_page)
           VALUES (%s, %s, %s, %s, %s, %s, coalesce(%s::date::timestamptz, now()), %s)""",
        [user["id"], book_id, status, rating,
         # Cuándo pusiste la nota: no lo sabemos, así que usamos cuándo lo leíste.
         (row.date_read or row.date_added or date.today()) if rating else None,
         finished, row.date_added, 0 if status == "leyendo" else None],
    )
    _set_tags(conn, user["id"], book_id, _tags(row))

    review = _plain_review(row.review)
    if review:
        conn.execute(
            """INSERT INTO reviews (user_id, book_id, body, spoiler, language)
               VALUES (%s, %s, %s, %s, %s) ON CONFLICT (user_id, book_id) DO NOTHING""",
            [user["id"], book_id, review, row.spoiler, _guess_language(review, user["language"])],
        )
    return True


def _find_by_title(conn: Connection, title: str, author: str) -> int | None:
    """Sin ISBN, buscamos el libro por título y autor (sin mirar mayúsculas)."""
    row = conn.execute(
        """SELECT b.id FROM books b
             JOIN book_authors ba ON ba.book_id = b.id
             JOIN authors a ON a.id = ba.author_id
            WHERE (lower(b.title) = lower(%s) OR lower(b.title_en) = lower(%s))
              AND lower(a.name) = lower(%s)
            ORDER BY b.id LIMIT 1""",
        [title, title, author],
    ).fetchone()
    return row["id"] if row else None


def _status(shelf: str) -> str:
    """El estante de Goodreads → el nuestro. Los inventados van a "Quiero leer"."""
    shelf = shelf.strip().lower()
    if shelf in STATUS_FOR_SHELF:
        return STATUS_FOR_SHELF[shelf]
    return "abandonado" if ABANDONED.search(shelf) else "quiero_leer"


def _tags(row: GoodreadsRow) -> list[str]:
    """
    Tus estanterías propias de Goodreads ("favoritos", "club-de-lectura")
    pasan a ser etiquetas. Las tres de siempre no, porque ya son el estante.
    """
    names = [*row.shelves, row.shelf]
    return [n.replace("-", " ")[:40] for n in names
            if n.strip() and n.strip().lower() not in STATUS_FOR_SHELF and not ABANDONED.search(n)][:20]


def _plain_review(text: str | None) -> str | None:
    """Las reseñas de Goodreads llegan con HTML (<br/>, <i>...). Las dejamos en texto."""
    if not text:
        return None
    text = re.sub(r"<\s*br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text or None


# Palabras muy frecuentes de cada idioma: contando cuántas aparecen se
# adivina bastante bien en qué idioma está escrita una reseña.
_COMMON = {
    "es": {"el", "la", "de", "que", "y", "en", "los", "las", "un", "una", "es", "por", "con", "para", "pero", "muy", "me", "lo", "se", "libro"},
    "en": {"the", "and", "of", "to", "a", "is", "in", "it", "that", "this", "was", "for", "but", "with", "i", "my", "book", "very"},
}


def _guess_language(text: str, default: str) -> str:
    words = re.findall(r"[a-záéíóúñü]+", text.lower())
    score = {lang: sum(w in common for w in words) for lang, common in _COMMON.items()}
    if score["es"] == score["en"]:
        return default
    return max(score, key=score.get)
