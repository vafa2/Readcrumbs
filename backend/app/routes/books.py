"""
Rutas de la biblioteca: listar, añadir, modificar y quitar libros, y
apuntar por qué página vas.

Todas dependen de `current_user`: si no hay sesión, FastAPI responde 401
antes de ejecutar la función. Y todas las consultas filtran por
user_id, para que cada persona vea y toque SOLO sus propios libros.
"""

from fastapi import APIRouter, Depends, HTTPException
from psycopg import Connection, sql

from .. import covers
from ..common import record_activity, today_for
from ..db import get_conn
from ..schemas import BookCreate, LibraryEntry, LibraryUpdate, ProgressIn, ReadingStatus, ReviewIn
from ..security import current_user
from ..i18n import t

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

    query += " ORDER BY updated_at DESC, added_at DESC"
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
        raise HTTPException(status_code=404, detail=t("Ese libro no está en tu biblioteca"))
    return row


# ---------------------------------------------------------------------------
# Añadir un libro
# ---------------------------------------------------------------------------
@router.post("/books", response_model=LibraryEntry, status_code=201)
def create_book(book: BookCreate, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """
    Añade un libro a tu biblioteca. Todo ocurre en UNA transacción: si algo
    falla a mitad, no se guarda nada (ver get_conn en db.py).

    El catálogo es compartido: primero buscamos si el libro ya existe (por
    su clave de Open Library o por su ISBN) y solo si no, lo creamos. Así
    todas las notas de "Kokoro" cuentan para el mismo libro en el ranking.
    """
    # Las portadas de Open Library se guardan con nuestra dirección
    # (/portadas/123-M.jpg): así salen al momento (ver covers.py).
    cover = covers.normalize_url(book.cover_url)
    genre = _valid_genre(conn, book.genre)
    book_id = _find_existing(conn, book.ol_key, book.isbn)

    if book_id is None:
        book_id = conn.execute(
            """INSERT INTO books (title, title_en, published_year, pages, isbn, cover_url, ol_key, genre)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            [book.title.strip(), (book.title_en or "").strip() or None, book.published_year, book.pages,
             book.isbn, cover, book.ol_key, genre],
        ).fetchone()["id"]
        # RETURNING id: Postgres nos devuelve el id que acaba de generar.
        for name in _clean(book.authors):
            conn.execute(
                "INSERT INTO book_authors (book_id, author_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                [book_id, _get_or_create(conn, "authors", name)],
            )
    else:
        # Ya existía: completamos lo que le faltara (COALESCE devuelve el
        # primer valor que no sea NULL, así que nunca pisa datos buenos).
        conn.execute(
            """UPDATE books SET cover_url = coalesce(cover_url, %s), pages = coalesce(pages, %s),
                      published_year = coalesce(published_year, %s), isbn = coalesce(isbn, %s),
                      genre = coalesce(genre, %s)
               WHERE id = %s""",
            [cover, book.pages, book.published_year, book.isbn, genre, book_id],
        )
        mine = conn.execute(
            "SELECT 1 FROM user_books WHERE user_id = %s AND book_id = %s", [user["id"], book_id]
        ).fetchone()
        if mine:
            # 409 = "conflicto": ya lo tienes.
            raise HTTPException(409, detail=t("Ese libro ya está en tu biblioteca"))

    # Si ya lo estás leyendo (o lo has terminado), apuntamos la fecha de hoy.
    today = today_for(conn, user)
    started = today if book.status in (ReadingStatus.leyendo, ReadingStatus.leido) else None
    finished = today if book.status == ReadingStatus.leido else None
    conn.execute(
        """INSERT INTO user_books (user_id, book_id, status, started_at, finished_at, current_page)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        [user["id"], book_id, book.status.value, started, finished,
         0 if book.status == ReadingStatus.leyendo else None],
    )
    # Las etiquetas van DESPUÉS: dependen de la fila de user_books.
    _set_tags(conn, user["id"], book_id, book.tags)
    _status_activity(conn, user["id"], book_id, book.status)
    return _fetch_entry(conn, user["id"], book_id)


def _find_existing(conn: Connection, ol_key: str | None, isbn: str | None) -> int | None:
    """Busca el libro en el catálogo: primero por clave de Open Library, luego por ISBN."""
    if ol_key:
        row = conn.execute("SELECT id FROM books WHERE ol_key = %s", [ol_key]).fetchone()
        if row:
            return row["id"]
    if isbn:
        row = conn.execute("SELECT id FROM books WHERE isbn = %s ORDER BY id LIMIT 1", [isbn]).fetchone()
        if row:
            return row["id"]
    return None


def _valid_genre(conn: Connection, genre: str | None) -> str | None:
    if not genre:
        return None
    row = conn.execute("SELECT slug FROM genres WHERE slug = %s", [genre]).fetchone()
    if row is None:
        raise HTTPException(422, detail=t("Ese género no existe"))
    return row["slug"]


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


def _set_moods(conn: Connection, user_id: int, book_id: int, moods: list[str]) -> None:
    """Sustituye tus etiquetas de ánimo de un libro (como mucho 3)."""
    moods = list(dict.fromkeys(moods))[:3]   # quita repetidas manteniendo el orden
    valid = conn.execute("SELECT slug FROM moods WHERE slug = ANY(%s)", [moods]).fetchall()
    if len(valid) != len(moods):
        raise HTTPException(422, detail=t("Alguna etiqueta de ánimo no existe"))
    conn.execute("DELETE FROM user_book_moods WHERE user_id = %s AND book_id = %s", [user_id, book_id])
    for mood in moods:
        conn.execute(
            "INSERT INTO user_book_moods (user_id, book_id, mood) VALUES (%s, %s, %s)",
            [user_id, book_id, mood],
        )


# Qué se cuenta a tus amigos cuando cambias un libro de estante.
_ACTIVITY_FOR_STATUS = {
    ReadingStatus.quiero_leer: "quiere",
    ReadingStatus.leyendo: "empieza",
    ReadingStatus.leido: "termina",
    ReadingStatus.abandonado: "abandona",
}


def _status_activity(conn: Connection, user_id: int, book_id: int, status: ReadingStatus, rating=None) -> None:
    record_activity(conn, user_id, _ACTIVITY_FOR_STATUS[status], book_id, rating=rating)


# ---------------------------------------------------------------------------
# Cambiar estado, nota, fechas, tags, ánimos y género
# ---------------------------------------------------------------------------
@router.patch("/books/{book_id}", response_model=LibraryEntry)
def update_book(
    book_id: int,
    changes: LibraryUpdate,
    user: dict = Depends(current_user),
    conn: Connection = Depends(get_conn),
):
    before = _fetch_entry(conn, user["id"], book_id)  # 404 si no es tuyo
    today = today_for(conn, user)

    # exclude_unset=True: solo los campos que el frontend envió de verdad
    # (así distinguimos "no me has mandado rating" de "pon rating a vacío").
    fields = changes.model_dump(exclude_unset=True)

    # Los tags y los ánimos viven en otras tablas, así que van aparte.
    if "tags" in fields:
        _set_tags(conn, user["id"], book_id, fields.pop("tags") or [])
    if "moods" in fields:
        _set_moods(conn, user["id"], book_id, fields.pop("moods") or [])
    # El género es del libro (de todos), no de tu relación con él.
    if "genre" in fields:
        conn.execute("UPDATE books SET genre = %s WHERE id = %s",
                     [_valid_genre(conn, fields.pop("genre")), book_id])

    status = fields.get("status")
    # Pequeñas comodidades al cambiar de estante:
    #  - al empezar o terminar, la fecha de hoy si no nos han dado otra;
    #  - al empezar, la página 0; al terminar, la última página.
    if status in (ReadingStatus.leyendo, ReadingStatus.leido) and "started_at" not in fields:
        fields["started_at"] = before["started_at"] or today
    if status == ReadingStatus.leido and "finished_at" not in fields:
        fields["finished_at"] = before["finished_at"] or today
    if status == ReadingStatus.leyendo and before["current_page"] is None and "current_page" not in fields:
        fields["current_page"] = 0
    if status == ReadingStatus.leido and before["pages"] and "current_page" not in fields:
        fields["current_page"] = before["pages"]
    if "rating" in fields:
        # Apuntamos cuándo se puso la nota: los rankings "de esta semana"
        # cuentan las notas puestas esta semana.
        fields["rated_at"] = None if fields["rating"] is None else _now(conn)

    if fields:
        # Construimos "SET status = %s, rating = %s" solo con los campos recibidos.
        assignments = sql.SQL(", ").join(
            sql.SQL("{} = %s").format(sql.Identifier(col)) for col in [*fields, "updated_at"]
        )
        values = [v.value if isinstance(v, ReadingStatus) else v for v in fields.values()]
        conn.execute(
            sql.SQL("UPDATE user_books SET {} WHERE user_id = %s AND book_id = %s").format(assignments),
            [*values, _now(conn), user["id"], book_id],
        )

    after = _fetch_entry(conn, user["id"], book_id)
    if status and status != before["status"]:
        _status_activity(conn, user["id"], book_id, status, after["rating"])
    elif "rating" in fields and after["status"] == ReadingStatus.leido:
        # Le has puesto nota a un libro ya terminado: la actualizamos en el
        # último "terminó" de tu actividad, para que tus amigos la vean.
        conn.execute(
            """UPDATE activity SET rating = %s
               WHERE id = (SELECT id FROM activity WHERE user_id = %s AND book_id = %s
                           AND kind = 'termina' ORDER BY created_at DESC LIMIT 1)""",
            [after["rating"], user["id"], book_id],
        )
    return after


def _now(conn: Connection):
    return conn.execute("SELECT now() AS t").fetchone()["t"]


# ---------------------------------------------------------------------------
# Progreso: "Actualizar página"
# ---------------------------------------------------------------------------
@router.post("/books/{book_id}/progress", response_model=LibraryEntry)
def update_progress(
    book_id: int,
    progress: ProgressIn,
    user: dict = Depends(current_user),
    conn: Connection = Depends(get_conn),
):
    """
    Apunta por qué página vas. Además de guardar la página actual, suma
    las páginas leídas HOY en reading_log, que es de donde salen tu racha,
    el calendario del diario y las rachas con amigos.
    """
    entry = _fetch_entry(conn, user["id"], book_id)
    today = today_for(conn, user)
    if entry["pages"] and progress.page > entry["pages"]:
        raise HTTPException(422, detail=t("Este libro tiene {paginas} páginas", paginas=entry['pages']))

    previous = entry["current_page"] or 0
    read_now = max(0, progress.page - previous)

    # Upsert en reading_log: si ya había fila de hoy para este libro, se
    # suman las páginas y se amplía el tramo "de la página X a la Y".
    conn.execute(
        """INSERT INTO reading_log (user_id, book_id, day, pages, from_page, to_page, minutes)
           VALUES (%(u)s, %(b)s, %(d)s, %(p)s, %(desde)s, %(hasta)s, %(min)s)
           ON CONFLICT (user_id, book_id, day) DO UPDATE SET
               pages     = reading_log.pages + EXCLUDED.pages,
               from_page = least(reading_log.from_page, EXCLUDED.from_page),
               to_page   = greatest(reading_log.to_page, EXCLUDED.to_page),
               minutes   = CASE WHEN EXCLUDED.minutes IS NULL THEN reading_log.minutes
                                ELSE least(1440, coalesce(reading_log.minutes, 0) + EXCLUDED.minutes) END""",
        {"u": user["id"], "b": book_id, "d": today, "p": read_now,
         "desde": min(previous, progress.page), "hasta": progress.page, "min": progress.minutes},
    )
    # Con %(nombre)s los parámetros se pasan en un diccionario: más fácil
    # de leer cuando hay muchos.

    changes = {"current_page": progress.page}
    if entry["status"] == ReadingStatus.quiero_leer:
        # Si apuntas páginas de un libro que no habías empezado, es que ya lo lees.
        changes.update(status=ReadingStatus.leyendo.value, started_at=today)
        record_activity(conn, user["id"], "empieza", book_id)
    assignments = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in changes)
    conn.execute(
        sql.SQL("UPDATE user_books SET {}, updated_at = now() WHERE user_id = %s AND book_id = %s").format(assignments),
        [*changes.values(), user["id"], book_id],
    )
    return _fetch_entry(conn, user["id"], book_id)


# ---------------------------------------------------------------------------
# Relecturas
# ---------------------------------------------------------------------------
@router.post("/books/{book_id}/reread", response_model=LibraryEntry)
def reread(book_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """
    "Volver a leer": la lectura terminada pasa al historial (past_readings)
    y el libro vuelve a "Leyendo" desde la página 0. La nota se queda: al
    terminar puedes cambiarla si esta vez te ha parecido otra cosa.
    """
    entry = _fetch_entry(conn, user["id"], book_id)
    if entry["status"] not in (ReadingStatus.leido, ReadingStatus.abandonado):
        raise HTTPException(409, detail=t("Solo puedes releer un libro que ya has terminado o dejado"))
    conn.execute(
        """INSERT INTO past_readings (user_id, book_id, started_at, finished_at, rating)
           VALUES (%s, %s, %s, %s, %s)""",
        [user["id"], book_id, entry["started_at"], entry["finished_at"], entry["rating"]],
    )
    conn.execute(
        """UPDATE user_books SET status = 'leyendo', started_at = %s, finished_at = NULL,
                  current_page = 0, updated_at = now()
           WHERE user_id = %s AND book_id = %s""",
        [today_for(conn, user), user["id"], book_id],
    )
    record_activity(conn, user["id"], "relee", book_id)
    return _fetch_entry(conn, user["id"], book_id)


@router.get("/books/{book_id}/readings")
def readings(book_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """Tus lecturas de un libro: la actual y las anteriores."""
    entry = _fetch_entry(conn, user["id"], book_id)
    past = conn.execute(
        """SELECT started_at, finished_at, rating FROM past_readings
           WHERE user_id = %s AND book_id = %s ORDER BY finished_at DESC NULLS LAST""",
        [user["id"], book_id],
    ).fetchall()
    current = {k: entry[k] for k in ("started_at", "finished_at", "rating", "status")}
    return {"current": current, "past": past}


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
    entry = _fetch_entry(conn, user["id"], book_id)
    body = review.body.strip()
    if body:
        conn.execute(
            """INSERT INTO reviews (user_id, book_id, body, spoiler, language) VALUES (%s, %s, %s, %s, %s)
               ON CONFLICT (user_id, book_id)
               DO UPDATE SET body = EXCLUDED.body, spoiler = EXCLUDED.spoiler,
                             language = EXCLUDED.language, updated_at = now()""",
            # La reseña queda marcada con tu idioma (ver la ficha en catalog.py).
            [user["id"], book_id, body, review.spoiler, user["language"]],
        )
        # A tus amigos les llega un trocito (nunca si tiene spoilers).
        snippet = None if review.spoiler else (body[:160] + ("…" if len(body) > 160 else ""))
        conn.execute("DELETE FROM activity WHERE user_id = %s AND book_id = %s AND kind = 'resena'",
                     [user["id"], book_id])
        record_activity(conn, user["id"], "resena", book_id, rating=entry["rating"], detail=snippet)
    else:
        conn.execute("DELETE FROM reviews WHERE user_id = %s AND book_id = %s", [user["id"], book_id])
        conn.execute("DELETE FROM activity WHERE user_id = %s AND book_id = %s AND kind = 'resena'",
                     [user["id"], book_id])
    return _fetch_entry(conn, user["id"], book_id)


# ---------------------------------------------------------------------------
# Quitar un libro de tu biblioteca
# ---------------------------------------------------------------------------
@router.delete("/books/{book_id}", status_code=204)
def remove_book(book_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """
    Borra tu relación con el libro (y tu reseña, ánimos, colecciones...
    por los ON DELETE CASCADE). El libro sigue en el catálogo `books`, por
    si otra persona lo tiene. Tus días de lectura (reading_log) se quedan,
    para que no se te rompa la racha.
    """
    conn.execute("DELETE FROM user_books WHERE user_id = %s AND book_id = %s", [user["id"], book_id])
    conn.execute("DELETE FROM activity WHERE user_id = %s AND book_id = %s", [user["id"], book_id])


# ---------------------------------------------------------------------------
# Tags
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
