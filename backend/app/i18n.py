"""
Idiomas del servidor: español (el de siempre) e inglés.

La mayoría de los textos de la app están en el frontend (assets/js/i18n.js),
pero el servidor también escribe algunos: los mensajes de error ("Ese
nombre de usuario ya está cogido") y los motivos de Para ti ("Es de
**Murakami**, y te gustó lo que leíste suyo").

Cómo sabe el servidor en qué idioma contestar:
  1. El frontend manda en cada petición la cabecera X-Idioma: es | en.
  2. Si no llega (por ejemplo, al descargar un archivo con un enlace),
     mira la cookie readcrumbs_idioma, que guarda la misma elección.
  3. Si tampoco, español.

Un middleware de main.py lo apunta al principio de cada petición en
`_current` (una ContextVar: una variable que tiene un valor distinto en
cada petición, aunque se atiendan varias a la vez). Luego cualquier parte
del código llama a t("texto en español") y recibe el texto en el idioma
de esa petición.

Para añadir un texto nuevo: escríbelo en español dentro de t(...) y pon
su traducción en EN, con el texto en español como clave. Si falta la
traducción, se ve en español (mejor eso que un hueco).
"""

from contextvars import ContextVar

LANGUAGES = ("es", "en")
LANGUAGE_COOKIE = "readcrumbs_idioma"
_current: ContextVar[str] = ContextVar("language", default="es")


def set_language(value: str | None) -> None:
    _current.set(value if value in LANGUAGES else "es")


def current_language() -> str:
    return _current.get()


def set_language_cookie(response, value: str) -> None:
    """
    Guarda el idioma en una cookie que dura un año. No es secreta (no
    lleva datos de la sesión), así que JavaScript también puede leerla.
    """
    response.set_cookie(LANGUAGE_COOKIE, value if value in LANGUAGES else "es",
                        max_age=60 * 60 * 24 * 365, path="/", samesite="lax")


def language_from(header: str | None, cookie: str | None) -> str:
    for value in (header, cookie):
        if value and value.lower()[:2] in LANGUAGES:
            return value.lower()[:2]
    return "es"


def t(text: str, **values) -> str:
    """
    t("Hola, {nombre}", nombre="Vane") → "Hola, Vane" o "Hello, Vane".
    Los {huecos} se rellenan después de traducir.
    """
    if _current.get() == "en":
        text = EN.get(text, text)
    return text.format(**values) if values else text


# Los textos del servidor en inglés. La clave es el texto en español.
EN = {
    # Cuentas y sesión
    "El registro está cerrado ahora mismo": "Sign-ups are closed right now",
    "Demasiadas cuentas nuevas desde aquí. Prueba dentro de un rato.": "Too many new accounts from here. Try again in a while.",
    "Ya hay una cuenta con ese email": "There's already an account with that email",
    "Ese nombre de usuario ya está cogido": "That username is already taken",
    "Demasiados intentos. Espera unos minutos y vuelve a probar.": "Too many attempts. Wait a few minutes and try again.",
    "Email o contraseña incorrectos": "Wrong email or password",
    "Zona horaria desconocida": "Unknown time zone",
    "La contraseña no es correcta": "That password isn't right",
    "La contraseña actual no es correcta": "Your current password isn't right",
    "La contraseña nueva tiene que ser distinta de la actual": "Your new password has to be different from the current one",
    "Necesitas iniciar sesión": "You need to sign in",
    "Falta el token CSRF o no coincide": "Missing or mismatched CSRF token",
    # Libros y biblioteca
    "Ese libro no existe": "That book doesn't exist",
    "Ese libro no está en tu biblioteca": "That book isn't in your library",
    "Ese libro ya está en tu biblioteca": "That book is already in your library",
    "Ese género no existe": "That genre doesn't exist",
    "Alguna etiqueta de ánimo no existe": "One of those mood tags doesn't exist",
    "Este libro tiene {paginas} páginas": "This book has {paginas} pages",
    "Solo puedes releer un libro que ya has terminado o dejado": "You can only reread a book you've finished or put down",
    # Colecciones
    "Esa colección no existe": "That collection doesn't exist",
    "Ya tienes una colección con ese nombre": "You already have a collection with that name",
    # Amigos
    "No hay nadie con ese nombre de usuario": "There's no one with that username",
    "Esa eres tú": "That's you",
    "No encontramos a esa persona entre tus amigos": "We couldn't find that person among your friends",
    "Solo puedes hacer rachas con tus amigos": "You can only start streaks with your friends",
    "No encontramos eso": "We couldn't find that",
    "Solo puedes recomendar libros a tus amigos": "You can only recommend books to your friends",
    # Diario y cifras
    "Mes no válido": "Invalid month",
    "No puedes escribir en el diario de un día que aún no ha llegado": "You can't write in your journal for a day that hasn't come yet",
    "Año no válido": "Invalid year",
    # Lo más leído
    "Open Library no responde ahora mismo. Vuelve a probar en un rato.": "Open Library isn't responding right now. Try again in a while.",
    "Esa etiqueta no existe": "That tag doesn't exist",
    # Para ti: los motivos (lo que va entre ** sale en negrita)
    "Es de **{autor}**, y te gustó lo que leíste suyo": "It's by **{autor}**, and you liked what you read of theirs",
    " y ": " and ",
    "Te gustaron {titulos}, también de {genero}": "You liked {titulos}, also {genero}",
    "Te gustó {titulos}, también de {genero}": "You liked {titulos}, also {genero}",
    "La gente lo describe como «{animo}», como muchos que te gustaron": "People call it “{animo}”, like many you've enjoyed",
    "**{amigo}** le dio {migas} migas y coincidís en un {afinidad} %": "**{amigo}** gave it {migas} crumbs and you two match {afinidad}%",
    "**{amigo}** te lo ha recomendado": "**{amigo}** recommended it to you",
    "Lo valoran con un {media} de media quienes lo han leído": "Readers give it {media} on average",
    "Bien valorado": "Well rated",
}


# Nombres de géneros, ánimos y etiquetas. En la base de datos (y en
# openlibrary.TAGS) están en español; aquí, su nombre en inglés por slug.
GENRES_EN = {
    "biografias": "Biographies and memoirs",
    "ciencia-ficcion": "Science fiction",
    "clasicos": "Classics",
    "comic": "Comics and manga",
    "divulgacion": "Popular science",
    "ensayo": "Essays",
    "fantasia": "Fantasy",
    "historica": "Historical fiction",
    "juvenil": "Young adult",
    "misterio": "Mystery and thriller",
    "novela": "Fiction",
    "poesia": "Poetry",
    "romantica": "Romance",
    "terror": "Horror",
}

MOODS_EN = {
    "divertido": "Funny",
    "engancha": "Can't put it down",
    "inquietante": "Unsettling",
    "lento": "Slow read",
    "ligero": "Light",
    "llorar": "A good cry",
    "melancolico": "Melancholic",
    "pensar": "Thought-provoking",
    "reconfortante": "Comforting",
}

TAGS_EN = {
    "fantasia": "Fantasy",
    "romantica": "Romance",
    "thriller": "Thriller and mystery",
    "ciencia-ficcion": "Science fiction",
    "terror": "Horror",
    "historica": "Historical fiction",
    "clasicos": "Classics",
    "juvenil": "Young adult",
    "crecimiento": "Self-help",
    "biografias": "Biographies",
    "poesia": "Poetry",
    "filosofia": "Philosophy",
}


def _by_slug(table: dict, slug: str | None, name: str) -> str:
    """El nombre en el idioma de la petición; si no está, el de la base de datos."""
    if _current.get() == "en" and slug in table:
        return table[slug]
    return name


def genre_name(slug: str | None, name: str) -> str:
    return _by_slug(GENRES_EN, slug, name)


def mood_name(slug: str | None, name: str) -> str:
    return _by_slug(MOODS_EN, slug, name)


def tag_name(slug: str | None, name: str) -> str:
    return _by_slug(TAGS_EN, slug, name)
