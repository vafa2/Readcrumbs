"""
Rutas de cuentas: registrarse, entrar, salir y "¿quién soy?".

Un APIRouter es un grupo de rutas que luego se "enchufa" a la app en
main.py. Sirve para repartir la API en varios ficheros ordenados.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from psycopg import Connection, errors

from ..config import ALLOW_SIGNUPS
from .. import ratelimit
from ..db import get_conn
from ..common import valid_time_zone
from ..schemas import DeleteAccountIn, LoginIn, MeUpdate, SignupIn, UserOut
from ..security import (
    current_user,
    end_session,
    hash_password,
    needs_rehash,
    session_token,
    start_session,
    verify_dummy,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["cuentas"])


@router.post("/signup", response_model=UserOut, status_code=201)
def signup(data: SignupIn, request: Request, response: Response, conn: Connection = Depends(get_conn)):
    """Crea una cuenta nueva y deja la sesión iniciada."""
    if not ALLOW_SIGNUPS:
        raise HTTPException(status_code=403, detail="El registro está cerrado ahora mismo")
    ip = ratelimit.client_ip(request)
    if ratelimit.signup_blocked(ip):
        raise HTTPException(429, detail="Demasiadas cuentas nuevas desde aquí. Prueba dentro de un rato.")
    ratelimit.signup_attempted(ip)
    try:
        user = conn.execute(
            """INSERT INTO users (email, username, display_name, password_hash, time_zone)
               VALUES (%s, %s, %s, %s, %s)
               RETURNING id, email, username, display_name, time_zone, created_at""",
            [
                data.email.strip(),
                data.username.strip().lower(),
                (data.display_name or "").strip() or data.username.strip(),
                hash_password(data.password),
                # La zona horaria del navegador; si no la entendemos, Madrid.
                valid_time_zone(conn, data.time_zone) or "Europe/Madrid",
            ],
        ).fetchone()
    except errors.UniqueViolation as exc:
        # Postgres nos dice qué índice UNIQUE ha saltado: así sabemos si
        # está repetido el email o el nombre de usuario.
        if "email" in str(exc):
            raise HTTPException(409, detail="Ya hay una cuenta con ese email") from exc
        raise HTTPException(409, detail="Ese nombre de usuario ya está cogido") from exc
    start_session(conn, response, user["id"])
    return user


@router.post("/login", response_model=UserOut)
def login(data: LoginIn, request: Request, response: Response, conn: Connection = Depends(get_conn)):
    """Comprueba email (o usuario) y contraseña, e inicia sesión."""
    ident = data.email.strip().lower()
    ip = ratelimit.client_ip(request)
    if ratelimit.login_blocked(ident, ip):
        raise HTTPException(429, detail="Demasiados intentos. Espera unos minutos y vuelve a probar.")

    row = conn.execute(
        """SELECT id, email, username, display_name, time_zone, created_at, password_hash
           FROM users WHERE lower(email) = %s OR lower(username) = %s""",
        [ident, ident],
    ).fetchone()
    if row is None:
        verify_dummy()  # ver security.py: tardamos lo mismo aunque no exista
        ok = False
    else:
        ok = verify_password(row["password_hash"], data.password)
    if not ok:
        ratelimit.login_failed(ident, ip)
        # Mismo mensaje en los dos casos: no damos pistas de qué falló.
        raise HTTPException(401, detail="Email o contraseña incorrectos")

    ratelimit.login_succeeded(ident, ip)
    # Si el hash se creó con parámetros antiguos de Argon2, lo rehacemos
    # ahora que tenemos la contraseña correcta.
    if needs_rehash(row["password_hash"]):
        conn.execute(
            "UPDATE users SET password_hash = %s WHERE id = %s",
            [hash_password(data.password), row["id"]],
        )
    # Antes de crear la sesión nueva, borramos las caducadas de esta persona
    # para que la tabla no crezca sin fin.
    conn.execute("DELETE FROM sessions WHERE user_id = %s AND expires_at < now()", [row["id"]])
    # Si entras desde otro país, actualizamos tu zona horaria (ver common.today_for).
    zone = valid_time_zone(conn, data.time_zone)
    if zone and zone != row["time_zone"]:
        conn.execute("UPDATE users SET time_zone = %s WHERE id = %s", [zone, row["id"]])
        row["time_zone"] = zone
    start_session(conn, response, row["id"])
    return row


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, conn: Connection = Depends(get_conn)):
    end_session(conn, response, session_token(request))


@router.get("/me", response_model=UserOut)
def me(user: dict = Depends(current_user)):
    """Devuelve el usuario de la sesión actual (o 401 si no hay sesión)."""
    return user


@router.patch("/me", response_model=UserOut)
def update_me(
    data: MeUpdate,
    user: dict = Depends(current_user),
    conn: Connection = Depends(get_conn),
):
    """Cambia tu nombre visible o tu zona horaria."""
    if data.display_name is not None:
        user["display_name"] = " ".join(data.display_name.split())
    if data.time_zone is not None:
        zone = valid_time_zone(conn, data.time_zone)
        if zone is None:
            raise HTTPException(422, detail="Zona horaria desconocida")
        user["time_zone"] = zone
    conn.execute(
        "UPDATE users SET display_name = %s, time_zone = %s WHERE id = %s",
        [user["display_name"], user["time_zone"], user["id"]],
    )
    return user


@router.delete("/me", status_code=204)
def delete_account(
    data: DeleteAccountIn,
    response: Response,
    user: dict = Depends(current_user),
    conn: Connection = Depends(get_conn),
):
    """
    Pide la contraseña otra vez: así, si alguien encuentra tu sesión abierta
    en un ordenador, no puede borrarte la cuenta.

    Borra la cuenta y todos sus datos (sesiones, biblioteca, reseñas) gracias
    a los ON DELETE CASCADE del esquema. Es un derecho de quien usa la web
    (y una obligación legal en Europa por el RGPD).
    """
    stored = conn.execute("SELECT password_hash FROM users WHERE id = %s", [user["id"]]).fetchone()
    if not verify_password(stored["password_hash"], data.password):
        raise HTTPException(403, detail="La contraseña no es correcta")
    conn.execute("DELETE FROM users WHERE id = %s", [user["id"]])
    end_session(conn, response, None)


@router.get("/export")
def export_data(user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    """
    Descarga de TODOS tus datos en JSON (derecho de acceso y portabilidad
    del RGPD). La cabecera Content-Disposition hace que el navegador lo
    guarde como archivo en vez de mostrarlo.
    """
    me = [user["id"]]

    def rows(query: str) -> list[dict]:
        return conn.execute(query, me).fetchall()

    payload = {
        "account": UserOut(**user).model_dump(mode="json"),
        "library": rows("SELECT * FROM library WHERE user_id = %s ORDER BY added_at"),
        "past_readings": rows("""SELECT b.title, p.started_at, p.finished_at, p.rating
                                 FROM past_readings p JOIN books b ON b.id = p.book_id
                                 WHERE p.user_id = %s ORDER BY p.finished_at"""),
        "reading_log": rows("""SELECT b.title, r.day, r.pages, r.from_page, r.to_page, r.minutes
                               FROM reading_log r JOIN books b ON b.id = r.book_id
                               WHERE r.user_id = %s ORDER BY r.day"""),
        "journal": rows("""SELECT j.day, j.kind, j.body, j.page, b.title
                           FROM journal_entries j LEFT JOIN books b ON b.id = j.book_id
                           WHERE j.user_id = %s ORDER BY j.day, j.id"""),
        "collections": rows("""SELECT c.name, array_remove(array_agg(b.title ORDER BY b.title), NULL) AS books
                               FROM collections c
                               LEFT JOIN collection_books cb ON cb.collection_id = c.id
                               LEFT JOIN books b ON b.id = cb.book_id
                               WHERE c.user_id = %s GROUP BY c.id ORDER BY c.name"""),
        "reading_goals": rows("SELECT year, goal FROM reading_goals WHERE user_id = %s ORDER BY year"),
        "friends": rows("""SELECT u.username, u.display_name, f.accepted_at FROM friends f
                           JOIN users u ON u.id = f.friend_id WHERE f.user_id = %s"""),
        "recommendations_sent": rows("""SELECT u.username AS to_user, b.title, r.message, r.created_at
                                        FROM recommendations r JOIN users u ON u.id = r.to_user
                                        JOIN books b ON b.id = r.book_id WHERE r.from_user = %s"""),
        "activity": rows("""SELECT a.kind, b.title, a.rating, a.detail, a.created_at
                            FROM activity a LEFT JOIN books b ON b.id = a.book_id
                            WHERE a.user_id = %s ORDER BY a.created_at"""),
    }
    return JSONResponse(
        jsonable_encoder(payload),
        headers={"Content-Disposition": 'attachment; filename="readcrumbs-mis-datos.json"'},
    )
