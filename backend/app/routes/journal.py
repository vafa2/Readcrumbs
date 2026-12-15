"""
Rutas del diario: cada día, lo que leíste, las notas que escribiste y las
citas que guardaste. También el calendario de "días que has leído".

El diario no tiene una tabla propia que lo guarde todo: se MONTA juntando
varias tablas (reading_log, journal_entries y las fechas de user_books y
past_readings). Así no hay que apuntar nada dos veces.
"""

import calendar
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import Connection

from ..common import book_cards, reading_days, streak_length, today_for
from ..db import get_conn
from ..schemas import JournalIn
from ..security import current_user
from ..i18n import t

router = APIRouter(prefix="/api/journal", tags=["diario"])

# Si no apuntas cuánto rato has leído, lo estimamos con este ritmo.
DEFAULT_PAGES_PER_HOUR = 40


@router.get("")
def month(
    month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"),
    user: dict = Depends(current_user),
    conn: Connection = Depends(get_conn),
):
    """
    El diario de un mes: /api/journal?month=2026-12 (si no se dice, el actual).
    Devuelve los días con algo apuntado (del más reciente al más antiguo),
    el calendario y las cifras del mes.
    """
    today = today_for(conn, user)
    if month:
        year, mon = (int(x) for x in month.split("-"))
        if not 1 <= mon <= 12:
            raise HTTPException(422, detail=t("Mes no válido"))
    else:
        year, mon = today.year, today.month
    first = date(year, mon, 1)
    last = date(year, mon, calendar.monthrange(year, mon)[1])   # monthrange → (día de la semana del 1, nº de días)
    params = {"u": user["id"], "first": first, "last": last}

    logs = conn.execute(
        """SELECT book_id, day, pages, from_page, to_page, minutes FROM reading_log
           WHERE user_id = %(u)s AND day BETWEEN %(first)s AND %(last)s""",
        params,
    ).fetchall()
    entries = conn.execute(
        """SELECT id, book_id, kind, body, page, day, created_at FROM journal_entries
           WHERE user_id = %(u)s AND day BETWEEN %(first)s AND %(last)s ORDER BY created_at""",
        params,
    ).fetchall()
    # Libros que terminaste o empezaste este mes (la lectura actual y las anteriores).
    finished = conn.execute(
        """SELECT book_id, started_at, finished_at, rating::float AS rating, false AS past,
                  (SELECT count(*) FROM past_readings p WHERE p.user_id = ub.user_id
                     AND p.book_id = ub.book_id AND p.finished_at < ub.finished_at) AS reading_number,
                  (SELECT body FROM reviews r WHERE r.user_id = ub.user_id AND r.book_id = ub.book_id) AS review
           FROM user_books ub
           WHERE user_id = %(u)s AND status = 'leido' AND finished_at BETWEEN %(first)s AND %(last)s
           UNION ALL
           SELECT book_id, started_at, finished_at, rating::float, true,
                  (SELECT count(*) FROM past_readings q WHERE q.user_id = p.user_id
                     AND q.book_id = p.book_id AND q.finished_at < p.finished_at), NULL
           FROM past_readings p
           WHERE user_id = %(u)s AND finished_at BETWEEN %(first)s AND %(last)s""",
        params,
    ).fetchall()
    started = conn.execute(
        """SELECT book_id, started_at FROM user_books
           WHERE user_id = %(u)s AND started_at BETWEEN %(first)s AND %(last)s
             AND (finished_at IS NULL OR finished_at <> started_at)""",
        params,
    ).fetchall()

    cards = book_cards(conn, [r["book_id"] for r in [*logs, *entries, *finished, *started] if r["book_id"]])

    # Juntamos todo por día en un diccionario {fecha: [cosas de ese día]}.
    days: dict[date, list[dict]] = {}

    def add(day, item):
        days.setdefault(day, []).append(item)

    for f in finished:
        add(f["finished_at"], {
            "type": "finished", "book": cards[f["book_id"]], "rating": f["rating"],
            "reading_number": f["reading_number"] + 1,
            "days": (f["finished_at"] - f["started_at"]).days + 1 if f["started_at"] else None,
            "review": f["review"],
        })
    for log in logs:
        notes = [e for e in entries
                 if e["kind"] == "nota" and e["book_id"] == log["book_id"] and e["day"] == log["day"]]
        add(log["day"], {
            "type": "reading", "book": cards[log["book_id"]], "pages": log["pages"],
            "from_page": log["from_page"], "to_page": log["to_page"], "minutes": log["minutes"],
            "notes": [{"id": n["id"], "body": n["body"], "page": n["page"]} for n in notes],
        })
    used_notes = {n["id"] for items in days.values() for i in items for n in i.get("notes", [])}
    for e in entries:
        if e["id"] in used_notes:
            continue
        add(e["day"], {
            "type": "quote" if e["kind"] == "cita" else "note", "id": e["id"],
            "book": cards.get(e["book_id"]), "body": e["body"], "page": e["page"],
        })
    for s in started:
        add(s["started_at"], {"type": "started", "book": cards[s["book_id"]]})

    # Cifras del mes. Las horas: lo que apuntaste, o una estimación por páginas.
    pages = sum(l["pages"] for l in logs)
    minutes = sum(l["minutes"] or round(l["pages"] * 60 / DEFAULT_PAGES_PER_HOUR) for l in logs)
    all_days = reading_days(conn, user["id"])
    month_days = sorted(d.day for d in all_days if first <= d <= last)
    quotes_total = conn.execute(
        "SELECT count(*) AS n FROM journal_entries WHERE user_id = %s AND kind = 'cita'", [user["id"]]
    ).fetchone()["n"]

    return {
        "month": f"{year:04d}-{mon:02d}",
        "today": today,
        "days": [{"day": d, "items": days[d]} for d in sorted(days, reverse=True)],
        "calendar": {
            "first_weekday": first.weekday(),      # 0 = lunes
            "days_in_month": last.day,
            "read_days": month_days,
        },
        "stats": {
            "pages": pages,
            "minutes": minutes,
            "finished": sum(1 for f in finished),
            "quotes_total": quotes_total,
            "streak": streak_length(all_days, today),
        },
    }


@router.post("", status_code=201)
def add_entry(entry: JournalIn, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """Guarda una nota o una cita. Si es de un libro, tiene que estar en tu biblioteca."""
    if entry.book_id is not None:
        mine = conn.execute("SELECT 1 FROM user_books WHERE user_id = %s AND book_id = %s",
                            [user["id"], entry.book_id]).fetchone()
        if not mine:
            raise HTTPException(404, detail=t("Ese libro no está en tu biblioteca"))
    today = today_for(conn, user)
    day = entry.day or today
    if day > today:
        raise HTTPException(422, detail=t("No puedes escribir en el diario de un día que aún no ha llegado"))
    return conn.execute(
        """INSERT INTO journal_entries (user_id, book_id, kind, body, page, day)
           VALUES (%s, %s, %s, %s, %s, %s) RETURNING id, book_id, kind, body, page, day""",
        [user["id"], entry.book_id, entry.kind, entry.body.strip(), entry.page, day],
    ).fetchone()


@router.delete("/{entry_id}", status_code=204)
def delete_entry(entry_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    conn.execute("DELETE FROM journal_entries WHERE id = %s AND user_id = %s", [entry_id, user["id"]])


@router.get("/quotes")
def quotes(book_id: int | None = None, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """Todas tus citas guardadas (o las de un libro)."""
    rows = conn.execute(
        """SELECT id, book_id, body, page, day FROM journal_entries
           WHERE user_id = %s AND kind = 'cita' AND (%s::int IS NULL OR book_id = %s)
           ORDER BY day DESC, id DESC""",
        [user["id"], book_id, book_id],
    ).fetchall()
    cards = book_cards(conn, [r["book_id"] for r in rows if r["book_id"]])
    return [{**r, "book": cards.get(r["book_id"])} for r in rows]
