"""
Rutas de amigos: buscar personas, solicitudes de amistad, rachas,
actividad, "me gusta" y recomendaciones.

Regla de privacidad que siguen todas: lo que lees, tus notas y tus
reseñas solo lo ven tus amigos ACEPTADOS. A alguien que no es tu amigo
solo le llega tu nombre si te busca por tu nombre de usuario.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import Connection

from ..common import (
    affinities,
    are_friends,
    book_cards,
    friend_ids,
    reading_visible_ids,
    sharing_friend_ids,
    pair_streak,
    reading_days,
    require_book,
    streak_length,
    today_for,
)
from ..db import get_conn
from ..schemas import FriendRequestIn, RecommendationIn, StreakIn
from ..security import current_user
from ..i18n import t

router = APIRouter(prefix="/api", tags=["amigos"])


# ---------------------------------------------------------------------------
# La página de amigos, de una vez
# ---------------------------------------------------------------------------
@router.get("/friends")
def friends_page(user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """
    Todo lo que enseña la pestaña Amigos: tus amigos con lo que leen
    ahora, solicitudes pendientes, rachas, afinidad y lo más leído entre
    ellos. La actividad va aparte (/api/activity) porque se pagina.
    """
    me = user["id"]
    today = today_for(conn, user)
    ids = friend_ids(conn, me)
    sharing = sharing_friend_ids(conn, me)      # sin quien eligió "Solo yo" en Ajustes
    showing = reading_visible_ids(conn, me)     # y sin quien no enseña lo que lee
    people = conn.execute(
        "SELECT id, username, display_name FROM users WHERE id = ANY(%s) ORDER BY display_name",
        [ids],
    ).fetchall()

    # Lo que lee ahora cada amigo (su "leyendo" más reciente).
    current = conn.execute(
        """SELECT DISTINCT ON (user_id) user_id, book_id, current_page
           FROM user_books WHERE user_id = ANY(%s) AND status = 'leyendo'
           ORDER BY user_id, updated_at DESC""",
        [showing],
    ).fetchall()
    # DISTINCT ON (user_id) se queda con la PRIMERA fila de cada usuario
    # según el ORDER BY: aquí, la más reciente. Es un truco muy de Postgres.
    current_by_user = {c["user_id"]: c for c in current}
    read_today = {r["user_id"] for r in conn.execute(
        "SELECT DISTINCT user_id FROM reading_log WHERE user_id = ANY(%s) AND day >= %s - 1",
        [ids, today],
    ).fetchall()}

    affinity = affinities(conn, me)
    streak_rows = conn.execute(
        "SELECT * FROM streaks WHERE user_a = %s OR user_b = %s", [me, me]
    ).fetchall()
    streaks = [pair_streak(conn, s, me, today) for s in streak_rows if s["user_a"] in ids or s["user_b"] in ids]
    streaks.sort(key=lambda s: (-s["days"], s["started_on"]))

    popular = conn.execute(
        """SELECT book_id, count(DISTINCT user_id) AS friends FROM user_books
           WHERE user_id = ANY(%s) AND status IN ('leyendo', 'leido')
             AND updated_at > now() - interval '120 days'
           GROUP BY book_id HAVING count(DISTINCT user_id) >= 1
           ORDER BY friends DESC, max(updated_at) DESC LIMIT 4""",
        [sharing],
    ).fetchall()

    pending_in = conn.execute(
        """SELECT u.id, u.username, u.display_name, f.created_at FROM friendships f
           JOIN users u ON u.id = f.requester_id
           WHERE f.addressee_id = %s AND f.status = 'pendiente' ORDER BY f.created_at DESC""",
        [me],
    ).fetchall()
    pending_out = conn.execute(
        """SELECT u.id, u.username, u.display_name, f.created_at FROM friendships f
           JOIN users u ON u.id = f.addressee_id
           WHERE f.requester_id = %s AND f.status = 'pendiente' ORDER BY f.created_at DESC""",
        [me],
    ).fetchall()

    cards = book_cards(conn, [c["book_id"] for c in current] + [s["book_id"] for s in streaks if s["book_id"]]
                       + [p["book_id"] for p in popular])
    by_id = {p["id"]: p for p in people}
    return {
        "friends": [{
            **p,
            "reading": cards.get(current_by_user[p["id"]]["book_id"]) if p["id"] in current_by_user else None,
            "active": p["id"] in read_today,
            "affinity": affinity.get(p["id"], {}).get("affinity"),
            "common": affinity.get(p["id"], {}).get("common", 0),
        } for p in people],
        "streaks": [{**s, "friend": by_id.get(s["friend_id"]), "book": cards.get(s["book_id"])} for s in streaks],
        "popular": [{"book": cards[p["book_id"]], "friends": p["friends"]} for p in popular],
        "pending_in": pending_in,
        "pending_out": pending_out,
        "my_streak": streak_length(reading_days(conn, me), today),
    }


# ---------------------------------------------------------------------------
# Buscar personas y solicitudes de amistad
# ---------------------------------------------------------------------------
@router.get("/users/search")
def search_users(q: str = Query(min_length=2, max_length=60), user: dict = Depends(current_user),
                 conn: Connection = Depends(get_conn)):
    """
    Busca por nombre de usuario o por nombre. Solo devuelve nombre y
    usuario (nunca el email) y cómo estáis: amigos, solicitud enviada...
    """
    text = q.strip().lstrip("@").lower()
    # Los comodines de LIKE (% y _) se "escapan" para que se busquen tal cual.
    pattern = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows = conn.execute(
        """SELECT u.id, u.username, u.display_name,
                  CASE WHEN f.status = 'aceptada' THEN 'amigos'
                       WHEN f.requester_id = %(me)s THEN 'enviada'
                       WHEN f.addressee_id = %(me)s THEN 'recibida'
                       ELSE NULL END AS relation
           FROM users u
           LEFT JOIN friendships f ON (f.requester_id = %(me)s AND f.addressee_id = u.id)
                                   OR (f.addressee_id = %(me)s AND f.requester_id = u.id)
           WHERE u.id <> %(me)s
             AND (u.discoverable OR f.status IS NOT NULL)   -- quien se esconde en Ajustes no sale
             AND (lower(u.username) LIKE %(p)s OR lower(u.display_name) LIKE %(p)s
                  OR lower(u.display_name) LIKE %(p2)s)
           ORDER BY (lower(u.username) = %(t)s) DESC, u.display_name
           LIMIT 8""",
        {"me": user["id"], "p": pattern, "p2": "% " + pattern, "t": text},
    ).fetchall()
    return rows


@router.post("/friends/requests", status_code=201)
def send_request(data: FriendRequestIn, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """
    Envía una solicitud. Si esa persona ya te había enviado una a ti, en
    vez de crear otra se acepta la suya: queríais lo mismo.
    """
    other = conn.execute("SELECT id, username, display_name, discoverable FROM users WHERE lower(username) = %s",
                         [data.username.strip().lstrip("@").lower()]).fetchone()
    # Si esa persona ha pedido en Ajustes que no la encuentren, respondemos
    # igual que si no existiera (salvo que ella ya te hubiera escrito).
    if other is not None and not other.pop("discoverable"):
        asked_me = conn.execute(
            "SELECT 1 FROM friendships WHERE requester_id = %s AND addressee_id = %s",
            [other["id"], user["id"]],
        ).fetchone()
        if asked_me is None:
            other = None
    if other is None:
        raise HTTPException(404, detail=t("No hay nadie con ese nombre de usuario"))
    if other["id"] == user["id"]:
        raise HTTPException(422, detail=t("Esa eres tú"))
    existing = conn.execute(
        """SELECT requester_id, status FROM friendships
           WHERE (requester_id = %s AND addressee_id = %s) OR (requester_id = %s AND addressee_id = %s)""",
        [user["id"], other["id"], other["id"], user["id"]],
    ).fetchone()
    if existing and existing["status"] == "aceptada":
        return {"relation": "amigos", "user": other}
    if existing and existing["requester_id"] == other["id"]:
        _accept(conn, other["id"], user["id"])
        return {"relation": "amigos", "user": other}
    if existing:
        return {"relation": "enviada", "user": other}
    conn.execute("INSERT INTO friendships (requester_id, addressee_id) VALUES (%s, %s)",
                 [user["id"], other["id"]])
    return {"relation": "enviada", "user": other}


def _accept(conn: Connection, requester: int, addressee: int) -> None:
    conn.execute(
        """UPDATE friendships SET status = 'aceptada', accepted_at = now()
           WHERE requester_id = %s AND addressee_id = %s AND status = 'pendiente'""",
        [requester, addressee],
    )


@router.post("/friends/requests/{requester_id}/accept", status_code=204)
def accept_request(requester_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    _accept(conn, requester_id, user["id"])


@router.delete("/friends/{other_id}", status_code=204)
def remove_friend(other_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """Deja de ser amigos, rechaza una solicitud o cancela la que enviaste. Borra también la racha."""
    me = user["id"]
    conn.execute(
        """DELETE FROM friendships WHERE (requester_id = %s AND addressee_id = %s)
                                      OR (requester_id = %s AND addressee_id = %s)""",
        [me, other_id, other_id, me],
    )
    conn.execute("DELETE FROM streaks WHERE user_a = %s AND user_b = %s",
                 [min(me, other_id), max(me, other_id)])


@router.get("/friends/{username}")
def friend_profile(username: str, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """El perfil de un amigo: lo que lee, lo último que ha terminado y vuestra afinidad."""
    other = conn.execute("""SELECT id, username, display_name, created_at, library_visibility, show_reading
                            FROM users WHERE lower(username) = %s""",
                         [username.lower()]).fetchone()
    if other is None or not are_friends(conn, user["id"], other["id"]):
        raise HTTPException(404, detail=t("No encontramos a esa persona entre tus amigos"))
    today = today_for(conn, user)
    shelves = conn.execute(
        """SELECT book_id, title, title_en, authors, cover_url, pages, published_year, genre, ol_key,
                  status, rating::float AS rating, current_page, finished_at
           FROM library WHERE user_id = %s ORDER BY updated_at DESC""",
        [other["id"]],
    ).fetchall()
    shelves = [{**s, "id": s["book_id"]} for s in shelves]
    # Lo que esa persona ha elegido en Ajustes → Privacidad.
    private = other.pop("library_visibility") == "yo"
    show_reading = other.pop("show_reading")
    if private:
        shelves = []
    read_year = sum(1 for s in shelves if s["status"] == "leido" and s["finished_at"]
                    and s["finished_at"].year == today.year)
    aff = affinities(conn, user["id"]).get(other["id"], {})
    return {
        "user": other,
        "affinity": aff.get("affinity"),
        "common": aff.get("common", 0),
        "private": private,
        "reading": [s for s in shelves if s["status"] == "leyendo"] if show_reading else [],
        "read": [s for s in shelves if s["status"] == "leido"][:18],
        "want": [s for s in shelves if s["status"] == "quiero_leer"][:18],
        "read_this_year": read_year,
        "total": len(shelves),
    }


# ---------------------------------------------------------------------------
# Rachas
# ---------------------------------------------------------------------------
@router.post("/streaks", status_code=201)
def start_streak(data: StreakIn, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """
    Empieza una racha con un amigo (o cambia el libro de la que ya tenéis).
    Cuenta desde hoy: cada día que leáis los dos, suma una miga.
    """
    me = user["id"]
    if not are_friends(conn, me, data.friend_id):
        raise HTTPException(404, detail=t("Solo puedes hacer rachas con tus amigos"))
    if data.book_id is not None:
        require_book(conn, data.book_id)
    a, b = min(me, data.friend_id), max(me, data.friend_id)
    today = today_for(conn, user)
    conn.execute(
        """INSERT INTO streaks (user_a, user_b, book_id, started_on, created_by)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (user_a, user_b) DO UPDATE SET book_id = coalesce(EXCLUDED.book_id, streaks.book_id)""",
        [a, b, data.book_id, today, me],
    )
    row = conn.execute("SELECT * FROM streaks WHERE user_a = %s AND user_b = %s", [a, b]).fetchone()
    return pair_streak(conn, row, me, today)


@router.delete("/streaks/{streak_id}", status_code=204)
def stop_streak(streak_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    conn.execute("DELETE FROM streaks WHERE id = %s AND (user_a = %s OR user_b = %s)",
                 [streak_id, user["id"], user["id"]])


# ---------------------------------------------------------------------------
# Actividad
# ---------------------------------------------------------------------------
@router.get("/activity")
def activity(limit: int = Query(30, ge=1, le=100), user: dict = Depends(current_user),
             conn: Connection = Depends(get_conn)):
    """
    Lo último que han hecho tus amigos, más las recomendaciones que te han
    hecho a ti, mezclado y ordenado por fecha.
    """
    me = user["id"]
    ids = sharing_friend_ids(conn, me)      # sin quien eligió "Solo yo"
    hidden_reading = set(ids) - set(reading_visible_ids(conn, me))
    events = conn.execute(
        """SELECT a.id, a.kind, a.book_id, a.rating::float AS rating, a.detail, a.created_at,
                  u.id AS user_id, u.username, u.display_name,
                  (SELECT count(*) FROM activity_likes l WHERE l.activity_id = a.id) AS likes,
                  EXISTS (SELECT 1 FROM activity_likes l WHERE l.activity_id = a.id AND l.user_id = %s) AS liked
           FROM activity a JOIN users u ON u.id = a.user_id
           WHERE a.user_id = ANY(%s)
             -- "empieza" y "relee" dicen qué estás leyendo: fuera si lo escondes
             AND NOT (a.user_id = ANY(%s) AND a.kind IN ('empieza', 'relee'))
           ORDER BY a.created_at DESC LIMIT %s""",
        [me, ids, list(hidden_reading), limit],
    ).fetchall()
    recs = conn.execute(
        """SELECT r.id, 'recomienda' AS kind, r.book_id, NULL::float AS rating, r.message AS detail,
                  r.created_at, u.id AS user_id, u.username, u.display_name, 0 AS likes, false AS liked
           FROM recommendations r JOIN users u ON u.id = r.from_user
           WHERE r.to_user = %s AND NOT r.dismissed AND r.from_user = ANY(%s)
           ORDER BY r.created_at DESC LIMIT %s""",
        [me, friend_ids(conn, me), limit],
    ).fetchall()
    merged = sorted([*events, *recs], key=lambda e: e["created_at"], reverse=True)[:limit]
    cards = book_cards(conn, [e["book_id"] for e in merged if e["book_id"]])
    mine = {r["book_id"]: r["status"] for r in conn.execute(
        "SELECT book_id, status FROM user_books WHERE user_id = %s AND book_id = ANY(%s)",
        [me, list(cards)],
    ).fetchall()}
    return [{
        **e,
        "user": {"id": e["user_id"], "username": e["username"], "display_name": e["display_name"]},
        "book": cards.get(e["book_id"]),
        "my_status": mine.get(e["book_id"]),
    } for e in merged]


@router.put("/activity/{activity_id}/like", status_code=204)
def like(activity_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """Me gusta. Solo en la actividad de tus amigos."""
    row = conn.execute("SELECT user_id FROM activity WHERE id = %s", [activity_id]).fetchone()
    if row is None or not are_friends(conn, user["id"], row["user_id"]):
        raise HTTPException(404, detail=t("No encontramos eso"))
    conn.execute("INSERT INTO activity_likes (activity_id, user_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                 [activity_id, user["id"]])


@router.delete("/activity/{activity_id}/like", status_code=204)
def unlike(activity_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    conn.execute("DELETE FROM activity_likes WHERE activity_id = %s AND user_id = %s", [activity_id, user["id"]])


# ---------------------------------------------------------------------------
# Recomendaciones
# ---------------------------------------------------------------------------
@router.post("/recommendations", status_code=201)
def recommend(data: RecommendationIn, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """Recomienda un libro a un amigo, con un mensaje corto si quieres."""
    if not are_friends(conn, user["id"], data.friend_id):
        raise HTTPException(404, detail=t("Solo puedes recomendar libros a tus amigos"))
    require_book(conn, data.book_id)
    message = (data.message or "").strip() or None
    conn.execute(
        """INSERT INTO recommendations (from_user, to_user, book_id, message) VALUES (%s, %s, %s, %s)
           ON CONFLICT (from_user, to_user, book_id)
           DO UPDATE SET message = EXCLUDED.message, dismissed = false, created_at = now()""",
        [user["id"], data.friend_id, data.book_id, message],
    )
    return {"ok": True}


@router.delete("/recommendations/{rec_id}", status_code=204)
def dismiss_recommendation(rec_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """Quita de tu lista una recomendación que te hicieron."""
    conn.execute("UPDATE recommendations SET dismissed = true WHERE id = %s AND to_user = %s", [rec_id, user["id"]])
