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
MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "db" / "migraciones"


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
    Deja la base de datos al día. Se ejecuta una vez, al arrancar.

    1. Si la base de datos está vacía, crea las tablas de schema.sql.
       `to_regclass('users')` devuelve NULL si la tabla users no existe.
    2. Aplica, en orden, las migraciones de db/migraciones que todavía no
       se hayan aplicado (ver _apply_migrations).

    Así, cuando publiques la web con una base de datos nueva, o cuando
    añadamos tablas, no tienes que tocar nada a mano.
    """
    with psycopg.connect(DATABASE_URL) as conn:
        exists = conn.execute("SELECT to_regclass('public.users') IS NOT NULL").fetchone()[0]
        if not exists:
            conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
    _apply_migrations()


def _apply_migrations() -> None:
    """
    Ejecuta los ficheros db/migraciones/NNN_*.sql que falten.

    La tabla schema_migrations guarda el nombre de cada migración ya
    aplicada. Cada fichero va en su propia transacción (`conn.transaction()`):
    si una falla, se deshace entera y el servidor no arranca, para que
    nunca quede una base de datos a medio cambiar.

    pg_advisory_xact_lock es un "candado" de Postgres: si arrancaran dos
    servidores a la vez, el segundo espera a que el primero termine en vez
    de aplicar la misma migración dos veces.
    """
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS schema_migrations (
                   name       TEXT PRIMARY KEY,
                   applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
               )"""
        )
        conn.commit()
        for file in files:
            with conn.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(4242)")
                done = conn.execute(
                    "SELECT 1 FROM schema_migrations WHERE name = %s", [file.name]
                ).fetchone()
                if done:
                    continue
                conn.execute(file.read_text(encoding="utf-8"))
                conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", [file.name])
                print(f"Migración aplicada: {file.name}")
