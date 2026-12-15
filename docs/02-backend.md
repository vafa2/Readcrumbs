# 2. El backend con FastAPI

El backend vive en `backend/app/`. Es un programa de Python que se queda escuchando peticiones HTTP.

## Los ficheros

| Fichero | Qué hace |
|---|---|
| `main.py` | Crea la app, conecta las rutas, añade las cabeceras de seguridad y la protección CSRF, y muestra la página 404. |
| `config.py` | Lee la configuración de las variables de entorno (`.env`). |
| `db.py` | Abre una conexión a Postgres por cada petición, crea las tablas al arrancar y aplica las migraciones que falten. |
| `schemas.py` | Define con Pydantic la forma de los datos que entran y salen. |
| `security.py` | Contraseñas (Argon2), sesiones y cookies. `current_user` exige sesión; `optional_user` la usa si la hay. |
| `ratelimit.py` | Límite de intentos de login fallidos. |
| `openlibrary.py` | Pide a Open Library lo más leído y los libros de cada etiqueta, con títulos en español cuando hay edición en español, y guarda las respuestas (en memoria y en la tabla `open_library_cache`). |
| `common.py` | Piezas que usan varias rutas: "hoy" en tu zona horaria, quiénes son tus amigos, la afinidad, las rachas y apuntar la actividad. |
| `routes/auth.py` | `/api/auth/...`: registro, entrar, salir, "quién soy", exportar y borrar la cuenta. |
| `routes/books.py` | `/api/books`: tu biblioteca. Añadir, cambiar estado y nota, apuntar por qué página vas, releer, reseñas. |
| `routes/trending.py` | Lo público de Inicio: `/api/trending` (lo más leído ahora) y `/api/subjects` (las etiquetas y sus libros). Mete en el catálogo los libros que llegan para que tengan ficha. |
| `routes/catalog.py` | Lo público: el ranking con nuestras notas, los géneros, los ánimos y la ficha de cualquier libro. |
| `routes/foryou.py` | "Para ti": la apuesta del día, libros según tu ánimo, "porque te gustó..." y "No me interesa". |
| `routes/friends.py` | Amigos: solicitudes, perfiles, buscar personas, rachas, actividad, "me gusta" y recomendaciones. |
| `routes/journal.py` | `/api/journal`: el diario de cada mes y tus citas. |
| `routes/stats.py` | Las cifras: resumen de la biblioteca, el reto anual y "Tu año en migas". |
| `routes/collections.py` | `/api/collections`: crear, renombrar y borrar colecciones y meter o sacar libros. |
| `routes/site.py` | Las páginas HTML, `robots.txt`, `sitemap.xml` y `/descargar`. |

Todas las rutas aparecen, con sus datos de entrada y salida, en http://localhost:8000/docs.

## Anatomía de una ruta

```python
@router.get("/books/{book_id}", response_model=LibraryEntry)
def get_book(book_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    return _fetch_entry(conn, user["id"], book_id)
```

- `@router.get(...)` es un **decorador**: le dice a FastAPI "cuando llegue un GET a esta ruta, llama a esta función".
- `{book_id}` en la ruta y `book_id: int` en la función: FastAPI saca el número de la URL y comprueba que es un entero.
- `Depends(current_user)` es una **dependencia**. Antes de ejecutar la función, FastAPI llama a `current_user`, que lee la cookie y busca la sesión. Si no hay sesión, responde 401 y la función ni se ejecuta.
- `Depends(get_conn)` es otra dependencia, que da una conexión a la base de datos y la cierra al terminar.
- `response_model=LibraryEntry`: FastAPI filtra y valida lo que devolvemos con ese esquema.

## Lo más leído ahora, desde Open Library

Mientras Readcrumbs tenga pocas cuentas, un ranking con nuestras notas saldría casi vacío. Por eso Inicio enseña lo que de verdad se está leyendo en [Open Library](https://openlibrary.org), una biblioteca abierta con millones de lectores. Su lista de *trending* mide cuánta gente marca cada libro como "leyendo", "quiero leerlo" o lo puntúa en el último día, semana, mes o año. Goodreads no tiene una API pública, así que Open Library es la fuente fiable y gratuita que queda.

`openlibrary.py` hace las peticiones desde el servidor con la librería estándar de Python (`urllib`) y se identifica con la cabecera `User-Agent`, como piden sus normas. Cada respuesta se guarda en memoria y en la tabla `open_library_cache` (migración 002):

1. Si la copia tiene menos de una hora, se usa tal cual.
2. Si es más antigua, se usa igualmente y en otro hilo (`threading.Thread`) se pide una nueva para la próxima visita. Así la página nunca espera, y si Open Library se cae seguimos enseñando la última lista.
3. Solo si no hay ninguna copia se espera a Open Library.

Las etiquetas (`TAGS`) son temas reales de Open Library (`subject_key:fantasy`, `subject_key:horror`...) con su nombre en español. "Más leídos" ordena por la actividad de las últimas 24 horas y "Mejor valorados" por nota, pero solo entre libros con al menos 25 notas, por la misma razón que existe la media bayesiana de abajo.

Cuando hay una edición en español, se usa su título ("Hábitos atómicos" en vez de "Atomic Habits"), salvo que parezca otro libro: una guía o un resumen, un título de longitud muy distinta o con otros números.

El ranking con las notas de Readcrumbs sigue en `catalog.py` (`/api/rankings`): el día que haya muchas cuentas, basta con que `inicio.js` vuelva a pedir esa ruta.

## Tres cálculos que merece la pena leer

**El ranking** (`catalog.py`, función `_ranking`). Si ordenáramos por la nota media, un libro con una sola nota de 5 ganaría a uno con cien notas y media 4,8. Por eso se usa una **media bayesiana**: a cada libro se le suman 3 notas "imaginarias" iguales a la media general.

```
puntuación = (notas · media_del_libro + 3 · media_general) / (notas + 3)
```

Con pocas notas un libro se queda cerca de la media, y solo sube cuando muchas personas coinciden. Las flechas de subida y bajada salen de comparar con el periodo anterior (esta semana contra la semana pasada).

**La afinidad** (`common.py`, función `affinities`). Para cada persona con la que compartes libros puntuados, se mira la diferencia media entre vuestras notas: si siempre ponéis lo mismo, la afinidad es del 100 %. Con uno o dos libros en común el número no es fiable, así que se acerca al 50 %, la misma idea que la media bayesiana. "Para ti" usa esa afinidad para que la nota de alguien con tus gustos pese más que la de un desconocido. No hay inteligencia artificial: son unas pocas reglas que se pueden leer y cambiar en `foryou.py`.

**Las rachas** (`common.py`, `streak_length` y `pair_streak`). Cada vez que apuntas por qué página vas se guarda una fila en `reading_log` con el día. Tu racha es cuántos días seguidos, contando hacia atrás desde hoy (o desde ayer, si hoy aún no has leído), tienen alguna fila. La racha con un amigo cuenta los días en los que **los dos** habéis leído. "Hoy" se calcula en la zona horaria de cada persona, para que leer a las 00:30 en Madrid cuente para el día correcto.

## SQL seguro

Nunca se mete un valor en el SQL con f-strings:

```python
# MAL: si tag fuera  x' OR '1'='1  devolvería datos de todo el mundo
conn.execute(f"SELECT * FROM tags WHERE name = '{tag}'")

# BIEN: psycopg manda el valor aparte y la base de datos nunca lo trata como SQL
conn.execute("SELECT * FROM tags WHERE name = %s", [tag])
```

Y **todas** las consultas de la biblioteca filtran por `user_id`. Esa es la regla que impide que una persona vea o cambie los libros de otra. Las rutas de amigos comprueban además que de verdad sois amigos (`are_friends`) antes de enseñar nada de la otra persona.

## Transacciones

`get_conn` usa `with psycopg.connect(...)`. Si la función termina bien, se hace `COMMIT`; si salta un error a mitad, se hace `ROLLBACK`. Por eso añadir un libro, que inserta en cinco tablas, es "todo o nada".

## La documentación automática

Con el servidor arrancado, abre http://localhost:8000/docs. Ahí aparecen todas las rutas, con qué datos esperan y qué devuelven, y puedes probarlas con el botón *Try it out*.

Sirve muy bien para probar el registro, el login y las rutas GET. Las rutas que cambian datos (POST, PATCH, PUT y DELETE) responderán 403 cuando ya tengas la sesión iniciada. Es la protección CSRF del capítulo 4 haciendo su trabajo: esas peticiones necesitan la cabecera `X-CSRF-Token`, que el frontend añade solo y que `/docs` no sabe añadir. Para probarlas, usa la propia web.
