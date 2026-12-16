# 2. El backend con FastAPI

El backend vive en `backend/app/`. Es un programa de Python que se queda escuchando peticiones HTTP.

## Los ficheros

| Fichero | Qué hace |
|---|---|
| `main.py` | Crea la app, conecta las rutas, añade las cabeceras de seguridad y la protección CSRF, y muestra la página 404. |
| `i18n.py` | El idioma de cada petición (inglés o español) y los textos en inglés de los mensajes, géneros, ánimos y etiquetas. |
| `googlebooks.py` | Busca en Google Books la sinopsis de la edición en español de un libro y la guarda (tabla `book_synopses`). |
| `importer.py` | El "buscador de portadas": un hilo que busca en Open Library los libros importados de Goodreads y les pone portada, clave, páginas y género. |
| `config.py` | Lee la configuración de las variables de entorno (`.env`). |
| `db.py` | Abre una conexión a Postgres por cada petición, crea las tablas al arrancar y aplica las migraciones que falten. |
| `schemas.py` | Define con Pydantic la forma de los datos que entran y salen. |
| `security.py` | Contraseñas (Argon2), sesiones y cookies. `current_user` exige sesión; `optional_user` la usa si la hay. |
| `ratelimit.py` | Límite de intentos de login fallidos. |
| `openlibrary.py` | Pide a Open Library lo más leído y los libros de cada etiqueta, con títulos en tu idioma cuando hay edición en ese idioma, y guarda las respuestas (en memoria y en la tabla `open_library_cache`). Un hilo, el "preparador", las tiene listas de antemano con sus portadas. |
| `recommender.py` | El motor de recomendaciones de Para ti: compara los temas, autores y series de tus libros con los de cada candidato (ver "El motor de recomendaciones", abajo). |
| `covers.py` | Las portadas: las descarga de Open Library una sola vez, las guarda en la tabla `covers` y las tiene en memoria para servirlas al momento. |
| `common.py` | Piezas que usan varias rutas: "hoy" en tu zona horaria, quiénes son tus amigos, la afinidad, las rachas y apuntar la actividad. |
| `routes/auth.py` | `/api/auth/...`: registro, entrar, salir, "quién soy", cambiar tus ajustes (`PATCH /me`), comprobar si un nombre de usuario está libre, cambiar la contraseña, exportar y borrar la cuenta. |
| `routes/books.py` | `/api/books`: tu biblioteca. Añadir, cambiar estado y nota, apuntar por qué página vas, releer, reseñas. |
| `routes/trending.py` | Lo público de Inicio: `/api/trending` (lo más leído ahora) y `/api/subjects` (las etiquetas y sus libros). Mete en el catálogo los libros que llegan para que tengan ficha. |
| `routes/covers.py` | `/portadas/123-M.jpg`: la portada 123 de Open Library, servida por nosotros y guardada un año en el navegador. |
| `routes/imports.py` | `/api/import/goodreads`: guarda en tu biblioteca los libros del fichero de Goodreads, de 100 en 100. |
| `routes/catalog.py` | Lo público: el ranking con nuestras notas, los géneros, los ánimos y la ficha de cualquier libro. |
| `routes/foryou.py` | "Para ti": la apuesta del día, "También te pueden gustar", "Más de autores que te gustan", libros según tu ánimo, "porque te gustó..." y "No me interesa". Lo calcula `recommender.py`. |
| `routes/friends.py` | Amigos: solicitudes, perfiles, buscar personas, rachas, actividad, "me gusta" y recomendaciones. |
| `routes/journal.py` | `/api/journal`: el diario de cada mes y tus citas. |
| `routes/stats.py` | Las cifras: resumen de la biblioteca, el reto anual y "Tu año en migas". |
| `routes/collections.py` | `/api/collections`: crear, renombrar y borrar colecciones y meter o sacar libros. |
| `routes/site.py` | Las páginas HTML (en `/` la portada si no hay sesión e Inicio si la hay; `/sobre` y `/ajustes`), `robots.txt`, `sitemap.xml` y `/descargar`. |

Todas las rutas aparecen, con sus datos de entrada y salida, en http://localhost:8000/docs.

## Dos idiomas en el backend

La web manda en cada petición la cabecera `X-Idioma: en` o `es` (y, si no, vale la cookie `readcrumbs_idioma`). Un *middleware* de `main.py` la lee y la guarda en una `ContextVar` de `i18n.py`: una variable que vale distinto en cada petición, aunque se atiendan varias a la vez.

Los mensajes se escriben en español dentro de `t()`: `t("Ese libro no está en tu biblioteca")`. Si la petición es en inglés, `t()` busca la frase en el diccionario `EN`; si no la encuentra, deja el español. Los géneros, ánimos y etiquetas se traducen por su *slug* con `genre_name()`, `mood_name()` y `tag_name()`.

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

Además, al arrancar el servidor, `start_preparing()` lanza el **preparador**: un hilo que cada 10 minutos renueva las listas de más de una hora (las 29 de Inicio, en español y en inglés) y, después, busca los temas de los libros de vuestras bibliotecas que el motor de recomendaciones aún no conoce y descarga las portadas que falten, cuatro a la vez. Como nadie le espera, puede tener paciencia: Open Library a veces tarda 15 segundos en dar la lista del año. Gracias a él, el caso 3 casi nunca pasa y las listas salen al momento.

"Siempre" no usa `trending/forever.json`, que en Open Library falla a menudo (contesta con un error 500). En su lugar pide los libros que más gente ha marcado como leídos (`sort=already_read`), que es justo "lo más leído de siempre".

Las etiquetas (`TAGS`) son temas reales de Open Library (`subject_key:fantasy`, `subject_key:horror`...) con su nombre en español. "Más leídos" ordena por la actividad de las últimas 24 horas y "Mejor valorados" por nota, pero solo entre libros con al menos 25 notas, por la misma razón que existe la media bayesiana de abajo.

Cuando hay una edición en español, se usa su título ("Hábitos atómicos" en vez de "Atomic Habits"), salvo que parezca otro libro: una guía o un resumen, un título de longitud muy distinta o con otros números.

El ranking con las notas de Readcrumbs sigue en `catalog.py` (`/api/rankings`): el día que haya muchas cuentas, basta con que `inicio.js` vuelva a pedir esa ruta.

## Portadas al momento

Cuando un navegador pide una portada a Open Library (`covers.openlibrary.org/b/id/123-M.jpg`), Open Library no la envía: le redirige a archive.org, que la saca de dentro de un `.zip`. Son dos o tres viajes y a veces varios segundos con un hueco en su sitio.

Por eso las portadas pasan por nuestro servidor (`covers.py` y `routes/covers.py`). La primera vez que alguien necesita una, el servidor la descarga de Open Library y la guarda en la tabla `covers`. A partir de ahí sale de la memoria del servidor o de la base de datos, en milisegundos. El preparador descarga por adelantado las de Inicio y las de los libros que tenéis en vuestras bibliotecas, así que casi nunca hay que esperar a Open Library.

La respuesta lleva `Cache-Control: public, max-age=31536000, immutable`: el navegador la guarda un año y no vuelve a preguntar, porque el número de una portada de Open Library siempre es la misma imagen. Las portadas que nadie ha visto en 60 días y que no están en ninguna biblioteca se borran solas, para no llenar la base de datos gratuita de Neon; si alguien vuelve a necesitarlas, se descargan otra vez.

## Traer tus libros de Goodreads

1. En Ajustes eliges el fichero `.csv` que exporta Goodreads. **Tu navegador** lo lee (`goodreads.js`) y lo convierte en filas; el fichero no se sube.
2. Manda las filas a `POST /api/import/goodreads` en grupos de 100. Cada grupo es una transacción.
3. `imports.py` convierte cada fila: el estante `read` → Leído, `currently-reading` → Leyendo, `to-read` → Quiero leer, y los que se llaman como "dnf" o "abandonados" → Abandonado. Tus otras estanterías pasan a ser etiquetas. La nota 0 de Goodreads significa "sin nota". La reseña pierde el HTML y se le adivina el idioma contando palabras comunes ("the", "and"... frente a "que", "los"...).
4. Si el libro ya está en el catálogo (por ISBN, o por título y autor) se reutiliza; si ya estaba en **tu** biblioteca, se salta. Así puedes importar dos veces sin repetir nada.
5. Los libros nuevos llegan sin portada. `importer.py` los busca después en Open Library, de uno en uno y despacio: primero la edición exacta por ISBN (con la portada de tu edición) y luego la obra.

Los libros importados no se cuentan a tus amigos como actividad, para no llenarles la pantalla de golpe.

## Sinopsis en español (Google Books)

Las sinopsis de Open Library casi siempre están en inglés. Con la web en español, la ficha pide `GET /api/catalog/{id}/synopsis` y `googlebooks.py` busca la edición en español en Google Books (por ISBN y, si no, por título y apellido del autor, solo entre libros en español). Comprueba que el título coincide y que el texto es lo bastante largo, le quita el HTML y lo guarda en `book_synopses`. Si Google no tiene ninguna, también lo apunta y no vuelve a preguntar hasta dentro de un mes. Así se gastan pocas de las ~1.000 consultas diarias gratis.

Necesita la variable de entorno `GOOGLE_BOOKS_KEY` (una clave de Google Cloud con la *Books API* habilitada). Sin ella, la web usa la sinopsis de Open Library como antes.

## El motor de recomendaciones

"Tu próxima lectura", "También te pueden gustar", "Más de autores que te gustan", "¿Qué te apetece hoy?" y "Porque te gustó..." de Inicio salen de `recommender.py`. No usa Elasticsearch: es un programa aparte que necesita su propio servidor y 1-2 GB de memoria, y el plan gratis de Render tiene 512 MB para todo. Comparar unos cientos de libros con tus gustos se hace bien con Postgres y unas cuentas en Python.

1. **Tu perfil.** Cuentan todos los libros de tu biblioteca, no solo los puntuados: 5 migas suma +1, 4 migas +0,56, 2 migas resta; leído sin nota +0,5, leyendo +0,6, quiero leer +0,3, abandonado y "No me interesa" restan. Lo de hace años pesa algo menos. Cada libro aporta sus **rasgos**: temas de Open Library ("magic", "time travel"...), autores, serie y género. Sumando los rasgos de tus libros por su peso sale tu perfil.
2. **TF-IDF.** No todos los rasgos dicen lo mismo: "fiction" lo tienen miles de libros y "time travel" pocos. Cada rasgo vale `log((N + 1) / (n + 1)) + 1`, donde N es el número de libros y n cuántos lo tienen. Es la misma idea que usan los buscadores.
3. **Los candidatos.** Los libros del catálogo que comparten más temas con tu perfil, los de tus autores favoritos, los que han puntuado bien otras personas de Readcrumbs y, además, búsquedas en Open Library a tu medida: lo mejor valorado de tus temas favoritos y lo más leído de tus autores favoritos (buscados por su clave de Open Library, no por el nombre). Se quitan los que ya tienes, otras ediciones del mismo libro, estuches y trilogías, y los que casi nadie ha leído.
4. **La puntuación.** La **similitud del coseno** entre tu perfil y los rasgos del libro (de −1 a 1), más un poco por su nota en Open Library y por lo que opinan las personas con gustos parecidos a los tuyos (la afinidad de abajo). El % compara esa similitud con la de tus libros favoritos.
5. **Los motivos** salen de las mismas cuentas: el autor que ya conoces, tu libro que más se le parece y los temas que comparten ("Magia y dragones, como en El Hobbit, que te gustó").

Los temas de cada libro se guardan en `book_subjects` y `book_features` (migración 006). Llegan con las listas de Inicio, con las búsquedas a tu medida y, para los libros que guardas o importas de Goodreads, los busca un hilo en segundo plano (de 40 en 40, o por título y autor si el libro no tiene clave de Open Library). Mientras falta algo, `/api/for-you` contesta `"preparing": true` y la página vuelve a preguntar a los pocos segundos.

Los números (pesos, bonificaciones, cuántos candidatos...) están arriba del todo en `recommender.py`, con nombre, para poder tocarlos.

## Tres cálculos que merece la pena leer

**El ranking** (`catalog.py`, función `_ranking`). Si ordenáramos por la nota media, un libro con una sola nota de 5 ganaría a uno con cien notas y media 4,8. Por eso se usa una **media bayesiana**: a cada libro se le suman 3 notas "imaginarias" iguales a la media general.

```
puntuación = (notas · media_del_libro + 3 · media_general) / (notas + 3)
```

Con pocas notas un libro se queda cerca de la media, y solo sube cuando muchas personas coinciden. Las flechas de subida y bajada salen de comparar con el periodo anterior (esta semana contra la semana pasada).

**La afinidad** (`common.py`, función `affinities`). Para cada persona con la que compartes libros puntuados, se mira la diferencia media entre vuestras notas: si siempre ponéis lo mismo, la afinidad es del 100 %. Con uno o dos libros en común el número no es fiable, así que se acerca al 50 %, la misma idea que la media bayesiana. El motor de recomendaciones usa esa afinidad para que la nota de alguien con tus gustos pese más que la de un desconocido. No hay inteligencia artificial: son reglas que se pueden leer y cambiar en `recommender.py`.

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
