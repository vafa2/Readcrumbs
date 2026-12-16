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
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field


class ReadingStatus(str, Enum):
    """Los mismos valores que el ENUM reading_status de Postgres."""
    quiero_leer = "quiero_leer"
    leyendo = "leyendo"
    leido = "leido"
    abandonado = "abandonado"


# Una nota va de medio en medio punto: 0.5, 1, 1.5 ... 5.
# `multiple_of=0.5` hace que Pydantic rechace un 4.3 con un error 422.
Rating = Annotated[float, Field(ge=0.5, le=5, multiple_of=0.5)]

# Zona horaria tal y como la da el navegador ("Europe/Madrid").
TimeZone = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_+\-/]+$")]


# ---------------------------------------------------------------------------
# Cuentas
# ---------------------------------------------------------------------------
class SignupIn(BaseModel):
    email: EmailStr                         # EmailStr comprueba que parece un email
    username: str = Field(pattern=r"^[a-zA-Z0-9_.]{3,30}$")
    display_name: str | None = Field(default=None, max_length=60)  # si no llega, usamos el username
    password: str = Field(min_length=8, max_length=200)
    time_zone: TimeZone | None = None


class LoginIn(BaseModel):
    email: str                              # aceptamos email o nombre de usuario
    password: str
    time_zone: TimeZone | None = None


class DeleteAccountIn(BaseModel):
    password: str


Language = Literal["es", "en"]


class MeUpdate(BaseModel):
    """
    Lo que puedes cambiar de tu cuenta sin contraseña (desde Ajustes).
    Todo es opcional: solo se cambia lo que llega.
    """
    display_name: str | None = Field(default=None, min_length=1, max_length=60)
    username: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_.]{3,30}$")
    time_zone: TimeZone | None = None
    language: Language | None = None
    library_visibility: Literal["amigos", "yo"] | None = None
    show_reading: bool | None = None
    discoverable: bool | None = None


class PasswordChange(BaseModel):
    """Para cambiar la contraseña hay que escribir la actual."""
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=200)


class UserOut(BaseModel):
    """Lo que la API cuenta de un usuario. Nunca incluye password_hash."""
    id: int
    email: str
    username: str
    display_name: str
    time_zone: str
    created_at: datetime
    language: Language = "es"
    library_visibility: str = "amigos"
    show_reading: bool = True
    discoverable: bool = True


# ---------------------------------------------------------------------------
# Libros
# ---------------------------------------------------------------------------
class BookCreate(BaseModel):
    """Lo que el frontend envía para añadir un libro."""
    title: str = Field(min_length=1, max_length=300)
    # Su título en inglés, si viene del buscador de Open Library y lo tiene.
    title_en: str | None = Field(default=None, max_length=300)
    authors: list[Annotated[str, Field(max_length=200)]] = Field(min_length=1, max_length=10)
    tags: list[Annotated[str, Field(max_length=40)]] = Field(default=[], max_length=20)
    published_year: int | None = Field(default=None, ge=0, le=2100)
    pages: int | None = Field(default=None, gt=0, lt=100_000)
    isbn: str | None = Field(default=None, max_length=20)
    cover_url: str | None = Field(default=None, max_length=500)
    # Clave de la obra en Open Library: "/works/OL45883W".
    ol_key: str | None = Field(default=None, max_length=40, pattern=r"^/works/OL\d+W$")
    genre: str | None = Field(default=None, max_length=40)
    status: ReadingStatus = ReadingStatus.quiero_leer


class LibraryUpdate(BaseModel):
    """
    Cambios en tu relación con un libro. Todos los campos son opcionales:
    solo se actualizan los que vengan en la petición (por eso usamos
    PATCH, que significa "modificar una parte").
    """
    status: ReadingStatus | None = None
    rating: Rating | None = None
    current_page: int | None = Field(default=None, ge=0, lt=100_000)
    started_at: date | None = None
    finished_at: date | None = None
    tags: list[Annotated[str, Field(max_length=40)]] | None = Field(default=None, max_length=20)
    moods: list[str] | None = Field(default=None, max_length=3)   # como mucho 3 etiquetas de ánimo
    genre: str | None = Field(default=None, max_length=40)        # el género es del libro, para todos


class ReviewIn(BaseModel):
    body: str = Field(max_length=20_000)    # texto vacío = borrar la reseña
    spoiler: bool = False


class ProgressIn(BaseModel):
    """"Actualizar página": por qué página vas y, si quieres, cuánto rato has leído."""
    page: int = Field(ge=0, lt=100_000)
    minutes: int | None = Field(default=None, ge=1, le=1440)


class LibraryEntry(BaseModel):
    """Una fila de la vista `library`: lo que devuelve la API al listar."""
    book_id: int
    title: str
    authors: str | None
    tags: str | None
    moods: list[str]
    published_year: int | None
    pages: int | None
    cover_url: str | None
    isbn: str | None
    ol_key: str | None
    genre: str | None
    status: ReadingStatus
    rating: float | None
    current_page: int | None
    started_at: date | None
    finished_at: date | None
    added_at: datetime
    updated_at: datetime
    review: str | None
    review_spoiler: bool | None
    times_read_before: int
    title_en: str | None = None             # título en inglés, si lo hay


# ---------------------------------------------------------------------------
# Diario, reto y colecciones
# ---------------------------------------------------------------------------
class JournalIn(BaseModel):
    kind: Literal["nota", "cita"]
    body: str = Field(min_length=1, max_length=5000)
    book_id: int | None = None
    page: int | None = Field(default=None, gt=0, lt=100_000)
    day: date | None = None                 # si no llega, hoy


class GoalIn(BaseModel):
    year: int = Field(ge=2000, le=2100)
    goal: int = Field(ge=1, le=1000)


class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


# ---------------------------------------------------------------------------
# Amigos
# ---------------------------------------------------------------------------
class FriendRequestIn(BaseModel):
    username: str = Field(min_length=3, max_length=30)


class StreakIn(BaseModel):
    friend_id: int
    book_id: int | None = None


class RecommendationIn(BaseModel):
    friend_id: int
    book_id: int
    message: str | None = Field(default=None, max_length=280)
