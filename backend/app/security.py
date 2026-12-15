"""
Contraseñas y sesiones.

Dos ideas importantes de seguridad:

1. Las contraseñas se guardan como HASH (Argon2). Un hash es como una
   huella: a partir de la contraseña siempre sale la misma huella, pero
   a partir de la huella no se puede reconstruir la contraseña.
   Argon2 además es lento a propósito, para que probar millones de
   contraseñas por fuerza bruta sea carísimo.

2. La sesión es un TOKEN aleatorio que vive en una cookie del navegador.
   La cookie es "HttpOnly": el JavaScript de la página no puede leerla,
   así que aunque alguien consiguiera colar código en la web, no podría
   robar la sesión. Y "SameSite=Lax": el navegador no la envía en
   peticiones POST que vengan de otras webs, lo que protege contra
   ataques CSRF (otra web intentando actuar en tu nombre).

3. Doble protección CSRF ("double submit cookie"): además de la sesión,
   mandamos una segunda cookie, csrf_token, que el JavaScript SÍ puede
   leer. En cada POST/PATCH/PUT/DELETE el frontend la copia en la
   cabecera X-CSRF-Token, y el servidor comprueba que coinciden (ver
   csrf_protect en main.py). Otra web no puede leer nuestras cookies,
   así que no puede poner la cabecera correcta.
"""

import hashlib
import secrets
import threading
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, Response
from psycopg import Connection

from .config import COOKIE_SECURE, CSRF_COOKIE, SESSION_COOKIE, SESSION_DAYS
from .db import get_conn
from .i18n import t

# Parámetros de Argon2: 2 pasadas, 19 MiB de memoria y 1 hilo. Son los
# mínimos que recomienda OWASP. Los valores por defecto usan 64 MiB por
# contraseña: en un servidor gratuito de 512 MB, unos pocos logins a la vez
# lo dejarían sin memoria.
_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)

# Semáforo: como mucho 4 cálculos de Argon2 a la vez. Si llegan más, esperan
# su turno en vez de llenar la memoria del servidor.
_argon_slots = threading.BoundedSemaphore(4)


# ---------------------------------------------------------------------------
# Contraseñas
# ---------------------------------------------------------------------------
def hash_password(password: str) -> str:
    with _argon_slots:
        return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    with _argon_slots:
        try:
            return _hasher.verify(password_hash, password)
        except VerifyMismatchError:
            return False


def needs_rehash(password_hash: str) -> bool:
    """True si el hash se hizo con otros parámetros y conviene rehacerlo."""
    return _hasher.check_needs_rehash(password_hash)


# Un hash "de mentira" para cuando el email no existe. Lo usamos para
# tardar lo mismo que con un email real: si el login respondiera más
# rápido con emails inexistentes, alguien podría averiguar qué emails
# tienen cuenta midiendo el tiempo de respuesta.
_DUMMY_HASH = _hasher.hash("contraseña-que-no-es-de-nadie")


def verify_dummy() -> None:
    verify_password(_DUMMY_HASH, "otra-cosa")


# ---------------------------------------------------------------------------
# Sesiones
# ---------------------------------------------------------------------------
def _hash_token(token: str) -> str:
    """SHA-256 del token. Para tokens aleatorios largos basta un hash rápido."""
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(conn: Connection, response: Response, user_id: int) -> None:
    """Crea una sesión nueva y manda la cookie al navegador."""
    token = secrets.token_urlsafe(32)  # 32 bytes aleatorios: imposible de adivinar
    expires = datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)
    conn.execute(
        "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
        [_hash_token(token), user_id, expires],
    )
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_DAYS * 24 * 3600,  # en segundos
        httponly=True,
        samesite="lax",
        secure=COOKIE_SECURE,
        path="/",
    )
    # Cookie CSRF: legible por JavaScript (httponly=False) a propósito.
    response.set_cookie(
        CSRF_COOKIE,
        secrets.token_urlsafe(32),
        max_age=SESSION_DAYS * 24 * 3600,
        httponly=False,
        samesite="lax",
        secure=COOKIE_SECURE,
        path="/",
    )


def end_other_sessions(conn: Connection, user_id: int, token: str | None) -> None:
    """
    Cierra todas tus sesiones menos la de este navegador. Se usa al cambiar
    la contraseña: si alguien la sabía y había entrado, se queda fuera.
    """
    conn.execute("DELETE FROM sessions WHERE user_id = %s AND token_hash <> %s",
                 [user_id, _hash_token(token or "")])


def end_session(conn: Connection, response: Response, token: str | None) -> None:
    """Borra la sesión de la base de datos y la cookie del navegador."""
    if token:
        conn.execute("DELETE FROM sessions WHERE token_hash = %s", [_hash_token(token)])
    # Para borrar una cookie hay que repetir sus atributos. Sobre todo
    # Secure: el navegador no deja tocar una cookie __Host- sin él, así que
    # sin secure=COOKIE_SECURE la de sesión se quedaría puesta tras salir.
    response.delete_cookie(SESSION_COOKIE, path="/", secure=COOKIE_SECURE, httponly=True, samesite="lax")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=COOKIE_SECURE, samesite="lax")


# Las columnas de users que devolvemos de una persona (nunca password_hash).
USER_COLUMNS = ("u.id, u.email, u.username, u.display_name, u.time_zone, u.created_at, "
                "u.language, u.library_visibility, u.show_reading, u.discoverable")


def session_token(request: Request) -> str | None:
    """Lee el token de la cookie de sesión (si la hay)."""
    return request.cookies.get(SESSION_COOKIE)


def current_user(request: Request, conn: Connection = Depends(get_conn)) -> dict:
    """
    Dependencia que usan todas las rutas privadas: devuelve el usuario que
    ha iniciado sesión o responde 401 ("no autorizado").
    """
    user = _user_from_session(request, conn)
    if user is None:
        raise HTTPException(status_code=401, detail=t("Necesitas iniciar sesión"))
    return user


def optional_user(request: Request, conn: Connection = Depends(get_conn)) -> dict | None:
    """
    Como current_user, pero para páginas públicas (el ranking, la ficha de
    un libro): si no hay sesión devuelve None en vez de dar error, y la
    ruta decide qué enseñar a quien no ha entrado.
    """
    return _user_from_session(request, conn)


def _user_from_session(request: Request, conn: Connection) -> dict | None:
    token = session_token(request)
    if not token:
        return None
    return conn.execute(
        f"""SELECT {USER_COLUMNS}
           FROM sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token_hash = %s AND s.expires_at > now()""",
        [_hash_token(token)],
    ).fetchone()
