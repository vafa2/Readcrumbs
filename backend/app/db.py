"""
Conexión con la base de datos.

Usamos psycopg, la librería estándar para hablar con Postgres desde Python.
Escribimos SQL "a mano" (sin ORM) a propósito: así ves exactamente qué
consultas se ejecutan y practicas el SQL que ya conoces.

Un ORM (como SQLAlchemy) es una librería que traduce clases de Python a
tablas y genera el SQL por ti. Es útil en proyectos grandes, pero esconde
lo que pasa por debajo, así que lo dejamos para más adelante.
"""

from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from .config import DATABASE_URL

SCHEMA_FILE = Path(__file__).resolve().parents[2] / "db" / "schema.sql"


def get_conn():
    """
    Abre una conexión para UNA petición HTTP y la cierra al terminar.

    FastAPI llama a esta función por nosotros gracias a `Depends(get_conn)`
    (lo verás en las rutas). Es lo que se llama "inyección de dependencias":
    la ruta declara "necesito una conexión" y FastAPI se la proporciona.

    `with psycopg.connect(...)` hace dos cosas al salir del bloque:
      - si todo fue bien, hace COMMIT (guarda los cambios);
      - si hubo un error, hace ROLLBACK (deshace los cambios).
    `row_factory=dict_row` hace que cada fila llegue como un diccionario
    {"title": "...", "rating": 5} en vez de una tupla ("...", 5).
    """
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        yield conn


def ensure_schema() -> None:
    """
    Crea las tablas si la base de datos está vacía.

    Se ejecuta una vez, al arrancar el servidor. Así, cuando publiques la
    web con una base de datos nueva, no tienes que crear las tablas a mano.
    `to_regclass('users')` devuelve NULL si la tabla users no existe.
    """
    with psycopg.connect(DATABASE_URL) as conn:
        exists = conn.execute("SELECT to_regclass('public.users') IS NOT NULL").fetchone()[0]
        if not exists:
            conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
