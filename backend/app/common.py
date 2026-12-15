"""
Piezas que comparten varias rutas: fechas, actividad, amigos, afinidad y
rachas.

Están aquí, y no en cada fichero de routes/, para no repetir la misma
consulta en cinco sitios: si un día cambia cómo se calcula una racha, se
cambia solo aquí.
"""

from datetime import date, timedelta

from fastapi import HTTPException
from psycopg import Connection

from .i18n import t


# ---------------------------------------------------------------------------
# Fechas
# ---------------------------------------------------------------------------
def today_for(conn: Connection, user: dict) -> date:
    """
    El día de HOY para esta persona, en su zona horaria.

    El servidor vive en UTC (la hora universal). A las 00:30 en Madrid en
    UTC todavía es el día anterior, así que si usáramos date.today() una
    lectura de medianoche contaría para el día que no es. Postgres sabe
    convertir horas entre zonas: `now() AT TIME ZONE 'Europe/Madrid'`.
    """
    return conn.execute(
        "SELECT (now() AT TIME ZONE %s)::date AS hoy", [user.get("time_zone") or "UTC"]
    ).fetchone()["hoy"]


def valid_time_zone(conn: Connection, name: str | None) -> str | None:
    """Devuelve la zona si Postgres la conoce (pg_timezone_names) o None si no."""
    if not name:
        return None
    row = conn.execute("SELECT 1 FROM pg_timezone_names WHERE name = %s", [name]).fetchone()
    return name if row else None


# ---------------------------------------------------------------------------
# Tarjetas de libro
# ---------------------------------------------------------------------------
# Las columnas que el frontend necesita para pintar un libro en cualquier
# sitio (portada, título, autores...). Salen de la vista book_cards.
CARD_COLUMNS = "bc.id, bc.title, bc.authors, bc.cover_url, bc.pages, bc.published_year, bc.genre, bc.ol_key, bc.title_en"


def book_cards(conn: Connection, ids: list[int]) -> dict[int, dict]:
    """Trae de una vez las tarjetas de varios libros: {id: tarjeta}."""
    if not ids:
        return {}
    rows = conn.execute(
        f"SELECT {CARD_COLUMNS} FROM book_cards bc WHERE bc.id = ANY(%s)", [list(set(ids))]
    ).fetchall()
    # `= ANY(%s)` con una lista de Python equivale a "id IN (1, 2, 3)".
    return {r["id"]: r for r in rows}


def require_book(conn: Connection, book_id: int) -> dict:
    row = conn.execute(f"SELECT {CARD_COLUMNS} FROM book_cards bc WHERE bc.id = %s", [book_id]).fetchone()
    if row is None:
        raise HTTPException(404, detail=t("Ese libro no existe"))
    return row


# ---------------------------------------------------------------------------
# Actividad (lo que ven tus amigos)
# ---------------------------------------------------------------------------
def record_activity(
    conn: Connection,
    user_id: int,
    kind: str,
    book_id: int | None = None,
    rating: float | None = None,
    detail: str | None = None,
) -> None:
    """
    Apunta un suceso en la tabla activity.

    Si ya había uno igual de la misma persona y libro en las últimas 12
    horas (por ejemplo, marcas "Leyendo", te arrepientes y vuelves a
    marcarlo), se sustituye en vez de llenar la actividad de repeticiones.
    """
    conn.execute(
        """DELETE FROM activity
           WHERE user_id = %s AND kind = %s AND book_id IS NOT DISTINCT FROM %s
             AND created_at > now() - interval '12 hours'""",
        [user_id, kind, book_id],
    )
    # IS NOT DISTINCT FROM es como "=", pero considera iguales dos NULL.
    conn.execute(
        "INSERT INTO activity (user_id, book_id, kind, rating, detail) VALUES (%s, %s, %s, %s, %s)",
        [user_id, book_id, kind, rating, detail],
    )


# ---------------------------------------------------------------------------
# Amigos
# ---------------------------------------------------------------------------
def friend_ids(conn: Connection, user_id: int) -> list[int]:
    rows = conn.execute("SELECT friend_id FROM friends WHERE user_id = %s", [user_id]).fetchall()
    return [r["friend_id"] for r in rows]


def sharing_friend_ids(conn: Connection, user_id: int) -> list[int]:
    """
    Tus amigos que comparten su biblioteca contigo. Quien elige en Ajustes
    "Solo yo" sigue siendo tu amigo, pero no ves sus libros, notas ni reseñas.
    """
    rows = conn.execute(
        """SELECT f.friend_id FROM friends f JOIN users u ON u.id = f.friend_id
           WHERE f.user_id = %s AND u.library_visibility = 'amigos'""",
        [user_id],
    ).fetchall()
    return [r["friend_id"] for r in rows]


def reading_visible_ids(conn: Connection, user_id: int) -> list[int]:
    """Tus amigos que, además, enseñan lo que están leyendo ahora."""
    rows = conn.execute(
        """SELECT f.friend_id FROM friends f JOIN users u ON u.id = f.friend_id
           WHERE f.user_id = %s AND u.library_visibility = 'amigos' AND u.show_reading""",
        [user_id],
    ).fetchall()
    return [r["friend_id"] for r in rows]


def are_friends(conn: Connection, a: int, b: int) -> bool:
    return conn.execute(
        "SELECT 1 FROM friends WHERE user_id = %s AND friend_id = %s", [a, b]
    ).fetchone() is not None


def public_user(row: dict, prefix: str = "") -> dict:
    """Solo lo que se enseña de otra persona: nunca su email."""
    return {
        "id": row[f"{prefix}id"],
        "username": row[f"{prefix}username"],
        "display_name": row[f"{prefix}display_name"],
    }


def affinities(conn: Connection, user_id: int) -> dict[int, dict]:
    """
    Afinidad con el resto de personas: cuánto se parecen vuestras notas.

    Para cada persona con la que compartes libros puntuados calculamos la
    diferencia media entre vuestras notas. Si siempre ponéis lo mismo, la
    diferencia es 0 y la afinidad 100 %; si os separan 4 puntos, 0 %.

    Con solo uno o dos libros en común el número no es fiable, así que lo
    "encogemos" hacia el 50 % (lo que diríamos sin saber nada): cuantos
    más libros en común, más se fía de la cuenta. Es la misma idea que la
    media bayesiana del ranking (ver routes/catalog.py).

    Devuelve {id_de_la_otra_persona: {"affinity": 0-100, "common": n}}.
    """
    rows = conn.execute(
        """SELECT o.user_id, count(*) AS common, avg(abs(o.rating - m.rating))::float AS diff
           FROM user_books m
           JOIN user_books o ON o.book_id = m.book_id AND o.user_id <> m.user_id
           WHERE m.user_id = %s AND m.rating IS NOT NULL AND o.rating IS NOT NULL
           GROUP BY o.user_id""",
        [user_id],
    ).fetchall()
    result = {}
    for r in rows:
        raw = max(0.0, 100 - 25 * r["diff"])
        weight = r["common"] / (r["common"] + 2)
        result[r["user_id"]] = {
            "affinity": round(50 + (raw - 50) * weight),
            "common": r["common"],
        }
    return result


# ---------------------------------------------------------------------------
# Rachas
# ---------------------------------------------------------------------------
def reading_days(conn: Connection, user_id: int, since: date | None = None) -> set[date]:
    """Los días (sin repetir) en los que esta persona apuntó alguna lectura."""
    rows = conn.execute(
        """SELECT DISTINCT day FROM reading_log
           WHERE user_id = %s AND (%s::date IS NULL OR day >= %s::date)""",
        [user_id, since, since],
    ).fetchall()
    return {r["day"] for r in rows}


def streak_length(days: set[date], today: date) -> int:
    """
    Cuántos días seguidos hay en `days` contando hacia atrás desde hoy.

    Si hoy todavía no has leído, la racha no se rompe: se cuenta desde
    ayer (tienes hasta medianoche para mantenerla).
    """
    day = today if today in days else today - timedelta(days=1)
    count = 0
    while day in days:
        count += 1
        day -= timedelta(days=1)
    return count


def longest_streak(days: set[date]) -> int:
    """La racha más larga dentro de un conjunto de días."""
    best = 0
    for day in days:
        if day - timedelta(days=1) in days:
            continue  # no es el principio de una racha
        length = 1
        while day + timedelta(days=length) in days:
            length += 1
        best = max(best, length)
    return best


def pair_streak(conn: Connection, streak: dict, me: int, today: date) -> dict:
    """
    Calcula una racha entre dos amigos: los días en que leísteis LOS DOS
    (la intersección de los dos conjuntos de días, `&` en Python).
    También prepara la semana (los últimos 7 días) para pintarla en migas.
    """
    other = streak["user_b"] if streak["user_a"] == me else streak["user_a"]
    since = streak["started_on"]
    mine = reading_days(conn, me, since)
    theirs = reading_days(conn, other, since)
    both = mine & theirs
    week = []
    for back in range(6, -1, -1):
        day = today - timedelta(days=back)
        week.append({
            "day": day,
            "both": day in both,
            "me": day in mine,
            "them": day in theirs,
            "today": back == 0,
        })
    return {
        "id": streak["id"],
        "friend_id": other,
        "book_id": streak["book_id"],
        "started_on": since,
        "created_by": streak["created_by"],
        "days": streak_length(both, today),
        "me_today": today in mine,
        "them_today": today in theirs,
        "last_both": max(both) if both else None,
        "week": week,
    }
