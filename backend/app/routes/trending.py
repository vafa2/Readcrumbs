"""
Rutas públicas de Inicio con datos de Open Library:

    GET /api/trending?period=semana          lo más leído ahora
    GET /api/subjects                        las etiquetas (temas reales)
    GET /api/subjects/fantasia/books?order=... los libros de una etiqueta

Los datos llegan de openlibrary.py, que los tiene preparados de antemano
(y renueva cada hora) junto con sus portadas. Aquí cada libro se mete en
nuestro catálogo, si no estaba, para que tenga un id nuestro: con él se
abre la ficha y se guarda en tu biblioteca. Su portada queda como
/portadas/123-M.jpg (ver covers.py).

El ranking hecho con las notas de Readcrumbs (/api/rankings, en
catalog.py) sigue ahí para cuando haya muchas cuentas.
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import Connection

from .. import openlibrary, recommender
from ..common import book_cards
from ..db import get_conn
from ..i18n import current_language, t, tag_name

router = APIRouter(prefix="/api", tags=["lo más leído"])

Period = Literal["hoy", "semana", "mes", "ano", "siempre"]
Order = Literal["leidos", "valorados"]

UNAVAILABLE = "Open Library no responde ahora mismo. Vuelve a probar en un rato."


@router.get("/trending")
def trending(period: Period = "semana", limit: int = Query(10, ge=1, le=20), conn: Connection = Depends(get_conn)):
    """Lo más leído ahora en Open Library: hoy, esta semana, este mes, este año o siempre."""
    try:
        works = openlibrary.trending(period, lang=current_language())
    except openlibrary.OpenLibraryError:
        raise HTTPException(503, detail=t(UNAVAILABLE))
    return {"period": period, "source": "Open Library", "items": _with_our_books(conn, works[:limit])}


@router.get("/subjects")
def list_tags():
    """Las etiquetas de Inicio: temas reales de Open Library, con su nombre en tu idioma."""
    return [{"slug": slug, "name": tag_name(slug, name)} for slug, name, _query, _genre in openlibrary.TAGS]


@router.get("/subjects/{slug}/books")
def tag_books(slug: str, order: Order = "leidos", limit: int = Query(12, ge=1, le=20), conn: Connection = Depends(get_conn)):
    """Los libros de una etiqueta: los más leídos ahora o los mejor valorados."""
    if slug not in openlibrary.TAGS_BY_SLUG:
        raise HTTPException(404, detail=t("Esa etiqueta no existe"))
    try:
        works = openlibrary.tag_books(slug, order, limit, lang=current_language())
    except openlibrary.OpenLibraryError:
        raise HTTPException(503, detail=t(UNAVAILABLE))
    return {"tag": slug, "order": order, "items": _with_our_books(conn, works)}


def _with_our_books(conn: Connection, works: list[dict]) -> list[dict]:
    """
    Para cada obra de Open Library: su libro en nuestro catálogo (lo crea
    si no existe) y lo que dicen de él los lectores de Open Library.
    """
    ids = save_works(conn, works)
    cards = book_cards(conn, list(ids.values()))
    return [
        {
            "position": position,
            "book": cards[ids[work["ol_key"]]],
            "rating": work["rating"],          # nota media en Open Library (de 1 a 5)
            "ratings": work["ratings"],        # cuántas notas
            "reading_now": work["reading_now"],
            "read": work["read"],
            "want": work["want"],
        }
        for position, work in enumerate(works, start=1)
    ]


def save_works(conn: Connection, works: list[dict]) -> dict[str, int]:
    """
    Mete en la tabla books las obras que aún no estaban y devuelve
    {clave de Open Library: id nuestro} para todas.

    Los títulos: books.title es el de la edición en español (o el inglés,
    si no hay) y books.title_en, el de la edición en inglés (ver
    openlibrary.clean_works). Si el libro ya existía y ahora sabemos sus
    dos títulos (work["complete"]), los corregimos cuando no coinciden:
    así se arreglan los libros que entraron con el título en otro idioma.
    Lo demás (portada, páginas, género...) no se toca nunca.

    También guarda los temas de cada obra (recommender.store_features),
    que es lo que usa el motor de recomendaciones de Para ti.
    """
    keys = [w["ol_key"] for w in works]
    rows = conn.execute("SELECT id, ol_key, title, title_en, titles_checked FROM books WHERE ol_key = ANY(%s)",
                        [keys]).fetchall()
    ids = {r["ol_key"]: r["id"] for r in rows}
    saved = {r["ol_key"]: r for r in rows}

    for work in works:
        row = saved.get(work["ol_key"])
        if row is not None:
            if work["complete"]:
                # Sabemos los dos títulos: si no son los que tenemos, los cambiamos.
                if (row["title"], row["title_en"], row["titles_checked"]) != (work["title_es"], work["title_en"], True):
                    conn.execute("UPDATE books SET title = %s, title_en = %s, titles_checked = true WHERE id = %s",
                                 [work["title_es"], work["title_en"], row["id"]])
            elif work["title_en"] and row["title_en"] is None and not row["titles_checked"]:
                # Solo sabemos el inglés: lo apuntamos, sin tocar el español.
                conn.execute("UPDATE books SET title_en = %s WHERE id = %s", [work["title_en"], row["id"]])
            continue
        # ON CONFLICT ... DO NOTHING: si otra visita lo ha creado justo a la
        # vez (el índice único de ol_key salta), no damos error.
        row = conn.execute(
            """INSERT INTO books (title, title_en, titles_checked, published_year, pages, cover_url, ol_key, genre)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (ol_key) WHERE ol_key IS NOT NULL DO NOTHING
               RETURNING id""",
            [work["title_es"] or work["title"], work["title_en"], work["complete"], work["published_year"],
             work["pages"], work["cover_url"], work["ol_key"], work["genre"]],
        ).fetchone()
        if row is None:          # lo creó otra visita: lo buscamos
            ids[work["ol_key"]] = conn.execute("SELECT id FROM books WHERE ol_key = %s", [work["ol_key"]]).fetchone()["id"]
            continue
        ids[work["ol_key"]] = row["id"]
        for name in work["authors"]:
            author_id = conn.execute(
                """INSERT INTO authors (name) VALUES (%s)
                   ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name RETURNING id""",
                [name[:200]],
            ).fetchone()["id"]
            conn.execute("INSERT INTO book_authors (book_id, author_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                         [row["id"], author_id])
    # Sus temas y su nota en Open Library, para el motor de recomendaciones.
    recommender.store_features(conn, ids, works)
    # Guardamos ya (COMMIT) para que los libros existan aunque luego algo falle.
    conn.commit()
    return ids
