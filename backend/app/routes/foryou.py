"""
Rutas de "Para ti": las recomendaciones.

Quien decide qué libros enseñarte es el motor de recomendaciones
(recommender.py): compara los temas, autores y series de los libros de tu
biblioteca con los de cada candidato, y le suma lo que opinan las
personas de Readcrumbs con gustos parecidos a los tuyos. Aquí solo se
junta todo lo que pinta la pestaña Para ti.
"""

from fastapi import APIRouter, Depends, HTTPException
from psycopg import Connection

from .. import recommender
from ..common import CARD_COLUMNS, book_cards, sharing_friend_ids, today_for
from ..db import get_conn
from ..security import current_user
from ..i18n import genre_name, mood_name, t

router = APIRouter(prefix="/api", tags=["para ti"])

SHORT_BOOK_PAGES = recommender.SHORT_BOOK_PAGES   # a partir de aquí ya no es "un libro corto"


def _my_moods(conn: Connection, user_id: int) -> list[str]:
    """Los ánimos que más pones a los libros que te gustan (para elegir el primero de "¿Qué te apetece hoy?")."""
    return [r["mood"] for r in conn.execute(
        """SELECT ubm.mood, count(*) AS n FROM user_book_moods ubm
           JOIN user_books ub USING (user_id, book_id)
           WHERE ubm.user_id = %s AND (ub.rating >= 4 OR ub.rating IS NULL)
           GROUP BY ubm.mood ORDER BY n DESC LIMIT 3""",
        [user_id],
    ).fetchall()]


def _more(picks: list[dict], skip: set) -> list[dict]:
    """
    "También te pueden gustar": hasta 10, como mucho 2 del mismo autor, y
    sin los que apenas encajan contigo (menos de un 55 %) si hay otros.
    """
    per_author: dict[str, int] = {}
    chosen = []
    for item in picks:
        if item["book"]["id"] in skip:
            continue
        authors = [f for f in item["_vector"] if f.startswith("autor:")]
        if any(per_author.get(a, 0) >= 2 for a in authors):
            continue
        for a in authors:
            per_author[a] = per_author.get(a, 0) + 1
        chosen.append(item)
    good = [i for i in chosen if i["affinity"] >= 55]
    return [recommender.public(i) for i in (good if len(good) >= 4 else chosen)[:10]]


@router.get("/for-you")
def for_you(user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """Todo lo de la pestaña Para ti."""
    me = user["id"]
    today = today_for(conn, user)
    engine = recommender.for_you(conn, me)
    picks = engine["picks"]

    # La apuesta del día cambia cada día, pero no al recargar: elegimos
    # entre las 3 mejores según el número de día del año.
    pick = None
    if picks:
        top = picks[:3]
        chosen = top[today.toordinal() % len(top)]
        pick = {**recommender.public(chosen), "reasons": recommender.reasons(conn, chosen, engine["profile"])}
    pick_id = pick["book"]["id"] if pick else None
    by_author = [item for item in engine["by_author"] if item["book"]["id"] != pick_id]
    in_rows = {pick_id} | {item["book"]["id"] for item in by_author}

    recs = conn.execute(
        """SELECT r.id, r.message, r.created_at, r.book_id, u.id AS user_id, u.username, u.display_name
           FROM recommendations r JOIN users u ON u.id = r.from_user
           WHERE r.to_user = %s AND NOT r.dismissed
             AND NOT EXISTS (SELECT 1 FROM user_books m WHERE m.user_id = r.to_user AND m.book_id = r.book_id)
           ORDER BY r.created_at DESC LIMIT 6""",
        [me],
    ).fetchall()
    # Amigos que quieren leer un libro que tú también tienes pendiente:
    # buena excusa para "leerlo juntos".
    together = conn.execute(
        """SELECT DISTINCT ON (ub.book_id) ub.book_id, u.id AS user_id, u.username, u.display_name
           FROM user_books ub JOIN users u ON u.id = ub.user_id
           WHERE ub.user_id = ANY(%s) AND ub.status = 'quiero_leer'
             AND EXISTS (SELECT 1 FROM user_books m WHERE m.user_id = %s AND m.book_id = ub.book_id
                         AND m.status = 'quiero_leer')
           ORDER BY ub.book_id, ub.updated_at DESC LIMIT 3""",
        [sharing_friend_ids(conn, me), me],
    ).fetchall()
    cards = book_cards(conn, [r["book_id"] for r in [*recs, *together]])

    # Para cerrar el reto: primero tus pendientes cortos, luego sugerencias cortas.
    goal = conn.execute("SELECT goal FROM reading_goals WHERE user_id = %s AND year = %s",
                        [me, today.year]).fetchone()
    read_year = conn.execute(
        """SELECT count(*) AS n FROM user_books WHERE user_id = %s AND status = 'leido'
           AND date_part('year', finished_at) = %s""",
        [me, today.year],
    ).fetchone()["n"]
    short_mine = conn.execute(
        f"""SELECT {CARD_COLUMNS} FROM user_books ub JOIN book_cards bc ON bc.id = ub.book_id
            WHERE ub.user_id = %s AND ub.status = 'quiero_leer' AND bc.pages <= %s
            ORDER BY bc.pages LIMIT 8""",
        [me, SHORT_BOOK_PAGES],
    ).fetchall()
    short_new = [recommender.public(p) for p in picks if p["book"]["pages"] and p["book"]["pages"] <= SHORT_BOOK_PAGES]

    preparing = engine["preparing"]
    return {
        "pick": pick,
        "more": _more(picks, in_rows),
        "recommendations": [{
            "id": r["id"], "message": r["message"], "book": cards[r["book_id"]],
            "user": {"id": r["user_id"], "username": r["username"], "display_name": r["display_name"]},
        } for r in recs],
        "together": [{"book": cards[t["book_id"]],
                      "user": {"id": t["user_id"], "username": t["username"], "display_name": t["display_name"]}}
                     for t in together],
        "challenge": {
            "goal": goal["goal"] if goal else None,
            "read": read_year,
            "missing": max(0, goal["goal"] - read_year) if goal else None,
            "days_left": (today.replace(month=12, day=31) - today).days,
            "mine": [{"book": b, "mine": True} for b in short_mine],
            "suggested": short_new[:8],
        },
        "favourite_authors": engine["favourite_authors"],
        "by_author": by_author,
        "my_moods": _my_moods(conn, me),
        # Si aún estamos buscando los temas de tus libros o las búsquedas a
        # tu medida, la página vuelve a preguntar en unos segundos.
        "preparing": preparing,
        "note": t("Estamos mirando de qué van los libros de tu biblioteca para afinar tus recomendaciones. "
                  "Tarda unos segundos.") if preparing and not pick else None,
    }


@router.get("/for-you/mood/{slug}")
def for_mood(slug: str, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """
    "¿Qué te apetece hoy?". Libros de ese ánimo que no tienes, de más a
    menos afinidad contigo. Un libro es "de ese ánimo" si alguien de
    Readcrumbs le puso la etiqueta o si tiene temas que encajan (ver
    recommender.MOOD_SUBJECTS). "corto" no es un ánimo: son libros de
    pocas páginas.
    """
    if slug == "corto":
        return recommender.for_mood(conn, user["id"], None, short=True)
    if not conn.execute("SELECT 1 FROM moods WHERE slug = %s", [slug]).fetchone():
        raise HTTPException(404, detail=t("Esa etiqueta no existe"))
    return recommender.for_mood(conn, user["id"], slug, short=False)


@router.get("/because-you-liked")
def because_you_liked(user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """
    "Porque te gustó X" (en Inicio). X es el último libro al que le diste
    un 4 o más. El motor busca los libros que más se le parecen (por sus
    temas, su autor y su serie). Si aún no sabemos de qué va X, tiramos de
    la idea más clásica de los recomendadores: qué otros libros les
    gustaron a quienes también les gustó X.
    """
    me = user["id"]
    seed = conn.execute(
        """SELECT ub.book_id, b.title, b.title_en, b.genre FROM user_books ub JOIN books b ON b.id = ub.book_id
           WHERE ub.user_id = %s AND ub.rating >= 4 ORDER BY ub.rated_at DESC NULLS LAST LIMIT 1""",
        [me],
    ).fetchone()
    if seed is None:
        return {"seed": None, "items": []}

    genre_names = {g["slug"]: genre_name(g["slug"], g["name"]) for g in conn.execute("SELECT slug, name FROM genres").fetchall()}
    similar = recommender.similar_to(conn, me, seed["book_id"])
    if len(similar) >= 4:
        seed_vector = recommender.book_vector(conn, seed["book_id"])
        items = []
        for item in similar:
            # Una etiqueta corta: el tema que más comparten con X, o el género.
            label = recommender.shared_topic(seed_vector, item["_vector"])
            label = label or genre_names.get(item["book"]["genre"]) or t("Bien valorado")
            items.append({"book": item["book"], "label": label})
        return {"seed": {"id": seed["book_id"], "title": seed["title"], "title_en": seed["title_en"]}, "items": items}

    rows = conn.execute(
        """WITH fans AS (                       -- quienes le dieron 4 o más a X
               SELECT user_id FROM user_books WHERE book_id = %(seed)s AND rating >= 4 AND user_id <> %(me)s
           )
           SELECT ub.book_id, count(*) AS fans, avg(ub.rating)::float AS average
           FROM user_books ub JOIN fans f ON f.user_id = ub.user_id
           WHERE ub.rating >= 4 AND ub.book_id <> %(seed)s
             AND NOT EXISTS (SELECT 1 FROM user_books m WHERE m.user_id = %(me)s AND m.book_id = ub.book_id)
             AND NOT EXISTS (SELECT 1 FROM dismissed_books d WHERE d.user_id = %(me)s AND d.book_id = ub.book_id)
           GROUP BY ub.book_id ORDER BY fans DESC, average DESC LIMIT 10""",
        {"seed": seed["book_id"], "me": me},
    ).fetchall()
    ids = [r["book_id"] for r in rows]
    if len(ids) < 4 and seed["genre"]:
        # Pocos datos todavía: completamos con lo mejor valorado del mismo género.
        more = conn.execute(
            """SELECT ub.book_id FROM user_books ub JOIN books b ON b.id = ub.book_id
               WHERE b.genre = %(g)s AND ub.rating IS NOT NULL AND ub.book_id <> %(seed)s
                 AND NOT (ub.book_id = ANY(%(ids)s))
                 AND NOT EXISTS (SELECT 1 FROM user_books m WHERE m.user_id = %(me)s AND m.book_id = ub.book_id)
               GROUP BY ub.book_id ORDER BY avg(ub.rating) DESC, count(*) DESC LIMIT %(n)s""",
            {"g": seed["genre"], "seed": seed["book_id"], "ids": ids, "me": me, "n": 10 - len(ids)},
        ).fetchall()
        ids += [m["book_id"] for m in more]
    cards = book_cards(conn, ids)
    # Fuera los estuches ("Libro 1 / Libro 2 / ...") y los que no sabemos
    # si tienen el título en tu idioma (ver recommender.showable).
    allowed = recommender.showable(conn, ids)
    ids = [i for i in ids if i in allowed and i in cards
           and not recommender.is_bundle(cards[i]["title"]) and not recommender.is_bundle(cards[i].get("title_en"))]

    # Una etiqueta corta para cada libro: su ánimo más votado, o su género.
    labels = {r["book_id"]: mood_name(r["slug"], r["name"]) for r in conn.execute(
        """SELECT DISTINCT ON (ubm.book_id) ubm.book_id, m.slug, m.name FROM user_book_moods ubm
           JOIN moods m ON m.slug = ubm.mood WHERE ubm.book_id = ANY(%s)
           GROUP BY ubm.book_id, m.slug, m.name ORDER BY ubm.book_id, count(*) DESC""",
        [ids],
    ).fetchall()}
    fans = {r["book_id"]: r["fans"] for r in rows}
    items = []
    for book_id in ids:
        card = cards[book_id]
        label = labels.get(book_id) or genre_names.get(card["genre"]) or t("Bien valorado")
        if fans.get(book_id, 0) >= 2:
            label = t("Gusta a quien lo leyó")
        items.append({"book": card, "label": label})
    return {"seed": {"id": seed["book_id"], "title": seed["title"], "title_en": seed["title_en"]}, "items": items}


@router.put("/for-you/dismiss/{book_id}", status_code=204)
def dismiss(book_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """"No me interesa": no te lo volveremos a sugerir."""
    conn.execute("INSERT INTO dismissed_books (user_id, book_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                 [user["id"], book_id])
