"""
Rutas de colecciones: listas tuyas con el nombre que quieras ("Verano
2026", "Japón", "Para regalar"). Un libro puede estar en varias.
"""

from fastapi import APIRouter, Depends, HTTPException
from psycopg import Connection, errors

from ..common import CARD_COLUMNS, record_activity
from ..db import get_conn
from ..schemas import CollectionIn
from ..security import current_user
from ..i18n import t

router = APIRouter(prefix="/api/collections", tags=["colecciones"])


@router.get("")
def list_collections(user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """Tus colecciones, con cuántos libros tiene cada una y las 3 últimas portadas."""
    rows = conn.execute(
        """SELECT c.id, c.name, count(cb.book_id) AS total
           FROM collections c LEFT JOIN collection_books cb ON cb.collection_id = c.id
           WHERE c.user_id = %s GROUP BY c.id ORDER BY max(cb.added_at) DESC NULLS LAST, c.created_at DESC""",
        [user["id"]],
    ).fetchall()
    for row in rows:
        row["covers"] = conn.execute(
            f"""SELECT {CARD_COLUMNS} FROM collection_books cb JOIN book_cards bc ON bc.id = cb.book_id
                WHERE cb.collection_id = %s ORDER BY cb.added_at DESC LIMIT 3""",
            [row["id"]],
        ).fetchall()
    return rows


@router.post("", status_code=201)
def create_collection(data: CollectionIn, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    name = " ".join(data.name.split())
    try:
        row = conn.execute(
            "INSERT INTO collections (user_id, name) VALUES (%s, %s) RETURNING id, name",
            [user["id"], name],
        ).fetchone()
    except errors.UniqueViolation as exc:
        raise HTTPException(409, detail=t("Ya tienes una colección con ese nombre")) from exc
    record_activity(conn, user["id"], "coleccion", detail=name)
    return {**row, "total": 0, "covers": []}


def _mine(conn: Connection, user_id: int, collection_id: int) -> dict:
    row = conn.execute("SELECT id, name FROM collections WHERE id = %s AND user_id = %s",
                       [collection_id, user_id]).fetchone()
    if row is None:
        raise HTTPException(404, detail=t("Esa colección no existe"))
    return row


@router.get("/{collection_id}")
def get_collection(collection_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    collection = _mine(conn, user["id"], collection_id)
    books = conn.execute(
        """SELECT l.* FROM collection_books cb
           JOIN library l ON l.user_id = cb.user_id AND l.book_id = cb.book_id
           WHERE cb.collection_id = %s ORDER BY cb.added_at DESC""",
        [collection_id],
    ).fetchall()
    return {**collection, "books": books}


@router.patch("/{collection_id}")
def rename_collection(collection_id: int, data: CollectionIn, user: dict = Depends(current_user),
                      conn: Connection = Depends(get_conn)):
    _mine(conn, user["id"], collection_id)
    try:
        conn.execute("UPDATE collections SET name = %s WHERE id = %s",
                     [" ".join(data.name.split()), collection_id])
    except errors.UniqueViolation as exc:
        raise HTTPException(409, detail=t("Ya tienes una colección con ese nombre")) from exc
    return _mine(conn, user["id"], collection_id)


@router.delete("/{collection_id}", status_code=204)
def delete_collection(collection_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """Borra la colección (los libros siguen en tu biblioteca)."""
    conn.execute("DELETE FROM collections WHERE id = %s AND user_id = %s", [collection_id, user["id"]])


@router.put("/{collection_id}/books/{book_id}", status_code=204)
def add_to_collection(collection_id: int, book_id: int, user: dict = Depends(current_user),
                      conn: Connection = Depends(get_conn)):
    _mine(conn, user["id"], collection_id)
    try:
        conn.execute(
            """INSERT INTO collection_books (collection_id, user_id, book_id) VALUES (%s, %s, %s)
               ON CONFLICT DO NOTHING""",
            [collection_id, user["id"], book_id],
        )
    except errors.ForeignKeyViolation as exc:
        # La clave foránea a user_books salta si el libro no es tuyo.
        raise HTTPException(404, detail=t("Ese libro no está en tu biblioteca")) from exc


@router.delete("/{collection_id}/books/{book_id}", status_code=204)
def remove_from_collection(collection_id: int, book_id: int, user: dict = Depends(current_user),
                           conn: Connection = Depends(get_conn)):
    _mine(conn, user["id"], collection_id)
    conn.execute("DELETE FROM collection_books WHERE collection_id = %s AND book_id = %s",
                 [collection_id, book_id])
