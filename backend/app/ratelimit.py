"""
Límites de intentos (login y registro).

Sin esto, alguien podría probar miles de contraseñas seguidas contra una
cuenta, o crear miles de cuentas falsas. Aquí contamos intentos recientes
por "clave" (una cuenta, una IP...) y, si pasan del límite, respondemos
429 ("demasiadas peticiones") hasta que pase el tiempo.

Límites de login (intentos FALLIDOS en 15 minutos):
  - 8 por pareja (cuenta, IP): frena a quien prueba contraseñas.
  - 50 por cuenta en total: frena un ataque repartido entre muchas IPs,
    pero es lo bastante alto como para que nadie pueda bloquear tu
    cuenta solo por fallar 8 veces a propósito desde otro sitio.
  - 30 por IP: frena a quien prueba muchas cuentas distintas.
Límite de registro: 5 cuentas nuevas por IP y hora.

Se guarda en memoria (un diccionario de Python): es sencillo y suficiente
con un solo servidor. Si algún día hay varios, esto iría a la base de
datos o a Redis.
"""

import time
from collections import deque

from fastapi import Request

from .config import TRUST_PROXY

LOGIN_WINDOW = 15 * 60
MAX_FAILS_ACCOUNT_IP = 8
MAX_FAILS_ACCOUNT = 50
MAX_FAILS_IP = 30

SIGNUP_WINDOW = 60 * 60
MAX_SIGNUPS_IP = 5

# Cada clave guarda una cola con los instantes (en segundos) de sus intentos.
_hits: dict[str, deque] = {}


def client_ip(request: Request) -> str:
    """
    La IP de quien hace la petición.

    En internet, Render pone un "proxy" delante de la app: nosotros vemos
    la IP del proxy, y la del visitante llega en la cabecera
    X-Forwarded-For ("IP1, IP2, ..."). Ojo: el visitante puede escribir lo
    que quiera al principio de esa cabecera, así que solo nos fiamos de la
    ÚLTIMA entrada, que es la que añade el proxy de Render.
    En tu ordenador no hay proxy (TRUST_PROXY=false) y usamos la IP directa.
    """
    if TRUST_PROXY:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "?"


def _count(key: str, window: int) -> int:
    """Cuántos intentos tiene la clave dentro de la ventana de tiempo."""
    queue = _hits.get(key)
    if queue is None:
        return 0
    limit = time.monotonic() - window
    while queue and queue[0] < limit:  # quitamos los intentos caducados
        queue.popleft()
    if not queue:
        del _hits[key]  # sin esto, el diccionario crecería sin fin
        return 0
    return len(queue)


def _add(*keys: str) -> None:
    now = time.monotonic()
    for key in keys:
        _hits.setdefault(key, deque()).append(now)


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------
def login_blocked(account: str, ip: str) -> bool:
    return (
        _count(f"login:{account}|{ip}", LOGIN_WINDOW) >= MAX_FAILS_ACCOUNT_IP
        or _count(f"login:{account}", LOGIN_WINDOW) >= MAX_FAILS_ACCOUNT
        or _count(f"login-ip:{ip}", LOGIN_WINDOW) >= MAX_FAILS_IP
    )


def login_failed(account: str, ip: str) -> None:
    _add(f"login:{account}|{ip}", f"login:{account}", f"login-ip:{ip}")


def login_succeeded(account: str, ip: str) -> None:
    """Tras entrar bien, olvidamos los fallos de esa cuenta desde esa IP."""
    _hits.pop(f"login:{account}|{ip}", None)


# ---------------------------------------------------------------------------
# Registro
# ---------------------------------------------------------------------------
def signup_blocked(ip: str) -> bool:
    return _count(f"signup:{ip}", SIGNUP_WINDOW) >= MAX_SIGNUPS_IP


def signup_attempted(ip: str) -> None:
    _add(f"signup:{ip}")
