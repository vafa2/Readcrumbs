"""
Rutas de cifras: el resumen de la biblioteca (reto anual, páginas, nota
media, género favorito, racha) y "Tu año en migas", el resumen de un año.

Casi todo son consultas con funciones de agregación (count, sum, avg) y
GROUP BY: la parte de SQL que más se usa para sacar estadísticas.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from psycopg import Connection

from ..common import book_cards, longest_streak, reading_days, streak_length, today_for
from ..db import get_conn
from ..schemas import GoalIn
from ..security import current_user
from ..i18n import current_language, genre_name, mood_name, t

router = APIRouter(prefix="/api", tags=["cifras"])


@router.get("/summary")
def summary(user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """Lo que enseña la columna de la derecha de la biblioteca."""
    today = today_for(conn, user)
    year = today.year
    params = {"u": user["id"], "y": year}

    counts = conn.execute(
        "SELECT status, count(*) AS n FROM user_books WHERE user_id = %(u)s GROUP BY status", params
    ).fetchall()
    # FILTER (WHERE ...) aplica la agregación solo a las filas que cumplen la condición.
    totals = conn.execute(
        """SELECT round(avg(ub.rating), 1)::float AS avg_rating,
                  count(*) FILTER (WHERE ub.status = 'leido'
                                   AND date_part('year', ub.finished_at) = %(y)s) AS read_this_year
           FROM user_books ub WHERE ub.user_id = %(u)s""",
        params,
    ).fetchone()
    # Páginas de este año: las que apuntaste día a día, más las de los
    # libros que marcaste como leídos sin ir apuntando páginas.
    pages = conn.execute(
        """SELECT coalesce((SELECT sum(pages) FROM reading_log
                            WHERE user_id = %(u)s AND date_part('year', day) = %(y)s), 0)
                + coalesce((SELECT sum(b.pages) FROM user_books ub JOIN books b ON b.id = ub.book_id
                            WHERE ub.user_id = %(u)s AND ub.status = 'leido'
                              AND date_part('year', ub.finished_at) = %(y)s
                              AND NOT EXISTS (SELECT 1 FROM reading_log rl
                                              WHERE rl.user_id = ub.user_id AND rl.book_id = ub.book_id)), 0)
                AS pages""",
        params,
    ).fetchone()["pages"]
    favourite = _favourite_genre(conn, user["id"])
    goal = conn.execute("SELECT goal FROM reading_goals WHERE user_id = %(u)s AND year = %(y)s", params).fetchone()

    # ¿Vas por delante o por detrás? Lo que "tocaría" haber leído a estas
    # alturas del año es la parte proporcional del reto.
    ahead = None
    if goal:
        day_of_year = today.timetuple().tm_yday
        days_in_year = 366 if date(year, 12, 31).timetuple().tm_yday == 366 else 365
        ahead = totals["read_this_year"] - round(goal["goal"] * day_of_year / days_in_year)

    return {
        "year": year,
        "goal": goal["goal"] if goal else None,
        "read_this_year": totals["read_this_year"],
        "ahead": ahead,
        "days_left": (date(year, 12, 31) - today).days,
        "pages_this_year": pages,
        "avg_rating": totals["avg_rating"],
        "favourite_genre": favourite,
        "streak": streak_length(reading_days(conn, user["id"]), today),
        "by_status": {r["status"]: r["n"] for r in counts},
        "total": sum(r["n"] for r in counts),
    }


def _favourite_genre(conn: Connection, user_id: int) -> str | None:
    """El género del que más libros has leído (y, si empatan, el mejor valorado)."""
    row = conn.execute(
        """SELECT g.slug, g.name FROM user_books ub
           JOIN books b ON b.id = ub.book_id JOIN genres g ON g.slug = b.genre
           WHERE ub.user_id = %s AND ub.status = 'leido'
           GROUP BY g.slug, g.name ORDER BY count(*) DESC, avg(ub.rating) DESC NULLS LAST LIMIT 1""",
        [user_id],
    ).fetchone()
    return genre_name(row["slug"], row["name"]) if row else None


@router.put("/goal")
def set_goal(data: GoalIn, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """Pone (o cambia) tu reto de un año."""
    conn.execute(
        """INSERT INTO reading_goals (user_id, year, goal) VALUES (%s, %s, %s)
           ON CONFLICT (user_id, year) DO UPDATE SET goal = EXCLUDED.goal""",
        [user["id"], data.year, data.goal],
    )
    return {"year": data.year, "goal": data.goal}


@router.get("/year/{year}")
def year_in_crumbs(year: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """"Tu año en migas": todo lo que leíste en un año, resumido."""
    if not 2000 <= year <= 2100:
        raise HTTPException(422, detail=t("Año no válido"))
    params = {"u": user["id"], "y": year}
    finished = conn.execute(
        """SELECT ub.book_id, ub.rating::float AS rating, ub.finished_at, ub.started_at, b.pages, b.genre
           FROM user_books ub JOIN books b ON b.id = ub.book_id
           WHERE ub.user_id = %(u)s AND ub.status = 'leido' AND date_part('year', ub.finished_at) = %(y)s
           UNION ALL
           SELECT p.book_id, p.rating::float, p.finished_at, p.started_at, b.pages, b.genre
           FROM past_readings p JOIN books b ON b.id = p.book_id
           WHERE p.user_id = %(u)s AND date_part('year', p.finished_at) = %(y)s
           ORDER BY finished_at""",
        params,
    ).fetchall()
    cards = book_cards(conn, [f["book_id"] for f in finished])

    by_month = [0] * 12
    for f in finished:
        by_month[f["finished_at"].month - 1] += 1
    rated = sorted((f for f in finished if f["rating"]), key=lambda f: -f["rating"])
    with_pages = [f for f in finished if f["pages"]]
    days = {d for d in reading_days(conn, user["id"]) if d.year == year}
    logged = conn.execute(
        """SELECT coalesce(sum(pages), 0) AS pages, coalesce(sum(minutes), 0) AS minutes
           FROM reading_log WHERE user_id = %(u)s AND date_part('year', day) = %(y)s""",
        params,
    ).fetchone()
    moods = conn.execute(
        """SELECT m.slug, m.name, count(*) AS n FROM user_book_moods ubm
           JOIN moods m ON m.slug = ubm.mood JOIN user_books ub USING (user_id, book_id)
           WHERE ubm.user_id = %(u)s AND date_part('year', ub.finished_at) = %(y)s
           GROUP BY m.slug, m.name ORDER BY n DESC LIMIT 3""",
        params,
    ).fetchall()
    genres = conn.execute(
        """SELECT g.slug, g.name, count(*) AS n FROM user_books ub
           JOIN books b ON b.id = ub.book_id JOIN genres g ON g.slug = b.genre
           WHERE ub.user_id = %(u)s AND ub.status = 'leido' AND date_part('year', ub.finished_at) = %(y)s
           GROUP BY g.slug, g.name ORDER BY n DESC LIMIT 3""",
        params,
    ).fetchall()
    quotes = conn.execute(
        """SELECT count(*) AS n FROM journal_entries
           WHERE user_id = %(u)s AND kind = 'cita' AND date_part('year', day) = %(y)s""",
        params,
    ).fetchone()["n"]

    moods = [{**m, "name": mood_name(m["slug"], m["name"])} for m in moods]
    genres = [{**g, "name": genre_name(g["slug"], g["name"])} for g in genres]
    months = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
              "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    if current_language() == "en":
        months = ["January", "February", "March", "April", "May", "June", "July",
                  "August", "September", "October", "November", "December"]
    best_month = max(range(12), key=lambda i: by_month[i]) if finished else None
    return {
        "year": year,
        "books": [{**cards[f["book_id"]], "rating": f["rating"]} for f in finished],
        "count": len(finished),
        "pages": sum(f["pages"] or 0 for f in finished),
        "logged_pages": logged["pages"],
        "minutes": logged["minutes"],
        "avg_rating": round(sum(f["rating"] for f in rated) / len(rated), 1) if rated else None,
        "favourites": [{**cards[f["book_id"]], "rating": f["rating"]} for f in rated[:3]],
        "longest": cards[max(with_pages, key=lambda f: f["pages"])["book_id"]] if with_pages else None,
        "shortest": cards[min(with_pages, key=lambda f: f["pages"])["book_id"]] if with_pages else None,
        "by_month": by_month,
        "best_month": months[best_month] if best_month is not None and by_month[best_month] else None,
        "days_read": len(days),
        "longest_streak": longest_streak(days),
        "top_moods": moods,
        "top_genres": genres,
        "quotes": quotes,
    }
