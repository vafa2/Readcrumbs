"""
Esquemas de datos con Pydantic.

Cada clase describe la FORMA de los datos que entran o salen de la API.
FastAPI los usa para tres cosas a la vez:
  1. Validar lo que llega: si alguien manda rating=7, responde con un
     error 422 antes de que llegue a la base de datos.
  2. Convertir tipos: el texto "2026-12-01" se convierte en un `date`.
  3. Documentar: aparecen en la página automática http://localhost:8000/docs
"""

from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, EmailStr, Field


class ReadingStatus(str, Enum):
    """Los mismos tres valores que el ENUM reading_status de Postgres."""
    quiero_leer = "quiero_leer"
    leyendo = "leyendo"
    leido = "leido"


# ---------------------------------------------------------------------------
# Cuentas
# ---------------------------------------------------------------------------
class SignupIn(BaseModel):
    email: EmailStr                         # EmailStr comprueba que parece un email
    username: str = Field(pattern=r"^[a-zA-Z0-9_.]{3,30}$")
    display_name: str | None = Field(default=None, max_length=60)  # si no llega, usamos el username
    password: str = Field(min_length=8, max_length=200)


class LoginIn(BaseModel):
    email: str                              # aceptamos email o nombre de usuario
    password: str


class DeleteAccountIn(BaseModel):
    password: str


class UserOut(BaseModel):
    """Lo que la API cuenta de un usuario. Nunca incluye password_hash."""
    id: int
    email: str
    username: str
    display_name: str
    created_at: datetime


# ---------------------------------------------------------------------------
# Libros
# ---------------------------------------------------------------------------
class BookCreate(BaseModel):
    """Lo que el frontend envía para añadir un libro."""
    title: str = Field(min_length=1, max_length=300)
    authors: list[str] = Field(min_length=1, description="Al menos un autor")
    tags: list[str] = []
    published_year: int | None = Field(default=None, ge=0, le=2100)
    pages: int | None = Field(default=None, gt=0, lt=100_000)
    isbn: str | None = Field(default=None, max_length=20)
    cover_url: str | None = Field(default=None, max_length=500)
    status: ReadingStatus = ReadingStatus.quiero_leer


class LibraryUpdate(BaseModel):
    """
    Cambios en tu relación con un libro. Todos los campos son opcionales:
    solo se actualizan los que vengan en la petición (por eso usamos
    PATCH, que significa "modificar una parte").
    """
    status: ReadingStatus | None = None
    rating: int | None = Field(default=None, ge=1, le=5)
    started_at: date | None = None
    finished_at: date | None = None
    tags: list[str] | None = None


class ReviewIn(BaseModel):
    body: str = Field(max_length=20_000)    # texto vacío = borrar la reseña


class LibraryEntry(BaseModel):
    """Una fila de la vista `library`: lo que devuelve la API al listar."""
    book_id: int
    title: str
    authors: str | None
    tags: str | None
    published_year: int | None
    pages: int | None
    cover_url: str | None
    status: ReadingStatus
    rating: int | None
    started_at: date | None
    finished_at: date | None
    added_at: datetime
    review: str | None
