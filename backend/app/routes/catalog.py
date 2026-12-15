"""
Rutas públicas del catálogo: el ranking con las notas de Readcrumbs, los
géneros, las etiquetas de ánimo y la ficha de cada libro.

Se pueden ver SIN cuenta (por eso usan `optional_user`): son lo que
Google puede indexar y lo primero que ve quien llega a Readcrumbs. Si hay
sesión, la ficha añade lo tuyo y lo de tus amigos.

Privacidad: aquí solo salen datos AGREGADOS (medias, recuentos,
porcentajes). Nunca qué nota puso una persona concreta, salvo tus amigos.
"""

from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import Connection

from .. import googlebooks
from ..common import CARD_COLUMNS, book_cards, require_book, sharing_friend_ids
from ..db import get_conn
from ..security import optional_user
from ..i18n import current_language, genre_name as i18n_genre, mood_name, t

router = APIRouter(prefix="/api", tags=["catálogo"])

Period = Literal["semana", "mes", "ano", "siempre"]

# Cuántos días mira atrás cada periodo. Son ventanas "móviles": "esta
# semana" son los últimos 7 días, no desde el lunes, para que el ranking
# no se quede vacío cada lunes por la mañana.
PERIOD_DAYS = {"semana": 7, "mes": 30, "ano": 365, "siempre": None}

# Cuántas notas "imaginarias" de valor medio añadimos a cada libro (ver
# _ranking). Cuanto más alto, más notas necesita un libro para subir.
PRIOR_VOTES = 3


@router.get("/genres")
def list_genres(conn: Connection = Depends(get_conn)):
    """Los géneros, con cuántos libros del catálogo tiene cada uno."""
    rows = conn.execute(
        """SELECT g.slug, g.name, count(b.id) AS books
           FROM genres g LEFT JOIN books b ON b.genre = g.slug
           GROUP BY g.slug ORDER BY g.position"""
    ).fetchall()
    return [{**r, "name": i18n_genre(r["slug"], r["name"])} for r in rows]


@router.get("/moods")
def list_moods(conn: Connection = Depends(get_conn)):
    """Las etiquetas de ánimo, con en cuántos libros distintos las ha puesto alguien."""
    rows = conn.execute(
        """SELECT m.slug, m.name, count(DISTINCT ubm.book_id) AS books
           FROM moods m LEFT JOIN user_book_moods ubm ON ubm.mood = m.slug
           GROUP BY m.slug ORDER BY m.position"""
    ).fetchall()
    return [{**r, "name": mood_name(r["slug"], r["name"])} for r in rows]


# ---------------------------------------------------------------------------
# Ranking
# ---------------------------------------------------------------------------
def _ranking(conn: Connection, since, until, genre: str | None, limit: int) -> list[dict]:
    """
    Ordena los libros por su "media bayesiana" de las notas puestas entre
    `since` y `until`.

    ¿Por qué no la media normal? Porque un libro con UNA sola nota de 5
    tendría media 5 y quedaría por encima de uno con cien notas y media
    4,8. La media bayesiana le suma a cada libro unas cuantas notas
    "imaginarias" iguales a la media general (PRIOR_VOTES), así que con
    pocas notas un libro se queda cerca de la media, y solo sube de verdad
    cuando muchas personas coinciden en que es bueno:

        puntuación = (notas · media_del_libro + 3 · media_general) / (notas + 3)

    Es lo mismo que hacen muchas webs de reseñas para sus "top".
    """
    return conn.execute(
        """WITH votes AS (                         -- 1. las notas del periodo
               SELECT ub.book_id, ub.rating
               FROM user_books ub JOIN books b ON b.id = ub.book_id
               WHERE ub.rating IS NOT NULL
                 AND (%(since)s::timestamptz IS NULL OR ub.rated_at >= %(since)s)
                 AND (%(until)s::timestamptz IS NULL OR ub.rated_at <  %(until)s)
                 AND (%(genre)s::text IS NULL OR b.genre = %(genre)s)
           ),
           overall AS (                            -- 2. la media general
               SELECT coalesce(avg(rating), 3.5) AS mean FROM votes
           )
           SELECT v.book_id,                       -- 3. puntuación de cada libro
                  count(*)                            AS votes,
                  round(avg(v.rating), 1)::float      AS average,
                  (count(*) * avg(v.rating) + %(prior)s * o.mean) / (count(*) + %(prior)s) AS score
           FROM votes v CROSS JOIN overall o
           GROUP BY v.book_id, o.mean
           ORDER BY score DESC, votes DESC, v.book_id
           LIMIT %(limit)s""",
        {"since": since, "until": until, "genre": genre, "prior": PRIOR_VOTES, "limit": limit},
    ).fetchall()
    # WITH ... AS (...) son "CTE": consultas con nombre que se usan después
    # como si fueran tablas. Ayudan a leer una consulta larga por pasos.


@router.get("/rankings")
def rankings(
    period: Period = "semana",
    genre: str | None = None,
    limit: int = Query(10, ge=1, le=50),
    conn: Connection = Depends(get_conn),
):
    """
    El ranking con las notas de Readcrumbs. De momento Inicio enseña lo
    más leído en Open Library (ver trending.py); esta ruta queda lista para
    cuando haya muchas cuentas. Ejemplos:
        /api/rankings?period=semana
        /api/rankings?period=siempre&genre=clasicos

    Además de la posición, compara con el periodo anterior (la semana
    pasada, el mes pasado...) para poner las flechitas de subida y bajada.
    """
    now = conn.execute("SELECT now() AS t").fetchone()["t"]
    days = PERIOD_DAYS[period]
    since = now - timedelta(days=days) if days else None
    rows = _ranking(conn, since, None, genre, limit)

    previous_positions = {}
    if days:
        before = _ranking(conn, since - timedelta(days=days), since, genre, 50)
        previous_positions = {r["book_id"]: i + 1 for i, r in enumerate(before)}

    ids = [r["book_id"] for r in rows]
    cards = book_cards(conn, ids)
    readers = _count_by_book(conn, ids, "SELECT book_id, count(*) AS n FROM user_books "
                                        "WHERE status = 'leyendo' AND book_id = ANY(%s) GROUP BY book_id")
    moods = _top_moods(conn, ids)

    result = []
    for position, row in enumerate(rows, start=1):
        before_pos = previous_positions.get(row["book_id"])
        if not days:
            trend = None                     # "siempre" no tiene periodo anterior
        elif before_pos is None:
            trend = "nuevo" if previous_positions else None
        else:
            trend = before_pos - position    # positivo = ha subido
        result.append({
            "position": position,
            "book": cards[row["book_id"]],
            "average": row["average"],
            "votes": row["votes"],
            "reading_now": readers.get(row["book_id"], 0),
            "trend": trend,
            "moods": moods.get(row["book_id"], []),
        })
    return {"period": period, "genre": genre, "items": result}


def _count_by_book(conn: Connection, ids: list[int], query: str) -> dict[int, int]:
    if not ids:
        return {}
    return {r["book_id"]: r["n"] for r in conn.execute(query, [ids]).fetchall()}


def _top_moods(conn: Connection, ids: list[int], per_book: int = 3) -> dict[int, list[dict]]:
    """
    Las etiquetas de ánimo más votadas de cada libro, con su porcentaje:
    de la gente que puso ánimos a ese libro, qué parte eligió cada una.
    """
    if not ids:
        return {}
    rows = conn.execute(
        """WITH voters AS (
               SELECT book_id, count(DISTINCT user_id) AS people
               FROM user_book_moods WHERE book_id = ANY(%s) GROUP BY book_id
           ),
           counted AS (
               SELECT ubm.book_id, m.slug, m.name, count(*) AS votes,
                      round(100.0 * count(*) / v.people) AS pct,
                      row_number() OVER (PARTITION BY ubm.book_id
                                         ORDER BY count(*) DESC, m.position) AS rank
               FROM user_book_moods ubm
               JOIN moods m  ON m.slug = ubm.mood
               JOIN voters v ON v.book_id = ubm.book_id
               GROUP BY ubm.book_id, m.slug, m.name, m.position, v.people
           )
           SELECT book_id, slug, name, pct::int AS pct FROM counted
           WHERE rank <= %s ORDER BY book_id, rank""",
        [ids, per_book],
    ).fetchall()
    # row_number() OVER (PARTITION BY ...) numera las filas DENTRO de cada
    # libro (1, 2, 3...). Es una "función de ventana": calcula algo sobre un
    # grupo de filas sin juntarlas en una sola como haría GROUP BY.
    result: dict[int, list[dict]] = {}
    for r in rows:
        result.setdefault(r["book_id"], []).append({"slug": r["slug"], "name": mood_name(r["slug"], r["name"]), "pct": r["pct"]})
    return result


@router.get("/moods/{slug}/books")
def books_for_mood(slug: str, limit: int = Query(12, ge=1, le=40), conn: Connection = Depends(get_conn)):
    """Libros con esa etiqueta de ánimo, los mejor valorados primero."""
    if not conn.execute("SELECT 1 FROM moods WHERE slug = %s", [slug]).fetchone():
        raise HTTPException(404, detail=t("Esa etiqueta no existe"))
    rows = conn.execute(
        f"""SELECT {CARD_COLUMNS}, count(DISTINCT ubm.user_id) AS votes,
                   (SELECT round(avg(rating), 1)::float FROM user_books WHERE book_id = bc.id) AS average
            FROM user_book_moods ubm JOIN book_cards bc ON bc.id = ubm.book_id
            WHERE ubm.mood = %s
            GROUP BY {CARD_COLUMNS}
            ORDER BY votes DESC, average DESC NULLS LAST
            LIMIT %s""",
        [slug, limit],
    ).fetchall()
    return rows


# ---------------------------------------------------------------------------
# Sinopsis en tu idioma
# ---------------------------------------------------------------------------
@router.get("/catalog/{book_id}/synopsis")
def book_synopsis(book_id: int, conn: Connection = Depends(get_conn)):
    """
    La sinopsis del libro en el idioma de la web, sacada de Google Books
    (ver googlebooks.py). {"text": null} si no hay: entonces la web usa la
    de Open Library, que suele estar en inglés.
    """
    book = require_book(conn, book_id)
    text = googlebooks.synopsis(conn, book, current_language())
    return {"text": text, "source": "Google Books" if text else None}


# ---------------------------------------------------------------------------
# Ficha de un libro
# ---------------------------------------------------------------------------
@router.get("/catalog/{book_id}")
def book_page(book_id: int, user: dict | None = Depends(optional_user), conn: Connection = Depends(get_conn)):
    """
    Todo lo que enseña el panel de un libro:
      - sus datos y lo que dice la gente (media, reparto de notas, ánimos,
        posición en su género) → para cualquiera;
      - tu nota, tus lecturas y cuántas citas has guardado → si es tuyo;
      - qué amigos lo tienen y sus reseñas → si hay sesión.
    """
    book = require_book(conn, book_id)

    stats = conn.execute(
        """SELECT count(rating) AS votes,
                  round(avg(rating), 1)::float AS average,
                  count(*) FILTER (WHERE status = 'leyendo') AS reading_now,
                  count(*) AS people
           FROM user_books WHERE book_id = %s""",
        [book_id],
    ).fetchone()
    # Reparto de notas en 5 grupos: un 4,5 cuenta como 5 (ceil = redondear hacia arriba).
    buckets = conn.execute(
        """SELECT ceil(rating)::int AS stars, count(*) AS n
           FROM user_books WHERE book_id = %s AND rating IS NOT NULL GROUP BY 1""",
        [book_id],
    ).fetchall()
    total = sum(b["n"] for b in buckets) or 1
    distribution = {str(s): 0 for s in range(1, 6)}
    for b in buckets:
        distribution[str(b["stars"])] = round(100 * b["n"] / total)

    genre_rank = None
    genre_name = None
    if book["genre"]:
        genre_name = i18n_genre(book["genre"], conn.execute("SELECT name FROM genres WHERE slug = %s", [book["genre"]]).fetchone()["name"])
        ranked = _ranking(conn, None, None, book["genre"], 500)
        for position, row in enumerate(ranked, start=1):
            if row["book_id"] == book_id:
                genre_rank = position
                break

    page = {
        "book": book,
        "genre_name": genre_name,
        "community": {**stats, "distribution": distribution, "genre_rank": genre_rank,
                      "moods": _top_moods(conn, [book_id], per_book=4).get(book_id, [])},
        "mine": None,
        "friends": [],
        "reviews": [],
    }
    if user is None:
        return page

    mine = conn.execute("SELECT * FROM library WHERE user_id = %s AND book_id = %s",
                        [user["id"], book_id]).fetchone()
    if mine:
        past = conn.execute(
            """SELECT started_at, finished_at, rating FROM past_readings
               WHERE user_id = %s AND book_id = %s ORDER BY finished_at DESC NULLS LAST""",
            [user["id"], book_id],
        ).fetchall()
        quotes = conn.execute(
            "SELECT count(*) AS n FROM journal_entries WHERE user_id = %s AND book_id = %s AND kind = 'cita'",
            [user["id"], book_id],
        ).fetchone()["n"]
        collections = conn.execute(
            "SELECT collection_id FROM collection_books WHERE user_id = %s AND book_id = %s",
            [user["id"], book_id],
        ).fetchall()
        page["mine"] = {**mine, "past_readings": past, "quotes": quotes,
                        "collections": [c["collection_id"] for c in collections]}

    friends = sharing_friend_ids(conn, user["id"])   # sin quien eligió "Solo yo"
    if friends:
        page["friends"] = conn.execute(
            """SELECT u.id, u.username, u.display_name, ub.status, ub.rating::float AS rating
               FROM user_books ub JOIN users u ON u.id = ub.user_id
               WHERE ub.book_id = %s AND ub.user_id = ANY(%s)
               ORDER BY ub.updated_at DESC""",
            [book_id, friends],
        ).fetchall()
        page["reviews"] = conn.execute(
            """SELECT u.id AS user_id, u.username, u.display_name, r.body, r.spoiler, r.updated_at, r.language,
                      ub.rating::float AS rating
               FROM reviews r
               JOIN users u ON u.id = r.user_id
               JOIN user_books ub ON ub.user_id = r.user_id AND ub.book_id = r.book_id
               WHERE r.book_id = %s AND r.user_id = ANY(%s)
               ORDER BY (r.language = %s) DESC, r.updated_at DESC LIMIT 20""",
            [book_id, friends, current_language()],
        ).fetchall()
    return page
