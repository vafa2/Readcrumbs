"""
Rutas de la biblioteca: listar, añadir, modificar y quitar libros.

Todas dependen de `current_user`: si no hay sesión, FastAPI responde 401
antes de ejecutar la función. Y todas las consultas filtran por
user_id, para que cada persona vea y toque SOLO sus propios libros.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from psycopg import Connection, sql

from ..db import get_conn
from ..schemas import BookCreate, LibraryEntry, LibraryUpdate, ReadingStatus, ReviewIn
from ..security import current_user

router = APIRouter(prefix="/api", tags=["biblioteca"])


# ---------------------------------------------------------------------------
# Leer la biblioteca
# ---------------------------------------------------------------------------
@router.get("/books", response_model=list[LibraryEntry])
def list_books(
    status: ReadingStatus | None = None,
    tag: str | None = None,
    user: dict = Depends(current_user),
    conn: Connection = Depends(get_conn),
):
    """
    Lista tus libros. Filtros opcionales en la URL ("query parameters"):
        /api/books?status=leyendo
        /api/books?tag=fantasía
    """
    # IMPORTANTE: los valores nunca se meten en el SQL con f-strings.
    # Se pasan aparte con %s y psycopg los escapa. Así evitamos la
    # "inyección SQL" (que alguien cuele SQL malicioso en un filtro).
    query = "SELECT * FROM library WHERE user_id = %s"
    params: list = [user["id"]]

    if status:
        query += " AND status = %s"
        params.append(status.value)
    if tag:
        query += """ AND book_id IN (
                        SELECT ubt.book_id FROM user_book_tags ubt
                        JOIN tags t ON t.id = ubt.tag_id
                        WHERE ubt.user_id = %s AND t.name = %s)"""
        params += [user["id"], tag.lower()]

    query += " ORDER BY added_at DESC"
    return conn.execute(query, params).fetchall()


@router.get("/books/{book_id}", response_model=LibraryEntry)
def get_book(book_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    return _fetch_entry(conn, user["id"], book_id)


def _fetch_entry(conn: Connection, user_id: int, book_id: int) -> dict:
    row = conn.execute(
        "SELECT * FROM library WHERE user_id = %s AND book_id = %s",
        [user_id, book_id],
    ).fetchone()
    if row is None:
        # 404 = "no encontrado". FastAPI lo convierte en una respuesta JSON.
        raise HTTPException(status_code=404, detail="Ese libro no está en tu biblioteca")
    return row


# ---------------------------------------------------------------------------
# Añadir un libro
# ---------------------------------------------------------------------------
@router.post("/books", response_model=LibraryEntry, status_code=201)
def create_book(book: BookCreate, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """
    Crea el libro, sus autores y tags (si no existían) y lo añade a tu
    biblioteca. Todo ocurre en UNA transacción: si algo falla a mitad,
    no se guarda nada (ver get_conn en db.py).
    """
    cover = book.cover_url if (book.cover_url or "").startswith("https://") else None
    book_id = conn.execute(
        """INSERT INTO books (title, published_year, pages, isbn, cover_url)
           VALUES (%s, %s, %s, %s, %s) RETURNING id""",
        [book.title.strip(), book.published_year, book.pages, book.isbn, cover],
    ).fetchone()["id"]
    # RETURNING id: Postgres nos devuelve el id que acaba de generar.

    for name in _clean(book.authors):
        conn.execute(
            "INSERT INTO book_authors (book_id, author_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            [book_id, _get_or_create(conn, "authors", name)],
        )

    # Si ya lo estás leyendo (o lo has terminado), apuntamos la fecha de hoy.
    today = date.today()
    started = today if book.status in (ReadingStatus.leyendo, ReadingStatus.leido) else None
    finished = today if book.status == ReadingStatus.leido else None
    conn.execute(
        """INSERT INTO user_books (user_id, book_id, status, started_at, finished_at)
           VALUES (%s, %s, %s, %s, %s)""",
        [user["id"], book_id, book.status.value, started, finished],
    )
    # Las etiquetas van DESPUÉS: dependen de la fila de user_books.
    _set_tags(conn, user["id"], book_id, book.tags)
    return _fetch_entry(conn, user["id"], book_id)


def _clean(names: list[str]) -> list[str]:
    """Quita espacios, vacíos y repetidos ("Fantasía", " fantasía " → uno solo)."""
    seen, result = set(), []
    for name in names:
        name = " ".join(name.split())
        if name and name.lower() not in seen:
            seen.add(name.lower())
            result.append(name)
    return result


def _get_or_create(conn: Connection, table: str, name: str) -> int:
    """
    Devuelve el id de un autor/tag por su nombre, creándolo si no existe.

    `ON CONFLICT (name) DO UPDATE` es un "upsert": si ya hay una fila con ese
    nombre (la restricción UNIQUE salta), en vez de dar error la "actualiza"
    sin cambiar nada, y así RETURNING nos da el id en los dos casos.
    `sql.Identifier` mete el nombre de la tabla de forma segura.
    """
    query = sql.SQL(
        "INSERT INTO {} (name) VALUES (%s) "
        "ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name RETURNING id"
    ).format(sql.Identifier(table))
    return conn.execute(query, [name]).fetchone()["id"]


def _set_tags(conn: Connection, user_id: int, book_id: int, tags: list[str]) -> None:
    """Sustituye TUS tags de un libro por la lista nueva (en minúsculas)."""
    conn.execute("DELETE FROM user_book_tags WHERE user_id = %s AND book_id = %s", [user_id, book_id])
    for name in _clean([t.lower() for t in tags]):
        conn.execute(
            """INSERT INTO user_book_tags (user_id, book_id, tag_id)
               VALUES (%s, %s, %s) ON CONFLICT DO NOTHING""",
            [user_id, book_id, _get_or_create(conn, "tags", name)],
        )


# ---------------------------------------------------------------------------
# Cambiar estado, nota, fechas y tags
# ---------------------------------------------------------------------------
@router.patch("/books/{book_id}", response_model=LibraryEntry)
def update_book(
    book_id: int,
    changes: LibraryUpdate,
    user: dict = Depends(current_user),
    conn: Connection = Depends(get_conn),
):
    _fetch_entry(conn, user["id"], book_id)  # 404 si no es tuyo

    # exclude_unset=True: solo los campos que el frontend envió de verdad
    # (así distinguimos "no me has mandado rating" de "pon rating a vacío").
    fields = changes.model_dump(exclude_unset=True)

    # Los tags viven en otra tabla, así que van aparte.
    if "tags" in fields:
        _set_tags(conn, user["id"], book_id, fields.pop("tags") or [])

    # Pequeña comodidad: al empezar o terminar un libro, ponemos la fecha
    # de hoy si no nos han dado otra.
    if fields.get("status") in (ReadingStatus.leyendo, ReadingStatus.leido) and "started_at" not in fields:
        fields["started_at"] = _keep_or_today(conn, user["id"], book_id, "started_at")
    if fields.get("status") == ReadingStatus.leido and "finished_at" not in fields:
        fields["finished_at"] = _keep_or_today(conn, user["id"], book_id, "finished_at")

    if fields:
        # Construimos "SET status = %s, rating = %s" solo con los campos recibidos.
        assignments = sql.SQL(", ").join(
            sql.SQL("{} = %s").format(sql.Identifier(col)) for col in fields
        )
        values = [v.value if isinstance(v, ReadingStatus) else v for v in fields.values()]
        conn.execute(
            sql.SQL("UPDATE user_books SET {} WHERE user_id = %s AND book_id = %s").format(assignments),
            [*values, user["id"], book_id],
        )
    return _fetch_entry(conn, user["id"], book_id)


def _keep_or_today(conn: Connection, user_id: int, book_id: int, column: str) -> date:
    row = conn.execute(
        sql.SQL("SELECT {} AS d FROM user_books WHERE user_id = %s AND book_id = %s").format(
            sql.Identifier(column)
        ),
        [user_id, book_id],
    ).fetchone()
    return (row and row["d"]) or date.today()


# ---------------------------------------------------------------------------
# Reseñas
# ---------------------------------------------------------------------------
@router.put("/books/{book_id}/review", response_model=LibraryEntry)
def save_review(
    book_id: int,
    review: ReviewIn,
    user: dict = Depends(current_user),
    conn: Connection = Depends(get_conn),
):
    """Crea, reemplaza o (si llega vacía) borra la reseña."""
    _fetch_entry(conn, user["id"], book_id)
    body = review.body.strip()
    if body:
        conn.execute(
            """INSERT INTO reviews (user_id, book_id, body) VALUES (%s, %s, %s)
               ON CONFLICT (user_id, book_id)
               DO UPDATE SET body = EXCLUDED.body, updated_at = now()""",
            [user["id"], book_id, body],
        )
    else:
        conn.execute("DELETE FROM reviews WHERE user_id = %s AND book_id = %s", [user["id"], book_id])
    return _fetch_entry(conn, user["id"], book_id)


# ---------------------------------------------------------------------------
# Quitar un libro de tu biblioteca
# ---------------------------------------------------------------------------
@router.delete("/books/{book_id}", status_code=204)
def remove_book(book_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """
    Borra tu relación con el libro (y tu reseña, por el ON DELETE CASCADE).
    El libro sigue en el catálogo `books`, por si otra persona lo tiene.
    """
    conn.execute("DELETE FROM user_books WHERE user_id = %s AND book_id = %s", [user["id"], book_id])


# ---------------------------------------------------------------------------
# Tags y estadísticas
# ---------------------------------------------------------------------------
@router.get("/tags")
def list_tags(user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """Los tags que TÚ usas, con cuántos libros tienes de cada uno."""
    return conn.execute(
        """SELECT t.name, count(*) AS total
           FROM user_book_tags ubt
           JOIN tags t ON t.id = ubt.tag_id
           WHERE ubt.user_id = %s
           GROUP BY t.name
           ORDER BY total DESC, t.name""",
        [user["id"]],
    ).fetchall()


@router.get("/stats")
def stats(user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """Un ejemplo de GROUP BY y funciones de agregación (count, avg, sum)."""
    by_status = conn.execute(
        """SELECT status, count(*) AS total
           FROM user_books WHERE user_id = %s
           GROUP BY status""",
        [user["id"]],
    ).fetchall()
    # FILTER (WHERE ...) aplica la agregación solo a las filas que cumplen la condición.
    totals = conn.execute(
        """SELECT round(avg(ub.rating), 1) AS avg_rating,
                  count(*) FILTER (WHERE ub.status = 'leido'
                     AND date_part('year', ub.finished_at) = date_part('year', now())) AS read_this_year,
                  coalesce(sum(b.pages) FILTER (WHERE ub.status = 'leido'
                     AND date_part('year', ub.finished_at) = date_part('year', now())), 0) AS pages_this_year
           FROM user_books ub JOIN books b ON b.id = ub.book_id
           WHERE ub.user_id = %s""",
        [user["id"]],
    ).fetchone()
    return {"by_status": {r["status"]: r["total"] for r in by_status}, **totals}
