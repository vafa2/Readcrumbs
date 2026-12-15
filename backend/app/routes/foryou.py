"""
Rutas de "Para ti": las recomendaciones.

No hay inteligencia artificial: son unas pocas reglas sencillas que se
pueden leer y cambiar.

1. AFINIDAD con cada persona: cuánto se parecen vuestras notas
   (ver common.affinities).
2. NOTA PREVISTA de un libro que no has leído: la media de las notas que
   le han puesto otras personas, pero dando más peso a quien tiene gustos
   parecidos a los tuyos (una "media ponderada"). Si Lucía y tú coincidís
   casi siempre, su 5 cuenta mucho más que el de alguien con quien nunca
   coincides.
3. PEQUEÑOS EMPUJONES: si es de un género que te gusta, de un autor que te
   gusta o si tus amigos lo recomiendan, sube un poco.

Con todo eso cada libro saca un porcentaje de "afinidad contigo" y unos
motivos para enseñarte por qué te lo sugerimos.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import Connection

from ..common import CARD_COLUMNS, affinities, book_cards, sharing_friend_ids, today_for
from ..db import get_conn
from ..security import current_user
from ..i18n import current_language, genre_name, mood_name, t

router = APIRouter(prefix="/api", tags=["para ti"])

SHORT_BOOK_PAGES = 220   # a partir de aquí ya no es "un libro corto"


def _taste(conn: Connection, user_id: int) -> dict:
    """Lo que sabemos de tus gustos: géneros, autores y ánimos de lo que te gustó."""
    liked = conn.execute(
        """SELECT ub.book_id, ub.rating::float AS rating, b.title, b.genre
           FROM user_books ub JOIN books b ON b.id = ub.book_id
           WHERE ub.user_id = %s AND ub.rating >= 4
           ORDER BY ub.rating DESC, ub.rated_at DESC NULLS LAST""",
        [user_id],
    ).fetchall()
    genres: dict[str, list[str]] = {}
    for b in liked:
        if b["genre"]:
            genres.setdefault(b["genre"], []).append(b["title"])
    authors = conn.execute(
        """SELECT ba.author_id, a.name, count(*) AS n FROM user_books ub
           JOIN book_authors ba ON ba.book_id = ub.book_id JOIN authors a ON a.id = ba.author_id
           WHERE ub.user_id = %s AND ub.rating >= 4
           GROUP BY ba.author_id, a.name ORDER BY n DESC, a.name LIMIT 8""",
        [user_id],
    ).fetchall()
    moods = conn.execute(
        """SELECT ubm.mood, count(*) AS n FROM user_book_moods ubm
           JOIN user_books ub USING (user_id, book_id)
           WHERE ubm.user_id = %s AND (ub.rating >= 4 OR ub.rating IS NULL)
           GROUP BY ubm.mood ORDER BY n DESC LIMIT 3""",
        [user_id],
    ).fetchall()
    return {
        "liked": liked,
        "genres": genres,
        "authors": {a["author_id"]: a["name"] for a in authors},
        "moods": [m["mood"] for m in moods],
    }


def _candidates(conn: Connection, user: dict, extra_where: str = "", extra_params: list | None = None,
                limit: int = 30) -> tuple[list[dict], dict]:
    """
    Puntúa los libros que NO están en tu biblioteca ni has descartado y los
    devuelve ordenados de más a menos afinidad contigo, junto con tus gustos
    (que hacen falta luego para escribir los motivos).
    """
    me = user["id"]
    aff = affinities(conn, me)
    friends = set(sharing_friend_ids(conn, me))
    taste = _taste(conn, me)

    # Todas las notas de otras personas a libros que no tienes.
    votes = conn.execute(
        f"""SELECT ub.book_id, ub.user_id, ub.rating::float AS rating
            FROM user_books ub JOIN books b ON b.id = ub.book_id
            WHERE ub.rating IS NOT NULL AND ub.user_id <> %s
              AND NOT EXISTS (SELECT 1 FROM user_books m WHERE m.user_id = %s AND m.book_id = ub.book_id)
              AND NOT EXISTS (SELECT 1 FROM dismissed_books d WHERE d.user_id = %s AND d.book_id = ub.book_id)
              {extra_where}""",
        [me, me, me, *(extra_params or [])],
    ).fetchall()

    by_book: dict[int, list[dict]] = {}
    for v in votes:
        by_book.setdefault(v["book_id"], []).append(v)
    if not by_book:
        return [], taste

    cards = book_cards(conn, list(by_book))
    authors_of = {}
    for r in conn.execute("SELECT book_id, author_id FROM book_authors WHERE book_id = ANY(%s)",
                          [list(by_book)]).fetchall():
        authors_of.setdefault(r["book_id"], set()).add(r["author_id"])
    top_mood = {}
    for r in conn.execute(
        """SELECT DISTINCT ON (book_id) book_id, mood FROM user_book_moods WHERE book_id = ANY(%s)
           GROUP BY book_id, mood ORDER BY book_id, count(*) DESC""",
        [list(by_book)],
    ).fetchall():
        top_mood[r["book_id"]] = r["mood"]
    recommended = {r["book_id"]: r for r in conn.execute(
        """SELECT r.book_id, u.display_name FROM recommendations r JOIN users u ON u.id = r.from_user
           WHERE r.to_user = %s AND NOT r.dismissed""",
        [me],
    ).fetchall()}

    scored = []
    for book_id, book_votes in by_book.items():
        # Peso de cada voto: (afinidad/100)², +50 % si es amigo. Sin libros en
        # común, la afinidad es "desconocida" y cuenta como 50 %.
        total_w = weighted = 0.0
        best_friend = None
        for v in book_votes:
            a = aff.get(v["user_id"], {}).get("affinity", 50)
            w = (a / 100) ** 2 + 0.05
            if v["user_id"] in friends:
                w *= 1.5
                if v["rating"] >= 4 and (best_friend is None or a > best_friend[1]):
                    best_friend = (v["user_id"], a, v["rating"])
            total_w += w
            weighted += w * v["rating"]
        predicted = weighted / total_w                     # nota prevista (0,5 a 5)

        card = cards[book_id]
        bonus = 0
        if card["genre"] in taste["genres"]:
            bonus += 6
        same_authors = authors_of.get(book_id, set()) & set(taste["authors"])
        if same_authors:
            bonus += 8
        if top_mood.get(book_id) in taste["moods"]:
            bonus += 4
        if book_id in recommended:
            bonus += 5
        # Pasamos la nota prevista a porcentaje y le sumamos los empujones.
        # Con pocos votos no queremos prometer un 99 %, así que lo limitamos.
        confidence = min(1.0, len(book_votes) / 3)
        percent = round(min(99, max(35, predicted * 18 + bonus) * (0.85 + 0.15 * confidence)))

        scored.append({
            "book": card,
            "affinity": percent,
            "predicted": round(predicted, 1),
            "votes": len(book_votes),
            "_why": {
                "genre": card["genre"] if card["genre"] in taste["genres"] else None,
                "authors": [taste["authors"][a] for a in same_authors],
                "mood": top_mood.get(book_id) if top_mood.get(book_id) in taste["moods"] else None,
                "friend": best_friend,
                "recommended_by": recommended.get(book_id, {}).get("display_name"),
            },
        })
    scored.sort(key=lambda s: (-s["affinity"], -s["votes"], s["book"]["title"]))
    return scored[:limit], taste


def _reasons(conn: Connection, item: dict, taste: dict) -> list[str]:
    """
    Convierte los motivos en frases. Lo que va entre ** se pinta en negrita
    en el navegador (el frontend parte el texto por los ** con textContent,
    así que no hay riesgo de que se cuele HTML).
    """
    why = item["_why"]
    out = []
    if why["authors"]:
        out.append(t("Es de **{autor}**, y te gustó lo que leíste suyo", autor=why["authors"][0]))
    if why["genre"]:
        titles = taste["genres"][why["genre"]][:2]
        row = conn.execute("SELECT name FROM genres WHERE slug = %s", [why["genre"]]).fetchone()
        name = genre_name(why["genre"], row["name"]).lower()
        joined = t(" y ").join(f"**{title}**" for title in titles)
        if len(titles) > 1:
            out.append(t("Te gustaron {titulos}, también de {genero}", titulos=joined, genero=name))
        else:
            out.append(t("Te gustó {titulos}, también de {genero}", titulos=joined, genero=name))
    if why["mood"]:
        row = conn.execute("SELECT name FROM moods WHERE slug = %s", [why["mood"]]).fetchone()
        mood = mood_name(why["mood"], row["name"]).lower()
        out.append(t("La gente lo describe como «{animo}», como muchos que te gustaron", animo=mood))
    if why["friend"]:
        friend_id, affinity, rating = why["friend"]
        name = conn.execute("SELECT display_name FROM users WHERE id = %s", [friend_id]).fetchone()["display_name"]
        migas = str(rating).replace(".0", "")
        if current_language() == "es":
            migas = migas.replace(".", ",")
        out.append(t("**{amigo}** le dio {migas} migas y coincidís en un {afinidad} %",
                     amigo=name, migas=migas, afinidad=affinity))
    if why["recommended_by"] and not why["friend"]:
        out.append(t("**{amigo}** te lo ha recomendado", amigo=why["recommended_by"]))
    if not out:
        media = str(item["predicted"])
        if current_language() == "es":
            media = media.replace(".", ",")
        out.append(t("Lo valoran con un {media} de media quienes lo han leído", media=media))
    return out[:3]


def _public(item: dict) -> dict:
    return {k: v for k, v in item.items() if not k.startswith("_")}


@router.get("/for-you")
def for_you(user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """Todo lo de la pestaña Para ti."""
    me = user["id"]
    today = today_for(conn, user)
    picks, taste = _candidates(conn, user)

    # La apuesta del día cambia cada día, pero no al recargar: elegimos
    # entre las 5 mejores según el número de día del año.
    pick = None
    if picks:
        top = picks[:5]
        chosen = top[today.toordinal() % len(top)]
        pick = {**_public(chosen), "reasons": _reasons(conn, chosen, taste)}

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
    short_new = [_public(p) for p in picks if p["book"]["pages"] and p["book"]["pages"] <= SHORT_BOOK_PAGES]

    by_author = [_public(p) for p in picks if p["_why"]["authors"]][:8]
    return {
        "pick": pick,
        "more": [_public(p) for p in picks[1:9] if not pick or p["book"]["id"] != pick["book"]["id"]],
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
        "favourite_authors": list(taste["authors"].values())[:4],
        "by_author": by_author,
        "my_moods": taste["moods"],
    }


@router.get("/for-you/mood/{slug}")
def for_mood(slug: str, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """
    "¿Qué te apetece hoy?". Libros con esa etiqueta de ánimo que no tienes,
    ordenados por afinidad. "corto" no es un ánimo: son libros de pocas
    páginas.
    """
    if slug == "corto":
        picks, _ = _candidates(conn, user, "AND b.pages <= %s", [SHORT_BOOK_PAGES], limit=6)
    else:
        if not conn.execute("SELECT 1 FROM moods WHERE slug = %s", [slug]).fetchone():
            raise HTTPException(404, detail=t("Esa etiqueta no existe"))
        picks, _ = _candidates(
            conn, user,
            "AND EXISTS (SELECT 1 FROM user_book_moods x WHERE x.book_id = ub.book_id AND x.mood = %s)",
            [slug], limit=6,
        )
    return [_public(p) for p in picks]


@router.get("/because-you-liked")
def because_you_liked(user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """
    "Porque te gustó X" (en Inicio). X es el último libro al que le diste
    un 4 o más. Buscamos qué otros libros les gustaron a quienes también
    les gustó X ("a quien le gustó esto, también le gustó..."), que es la
    idea más clásica de los recomendadores.
    """
    me = user["id"]
    seed = conn.execute(
        """SELECT ub.book_id, b.title, b.genre FROM user_books ub JOIN books b ON b.id = ub.book_id
           WHERE ub.user_id = %s AND ub.rating >= 4 ORDER BY ub.rated_at DESC NULLS LAST LIMIT 1""",
        [me],
    ).fetchone()
    if seed is None:
        return {"seed": None, "items": []}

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

    # Una etiqueta corta para cada libro: su ánimo más votado, o su género.
    labels = {r["book_id"]: mood_name(r["slug"], r["name"]) for r in conn.execute(
        """SELECT DISTINCT ON (ubm.book_id) ubm.book_id, m.slug, m.name FROM user_book_moods ubm
           JOIN moods m ON m.slug = ubm.mood WHERE ubm.book_id = ANY(%s)
           GROUP BY ubm.book_id, m.slug, m.name ORDER BY ubm.book_id, count(*) DESC""",
        [ids],
    ).fetchall()}
    genre_names = {g["slug"]: genre_name(g["slug"], g["name"]) for g in conn.execute("SELECT slug, name FROM genres").fetchall()}
    fans = {r["book_id"]: r["fans"] for r in rows}
    items = []
    for book_id in ids:
        card = cards[book_id]
        label = labels.get(book_id) or genre_names.get(card["genre"]) or t("Bien valorado")
        if fans.get(book_id, 0) >= 2:
            label = "Gusta a quien lo leyó"
        items.append({"book": card, "label": label})
    return {"seed": {"id": seed["book_id"], "title": seed["title"]}, "items": items}


@router.put("/for-you/dismiss/{book_id}", status_code=204)
def dismiss(book_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """"No me interesa": no te lo volveremos a sugerir."""
    conn.execute("INSERT INTO dismissed_books (user_id, book_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                 [user["id"], book_id])
