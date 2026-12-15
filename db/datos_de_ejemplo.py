"""
Datos de ejemplo para probar Readcrumbs en TU ordenador.

Crea unas cuantas personas inventadas, amigas entre sí, con libros,
notas, ánimos, días de lectura, diario, rachas y recomendaciones, para
que todas las pantallas tengan algo que enseñar.

Cómo usarlo (con el entorno virtual activado y el servidor parado o no):

    python db/datos_de_ejemplo.py

Después entra en http://localhost:8000/entrar con:
    usuario: demo        contraseña: readcrumbs

Solo funciona contra una base de datos de "localhost": nunca toca la de
internet (Neon), aunque la tengas en el .env por error.
Si lo ejecutas dos veces, la segunda no hace nada (ya existe "demo").
"""

import random
import sys
from datetime import date, timedelta
from pathlib import Path

# Para poder importar el código del backend desde esta carpeta.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from backend.app.config import DATABASE_URL  # noqa: E402
from backend.app.db import ensure_schema  # noqa: E402
from backend.app.security import hash_password  # noqa: E402

if "localhost" not in DATABASE_URL and "127.0.0.1" not in DATABASE_URL:
    sys.exit("Esto solo se ejecuta contra una base de datos local (localhost).")

random.seed(7)          # misma "suerte" cada vez: los datos salen siempre iguales
TODAY = date.today()

PEOPLE = [
    ("demo", "Tú"), ("marta", "Marta"), ("lucia", "Lucía"), ("dani", "Dani"),
    ("paula", "Paula"), ("alex", "Álex"), ("sara", "Sara"), ("ines", "Inés"),
]

# (título, autores, año, páginas, género)
BOOKS = [
    ("Cien años de soledad", ["Gabriel García Márquez"], 1967, 471, "clasicos"),
    ("El infinito en un junco", ["Irene Vallejo"], 2019, 452, "ensayo"),
    ("Kokoro", ["Natsume Sōseki"], 1914, 264, "clasicos"),
    ("Klara y el sol", ["Kazuo Ishiguro"], 2021, 384, "ciencia-ficcion"),
    ("La sombra del viento", ["Carlos Ruiz Zafón"], 2001, 576, "misterio"),
    ("Pedro Páramo", ["Juan Rulfo"], 1955, 132, "clasicos"),
    ("Rayuela", ["Julio Cortázar"], 1963, 600, "novela"),
    ("Tokio blues", ["Haruki Murakami"], 1987, 384, "novela"),
    ("Kitchen", ["Banana Yoshimoto"], 1988, 152, "novela"),
    ("Nada", ["Carmen Laforet"], 1945, 288, "clasicos"),
    ("La campana de cristal", ["Sylvia Plath"], 1963, 288, "novela"),
    ("Las madres no", ["Katixa Agirre"], 2018, 232, "novela"),
    ("Patria", ["Fernando Aramburu"], 2016, 648, "novela"),
    ("El nombre de la rosa", ["Umberto Eco"], 1980, 672, "historica"),
    ("Orgullo y prejuicio", ["Jane Austen"], 1813, 432, "clasicos"),
    ("1984", ["George Orwell"], 1949, 352, "ciencia-ficcion"),
    ("Feria", ["Ana Iris Simón"], 2020, 216, "biografias"),
    ("La casa de los espíritus", ["Isabel Allende"], 1982, 400, "novela"),
    ("Los años", ["Annie Ernaux"], 2008, 256, "biografias"),
    ("El extranjero", ["Albert Camus"], 1942, 128, "clasicos"),
    ("Los restos del día", ["Kazuo Ishiguro"], 1989, 288, "novela"),
    ("La metamorfosis", ["Franz Kafka"], 1915, 96, "clasicos"),
    ("Intermezzo", ["Sally Rooney"], 2024, 448, "novela"),
    ("Fortunata y Jacinta", ["Benito Pérez Galdós"], 1887, 1104, "clasicos"),
    ("Don Quijote de la Mancha", ["Miguel de Cervantes"], 1605, 1376, "clasicos"),
    ("El Hobbit", ["J. R. R. Tolkien"], 1937, 312, "fantasia"),
    ("Kafka en la orilla", ["Haruki Murakami"], 2002, 592, "novela"),
    ("After Dark", ["Haruki Murakami"], 2004, 224, "novela"),
    ("Sapiens", ["Yuval Noah Harari"], 2011, 496, "divulgacion"),
    ("Poeta en Nueva York", ["Federico García Lorca"], 1940, 176, "poesia"),
    ("Persépolis", ["Marjane Satrapi"], 2000, 352, "comic"),
    ("La tregua", ["Mario Benedetti"], 1960, 192, "novela"),
    ("Drácula", ["Bram Stoker"], 1897, 512, "terror"),
    ("Los pilares de la Tierra", ["Ken Follett"], 1989, 1040, "historica"),
]

MOODS = ["lento", "engancha", "ligero", "llorar", "pensar", "divertido", "melancolico", "reconfortante", "inquietante"]
MOOD_HINT = {
    "clasicos": ["lento", "pensar", "melancolico"], "novela": ["melancolico", "pensar", "engancha"],
    "ensayo": ["pensar", "lento"], "misterio": ["engancha", "inquietante"], "ciencia-ficcion": ["pensar", "inquietante"],
    "historica": ["engancha", "lento"], "biografias": ["pensar", "reconfortante"], "fantasia": ["engancha", "reconfortante"],
    "divulgacion": ["pensar"], "poesia": ["lento", "llorar"], "comic": ["ligero", "llorar"], "terror": ["inquietante", "engancha"],
}


def run() -> None:
    ensure_schema()
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        if conn.execute("SELECT 1 FROM users WHERE username = 'demo'").fetchone():
            print("Los datos de ejemplo ya están cargados.")
            return
        password = hash_password("readcrumbs")
        users = {}
        for username, name in PEOPLE:
            users[username] = conn.execute(
                """INSERT INTO users (email, username, display_name, password_hash)
                   VALUES (%s, %s, %s, %s) RETURNING id""",
                [f"{username}@ejemplo.invalid", username, name, password],
            ).fetchone()["id"]

        books = {}
        for title, authors, year, pages, genre in BOOKS:
            book_id = conn.execute(
                "INSERT INTO books (title, published_year, pages, genre) VALUES (%s, %s, %s, %s) RETURNING id",
                [title, year, pages, genre],
            ).fetchone()["id"]
            for name in authors:
                author_id = conn.execute(
                    """INSERT INTO authors (name) VALUES (%s)
                       ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name RETURNING id""",
                    [name],
                ).fetchone()["id"]
                conn.execute("INSERT INTO book_authors VALUES (%s, %s)", [book_id, author_id])
            books[title] = (book_id, pages, genre)

        # Cada persona tiene su biblioteca: unos leídos con nota, alguno a medias...
        titles = list(books)
        for username, uid in users.items():
            mine = random.sample(titles, 22 if username == "demo" else random.randint(12, 20))
            for i, title in enumerate(mine):
                book_id, pages, genre = books[title]
                roll = random.random()
                if username == "demo":
                    status = ("leyendo" if i < 2 else "quiero_leer" if i < 10 else
                              "abandonado" if i == 10 else "leido")
                else:
                    status = "leyendo" if i == 0 else "quiero_leer" if roll < .25 else "leido"
                rating = None
                finished = started = None
                rated_at = None
                current = None
                if status == "leido":
                    finished = TODAY - timedelta(days=random.randint(0, 330))
                    started = finished - timedelta(days=random.randint(4, 30))
                    base = 4.2 if genre in ("clasicos", "novela") else 3.8
                    rating = min(5, max(1, round((base + random.uniform(-1.2, 1)) * 2) / 2))
                    rated_at = TODAY - timedelta(days=random.choice([0, 1, 2, 3, 5, 8, 12, 20, 40, 90, 200]))
                elif status == "leyendo":
                    started = TODAY - timedelta(days=random.randint(5, 20))
                    current = random.randint(30, pages - 20)
                elif status == "abandonado":
                    started = TODAY - timedelta(days=60)
                conn.execute(
                    """INSERT INTO user_books (user_id, book_id, status, rating, started_at, finished_at,
                                               current_page, rated_at, added_at, updated_at)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now() - %s * interval '1 day', now() - %s * interval '1 hour')""",
                    [uid, book_id, status, rating, started, finished, current, rated_at,
                     random.randint(1, 300), i * 5],
                )
                if status == "leido":
                    for mood in random.sample(MOOD_HINT.get(genre, MOODS), k=min(2, len(MOOD_HINT.get(genre, MOODS)))):
                        conn.execute("INSERT INTO user_book_moods VALUES (%s, %s, %s)", [uid, book_id, mood])

        # Todos amigos de "demo" (menos Inés, que te ha enviado una solicitud).
        me = users["demo"]
        for username, uid in users.items():
            if username in ("demo", "ines"):
                continue
            conn.execute(
                """INSERT INTO friendships (requester_id, addressee_id, status, accepted_at)
                   VALUES (%s, %s, 'aceptada', now())""",
                [me, uid],
            )
        conn.execute("INSERT INTO friendships (requester_id, addressee_id) VALUES (%s, %s)", [users["ines"], me])
        conn.execute(
            """INSERT INTO friendships (requester_id, addressee_id, status, accepted_at)
               VALUES (%s, %s, 'aceptada', now())""",
            [users["marta"], users["lucia"]],
        )

        # Días de lectura: "demo" lee casi todos los días; Marta también.
        for username, uid in users.items():
            reading = conn.execute(
                "SELECT book_id, current_page FROM user_books WHERE user_id = %s AND status = 'leyendo'", [uid]
            ).fetchall()
            # Vamos hacia atrás desde hoy: lo que leíste un día termina donde
            # empieza lo del día siguiente, así las páginas cuadran.
            pagina = {b["book_id"]: b["current_page"] or 50 for b in reading}
            terminados = conn.execute(
                """SELECT ub.book_id, b.pages AS current_page FROM user_books ub JOIN books b ON b.id = ub.book_id
                   WHERE ub.user_id = %s AND ub.status = 'leido' AND b.pages IS NOT NULL
                   ORDER BY ub.finished_at DESC NULLS LAST""",
                [uid],
            ).fetchall()
            for back in range(40):
                day = TODAY - timedelta(days=back)
                chance = {"demo": .95, "marta": .97, "lucia": .9}.get(username, .55)
                if username == "demo" and back in (9, 17):
                    continue  # un par de días sin leer, para que el calendario tenga huecos
                if back == 0 and username == "demo":
                    continue  # hoy aún no has leído: "te toca a ti"
                if random.random() > chance or not reading:
                    continue
                book = random.choice(reading)
                if pagina[book["book_id"]] <= 0:
                    # Ese ya lo "empezaste" antes: tiramos de los que terminaste.
                    vivos = [b for b in reading if pagina[b["book_id"]] > 0]
                    if not vivos and terminados:
                        anterior = terminados.pop(0)
                        reading.append(anterior)
                        pagina[anterior["book_id"]] = anterior["current_page"]
                        vivos = [anterior]
                    if not vivos:
                        continue
                    book = vivos[0]
                to_page = pagina[book["book_id"]]
                from_page = max(0, to_page - random.randint(12, 45))
                pagina[book["book_id"]] = from_page
                conn.execute(
                    """INSERT INTO reading_log (user_id, book_id, day, pages, from_page, to_page, minutes)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                    [uid, book["book_id"], day, to_page - from_page, from_page, to_page,
                     random.choice([None, 30, 45, 50, 60])],
                )

        # Una racha con Marta y otra con Lucía, y Dani quiere leer contigo.
        def streak(a, b, book, since):
            conn.execute(
                """INSERT INTO streaks (user_a, user_b, book_id, started_on, created_by)
                   VALUES (%s, %s, %s, %s, %s)""",
                [min(a, b), max(a, b), book, since, a],
            )
        demo_reading = conn.execute(
            "SELECT book_id FROM user_books WHERE user_id = %s AND status = 'leyendo'", [me]
        ).fetchall()
        streak(me, users["marta"], demo_reading[0]["book_id"], TODAY - timedelta(days=30))
        streak(me, users["lucia"], None, TODAY - timedelta(days=8))

        # Diario y citas.
        notas = ["Me encanta cómo lo raro se vuelve doméstico. Apunto para releer este capítulo.",
                 "Todo pasa en silencio y aun así no puedo dejar de leer."]
        for book, texto in zip(demo_reading, notas):
            conn.execute(
                """INSERT INTO journal_entries (user_id, book_id, kind, body, page, day)
                   VALUES (%s, %s, 'nota', %s, NULL, %s)""",
                [me, book["book_id"], texto, TODAY - timedelta(days=1)],
            )
        conn.execute(
            """INSERT INTO journal_entries (user_id, book_id, kind, body, page, day)
               VALUES (%s, %s, 'cita', %s, 58, %s)""",
            [me, books["Tokio blues"][0],
             "Si solo lees los libros que todo el mundo está leyendo, solo puedes pensar lo que todo el mundo está pensando.",
             TODAY - timedelta(days=2)],
        )
        conn.execute("INSERT INTO reading_goals VALUES (%s, %s, 40)", [me, TODAY.year])

        # Colecciones.
        mine_read = conn.execute(
            "SELECT book_id FROM user_books WHERE user_id = %s ORDER BY book_id", [me]
        ).fetchall()
        for name, chunk in (("Verano", mine_read[0:5]), ("Clásicos pendientes", mine_read[5:9]), ("Japón", mine_read[9:12])):
            cid = conn.execute("INSERT INTO collections (user_id, name) VALUES (%s, %s) RETURNING id",
                               [me, name]).fetchone()["id"]
            for b in chunk:
                conn.execute("INSERT INTO collection_books (collection_id, user_id, book_id) VALUES (%s, %s, %s)",
                             [cid, me, b["book_id"]])

        # Reseñas (una con spoilers) y actividad de los amigos.
        for username in ("marta", "lucia", "paula", "dani", "alex", "sara"):
            uid = users[username]
            rows = conn.execute(
                """SELECT book_id, status, rating FROM user_books WHERE user_id = %s
                   ORDER BY updated_at DESC LIMIT 4""",
                [uid],
            ).fetchall()
            for n, r in enumerate(rows):
                kind = {"leido": "termina", "leyendo": "empieza", "quiero_leer": "quiere"}[r["status"]]
                conn.execute(
                    """INSERT INTO activity (user_id, book_id, kind, rating, created_at)
                       VALUES (%s, %s, %s, %s, now() - %s * interval '1 hour')""",
                    [uid, r["book_id"], kind, r["rating"], random.randint(1, 70)],
                )
                if r["status"] == "leido" and n < 2:
                    spoiler = username == "lucia"
                    body = ("Lo que pasa en la segunda parte me dejó helada, sobre todo cuando confiesa en la carta que..."
                            if spoiler else "Se lee en voz baja. Como una habitación con la luz apagada: sabes que hay alguien dentro.")
                    conn.execute(
                        "INSERT INTO reviews (user_id, book_id, body, spoiler) VALUES (%s, %s, %s, %s)",
                        [uid, r["book_id"], body, spoiler],
                    )
                    conn.execute(
                        """INSERT INTO activity (user_id, book_id, kind, rating, detail, created_at)
                           VALUES (%s, %s, 'resena', %s, %s, now() - interval '3 hours')""",
                        [uid, r["book_id"], r["rating"], None if spoiler else body],
                    )
        for username, title, message in (("marta", "Kitchen", "Es como Kokoro pero más dulce. Te va a encantar."),
                                         ("lucia", "Orgullo y prejuicio", "Para cuando necesites algo que abrace.")):
            conn.execute(
                "INSERT INTO recommendations (from_user, to_user, book_id, message) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                [users[username], me, books[title][0], message],
            )
    print("Listo. Entra con el usuario «demo» y la contraseña «readcrumbs».")


if __name__ == "__main__":
    run()
