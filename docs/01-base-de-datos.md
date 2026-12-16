# 1. La base de datos

Las tablas están en dos sitios, comentadas línea a línea:

- [`db/schema.sql`](../db/schema.sql): las tablas del principio (cuentas, libros, biblioteca, reseñas).
- [`db/migraciones/`](../db/migraciones/): lo que se ha añadido después, en orden. La primera migración, `001_readcrumbs_social.sql`, trae todo lo del rediseño: diario, amigos, rachas, colecciones, ánimos, reto anual... La segunda, `002_copia_open_library.sql`, crea `open_library_cache`, donde se guarda la última respuesta de Open Library para Inicio (ver [2. El backend](02-backend.md)).

## Las tablas

```
users ──< sessions
  │
  ├──< user_books >── books ──< book_authors >── authors
  │        │            └── genres
  │        ├──< user_book_tags >── tags
  │        ├──< user_book_moods >── moods
  │        ├──< past_readings
  │        └── reviews
  │
  ├──< reading_log        (páginas leídas cada día)
  ├──< journal_entries    (notas y citas del diario)
  ├──< collections ──< collection_books
  ├──< reading_goals      (el reto de cada año)
  ├──< friendships >── users
  ├──< streaks >── users
  ├──< recommendations
  └──< activity ──< activity_likes
```

**Las de siempre**

| Tabla | Qué guarda |
|---|---|
| `users` | Cada cuenta: email, nombre de usuario, nombre visible, el *hash* de la contraseña y su zona horaria. |
| `sessions` | Las sesiones abiertas: qué token pertenece a qué usuario y cuándo caduca. |
| `books` | El catálogo **compartido**: título, año, páginas, portada, género y la clave de Open Library (`ol_key`). |
| `authors`, `tags` | Autores y etiquetas, cada nombre una sola vez. |
| `book_authors` | Tabla intermedia para la relación **muchos a muchos** entre libros y autores. |
| `user_books` | Lo personal: estado (quiero leer, leyendo, leído, abandonado), nota (de 0,5 en 0,5), página por la que vas y fechas. |
| `user_book_tags` | Qué etiquetas ha puesto cada usuario a cada libro de su biblioteca. |
| `reviews` | La reseña de un usuario sobre un libro, y si destripa el final (`spoiler`). |

**Las nuevas**

| Tabla | Qué guarda | Dónde se ve |
|---|---|---|
| `genres` | Los géneros (novela, clásicos, ensayo...). | Filtros del ranking |
| `moods`, `user_book_moods` | Las etiquetas de ánimo ("No puedo soltarlo", "Te deja pensando"...) y cuáles ha puesto cada persona a cada libro. | Inicio, Para ti, ficha |
| `reading_log` | Cuántas páginas leíste de cada libro cada día (de la página X a la Y). Una fila por persona, libro y día. | Rachas, calendario, diario |
| `past_readings` | Las lecturas anteriores de un libro que has vuelto a leer. | Diario ("Segunda lectura") |
| `journal_entries` | Tus notas y citas del diario. Son solo tuyas. | Diario |
| `collections`, `collection_books` | Tus colecciones ("Para el verano") y qué libros tiene cada una. | Biblioteca |
| `reading_goals` | Cuántos libros quieres leer cada año. | Reto de la biblioteca |
| `friendships` | Solicitudes de amistad, pendientes o aceptadas. | Amigos |
| `streaks` | Rachas de lectura entre dos amigos. | Amigos, Inicio |
| `recommendations` | "Te recomiendo este libro", de un amigo a otro. | Para ti |
| `activity`, `activity_likes` | Lo que va pasando (empieza, termina, reseña...) y los "me gusta". | Amigos |
| `dismissed_books` | Los libros que marcaste como "No me interesa". | Para ti |
| `book_subjects`, `book_features` | Lo que el motor de recomendaciones sabe de cada libro: sus temas de Open Library ya limpios ("magic", "time travel"...), su nota y sus lectores allí, y las claves de sus autores. | Para ti |

Y tres **vistas** (consultas guardadas con nombre): `library` (tu biblioteca con autores, etiquetas y ánimos ya juntos), `book_cards` (lo que hace falta para pintar la portada de cualquier libro) y `friends` (tus amistades aceptadas, vistas desde los dos lados).

## Ideas importantes

**Separar el libro de "mi relación con el libro".** El título es del libro; "lo estoy leyendo y le doy un 4" es tuyo. Por eso `books` y `user_books` son tablas distintas. Con varias personas usando la web esto es imprescindible.

**Las etiquetas son de cada persona.** Por eso `user_book_tags` cuelga de `user_books` y no de `books`: si dos personas tienen el mismo libro, cada una ve solo sus etiquetas.

**Claves primarias compuestas.** `user_books` tiene `PRIMARY KEY (user_id, book_id)`, así que un libro solo puede estar una vez en la biblioteca de cada persona.

**Restricciones (`CHECK`, `UNIQUE`, `REFERENCES`).** La base de datos se protege sola. Rechaza una nota de 7, una fecha de fin anterior a la de inicio o dos cuentas con el mismo email, aunque el código de Python tuviera un fallo.

**Índices sobre `lower(email)`.** Así "Ana@Mail.com" y "ana@mail.com" cuentan como el mismo email.

**`ON DELETE CASCADE`.** Si se borra un usuario, se borran también sus sesiones, su biblioteca y sus reseñas. Así funciona "borrar mi cuenta".

**La vista `library`.** Es un `SELECT` con varios `JOIN` guardado con nombre. Desde Python basta con `SELECT * FROM library WHERE user_id = ...`.

**Un catálogo para todos.** Para saber cuáles son los libros más valorados, "Kokoro" tiene que ser la misma fila para todo el mundo. Por eso, antes de crear un libro, `routes/books.py` busca si ya existe uno con la misma clave de Open Library (`ol_key`) o el mismo ISBN. El índice `UNIQUE ... WHERE ol_key IS NOT NULL` es un **índice parcial**: impide dos libros con la misma clave, pero deja que haya muchos sin clave (los que escribes a mano).

**Lo que se calcula no se guarda.** La racha de días seguidos, el porcentaje de afinidad con un amigo o el puesto en el ranking no tienen columna propia. Se calculan cada vez a partir de `reading_log` y `user_books`. Así nunca se quedan desactualizados.

**Las amistades se guardan una vez.** Si Ana es amiga de Luis, hay una sola fila en `friendships`. El índice único sobre `(LEAST(a, b), GREATEST(a, b))` impide que exista también la fila "Luis → Ana". La vista `friends` la enseña desde los dos lados para que las consultas sean sencillas.


## Migraciones: cambiar una base de datos que ya tiene datos

`schema.sql` crea las tablas desde cero, pero la base de datos de Neon ya tiene cuentas y libros. No se puede borrar todo y empezar de nuevo. Para eso están las **migraciones**: ficheros SQL numerados (`001_...`, `002_...`) que cambian lo que ya existe con `ALTER TABLE`, `CREATE TABLE`, etc.

Al arrancar, `db.py`:

1. Crea las tablas de `schema.sql` si no existen.
2. Mira en la tabla `schema_migrations` qué migraciones ya se aplicaron.
3. Ejecuta las que faltan, en orden y cada una en una transacción: o se aplica entera o no se aplica nada.
4. Apunta cada una en `schema_migrations` para no repetirla.

Además usa un **candado** (`pg_advisory_xact_lock`) para que, si arrancan dos servidores a la vez, no apliquen la misma migración dos veces. En Render esto ocurre solo en cada despliegue: no tienes que hacer nada en Neon.

Las migraciones que hay ahora:

| Fichero | Qué añade |
|---|---|
| `001_readcrumbs_social.sql` | Diario, amigos, rachas, colecciones, ánimos, reto y actividad. |
| `002_copia_open_library.sql` | La copia de las respuestas de Open Library. |
| `003_ajustes_e_idioma.sql` | Los ajustes de cada cuenta (`language`, `library_visibility`, `show_reading`, `discoverable`), el título en inglés de cada libro (`books.title_en`) y el idioma de cada reseña (`reviews.language`). |
| `004_portadas.sql` | La tabla `covers`, con las portadas que el servidor descarga de Open Library (la imagen va en una columna `BYTEA`, que guarda bytes), y cambia `books.cover_url` de `https://covers.openlibrary.org/b/id/123-M.jpg` a `/portadas/123-M.jpg`. |
| `005_goodreads_y_sinopsis.sql` | `books.ol_checked_at` (cuándo buscamos en Open Library un libro importado de Goodreads) y la tabla `book_synopses`, con las sinopsis en español de Google Books ya pedidas. |
| `006_motor_recomendaciones.sql` | Las tablas `book_subjects` y `book_features` del motor de recomendaciones de Para ti (ver [2. El backend](02-backend.md)). |

Para añadir un cambio en el futuro: crea `db/migraciones/007_lo_que_sea.sql` (el siguiente número libre) y arranca el servidor. Nunca cambies una migración que ya se ha aplicado en internet; haz otra nueva.

## Datos de ejemplo

Para que todas las pantallas tengan algo que enseñar en tu ordenador:

```powershell
python db/datos_de_ejemplo.py
```

Crea varias personas inventadas, amigas entre sí, con libros, notas, ánimos, días de lectura, diario, rachas y recomendaciones. Después entra con el usuario `demo` y la contraseña `readcrumbs`. Solo funciona contra una base de datos `localhost`, así que nunca toca la de Neon. Para volver a empezar: `psql postgresql://readcrumbs:readcrumbs@localhost:5432/readcrumbs -f db/reset.sql` y otra vez el script.

## Probar consultas a mano

Con la base arrancada:

```powershell
psql postgresql://readcrumbs:readcrumbs@localhost:5432/readcrumbs
```

Y prueba, por ejemplo:

```sql
SELECT username, created_at FROM users;
SELECT title, status, rating FROM library WHERE user_id = 1;
SELECT status, count(*) FROM user_books GROUP BY status;
SELECT day, pages FROM reading_log WHERE user_id = 1 ORDER BY day DESC LIMIT 7;
SELECT * FROM schema_migrations;
```

Para salir: `\q`. Para ver las tablas: `\dt`. Para ver cómo es una tabla: `\d user_books`.
