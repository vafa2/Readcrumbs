-- =====================================================================
--  Readcrumbs · Esquema de la base de datos (PostgreSQL)
-- =====================================================================
--  Crea todas las tablas en una base de datos VACÍA.
--
--  No hace falta ejecutarlo a mano: al arrancar, el backend comprueba si
--  existen las tablas y, si no, ejecuta este fichero (ver db.py).
--  Si quieres borrarlo todo y empezar de cero en tu ordenador, usa
--  db/reset.sql (¡nunca en la base de datos de producción!).
--
--  Mapa de tablas (en docs/01-base-de-datos.md está explicado):
--
--      users ──< sessions
--        │
--        └──< user_books >── books ──< book_authors >── authors
--                 │
--                 ├──< user_book_tags >── tags
--                 └── reviews
--
--  "──<" significa "uno a muchos": un usuario tiene muchas sesiones y
--  muchas filas en user_books; un libro tiene muchos autores, etc.
-- =====================================================================


-- ---------------------------------------------------------------------
-- Tipo ENUM: un tipo de dato con una lista cerrada de valores.
-- Postgres rechazará cualquier estado que no sea uno de estos tres.
-- ---------------------------------------------------------------------
CREATE TYPE reading_status AS ENUM ('quiero_leer', 'leyendo', 'leido');


-- ---------------------------------------------------------------------
-- users: las personas que tienen cuenta en Readcrumbs.
--
-- La contraseña NUNCA se guarda tal cual. Guardamos un "hash": el
-- resultado de pasarla por una función (Argon2) que no se puede
-- deshacer. Para comprobar un login se vuelve a calcular el hash con lo
-- que ha escrito la persona y se compara. Si alguien robara esta tabla,
-- no podría leer las contraseñas.
-- ---------------------------------------------------------------------
CREATE TABLE users (
    id            SERIAL PRIMARY KEY,           -- SERIAL = entero que se autoincrementa
    email         TEXT        NOT NULL,
    username      TEXT        NOT NULL,         -- nombre corto: letras, números, _ y .
    display_name  TEXT        NOT NULL,         -- nombre "bonito" que se muestra
    password_hash TEXT        NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),  -- TIMESTAMPTZ = fecha y hora con zona horaria
    CHECK (username ~ '^[a-z0-9_.]{3,30}$')     -- ~ comprueba una expresión regular
);

-- Índices UNIQUE sobre lower(...): así "Vanesa@Mail.com" y "vanesa@mail.com"
-- cuentan como el mismo email y no se pueden registrar dos veces.
CREATE UNIQUE INDEX users_email_unique    ON users (lower(email));
CREATE UNIQUE INDEX users_username_unique ON users (lower(username));


-- ---------------------------------------------------------------------
-- sessions: quién tiene la sesión iniciada.
--
-- Al entrar, el servidor genera un "token" aleatorio y lo guarda en una
-- cookie del navegador. En cada petición, el navegador envía la cookie y
-- buscamos aquí a qué usuario pertenece. Igual que con las contraseñas,
-- guardamos el hash del token y no el token en sí.
-- ---------------------------------------------------------------------
CREATE TABLE sessions (
    token_hash TEXT        PRIMARY KEY,
    user_id    INTEGER     NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL
);
-- REFERENCES = clave foránea: user_id tiene que existir en users(id).
-- ON DELETE CASCADE: si se borra el usuario, se borran también sus sesiones.

CREATE INDEX idx_sessions_user ON sessions (user_id);


-- ---------------------------------------------------------------------
-- authors y books: el "catálogo". Son datos objetivos del libro, que
-- no dependen de quién lo lea.
-- ---------------------------------------------------------------------
CREATE TABLE authors (
    id   SERIAL PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE books (
    id             SERIAL PRIMARY KEY,
    title          TEXT NOT NULL,
    isbn           TEXT,
    published_year INTEGER CHECK (published_year BETWEEN 0 AND 2100),
    pages          INTEGER CHECK (pages > 0),   -- CHECK: una regla que cada fila debe cumplir
    cover_url      TEXT,                        -- portada: /portadas/123-M.jpg (ver migración 004)
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Un libro puede tener varios autores y un autor varios libros:
-- relación MUCHOS A MUCHOS. Se resuelve con una "tabla intermedia"
-- que solo guarda pares (libro, autor).
CREATE TABLE book_authors (
    book_id   INTEGER NOT NULL REFERENCES books(id)   ON DELETE CASCADE,
    author_id INTEGER NOT NULL REFERENCES authors(id) ON DELETE CASCADE,
    PRIMARY KEY (book_id, author_id)           -- clave primaria compuesta: el par no se repite
);


-- ---------------------------------------------------------------------
-- user_books: la relación de CADA usuario con cada libro. Aquí vive lo
-- personal: estado de lectura, nota y fechas.
-- Separarlo de books es clave: el título es del libro, pero
-- "lo estoy leyendo" y "le doy un 4" son de cada persona.
-- ---------------------------------------------------------------------
CREATE TABLE user_books (
    user_id     INTEGER        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id     INTEGER        NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    status      reading_status NOT NULL DEFAULT 'quiero_leer',
    rating      SMALLINT CHECK (rating BETWEEN 1 AND 5),   -- NULL = sin puntuar todavía
    started_at  DATE,
    finished_at DATE,
    added_at    TIMESTAMPTZ    NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, book_id),            -- cada libro aparece una sola vez por usuario
    CHECK (finished_at IS NULL OR started_at IS NULL OR finished_at >= started_at)
);


-- ---------------------------------------------------------------------
-- tags: géneros o etiquetas ("fantasía", "ensayo", "club de lectura"...).
-- Cada nombre se guarda una sola vez en tags; user_book_tags dice qué
-- etiquetas ha puesto CADA usuario a cada libro de SU biblioteca. Así
-- tus etiquetas son tuyas, aunque otra persona tenga el mismo libro.
-- ---------------------------------------------------------------------
CREATE TABLE tags (
    id   SERIAL PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE user_book_tags (
    user_id INTEGER NOT NULL,
    book_id INTEGER NOT NULL,
    tag_id  INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, book_id, tag_id),
    FOREIGN KEY (user_id, book_id)
        REFERENCES user_books (user_id, book_id) ON DELETE CASCADE
);


-- ---------------------------------------------------------------------
-- reviews: reseñas escritas. Solo puedes reseñar un libro que está en
-- tu biblioteca: por eso la clave foránea apunta a user_books con DOS
-- columnas a la vez (clave foránea compuesta).
-- ---------------------------------------------------------------------
CREATE TABLE reviews (
    id         SERIAL PRIMARY KEY,
    user_id    INTEGER     NOT NULL,
    book_id    INTEGER     NOT NULL,
    body       TEXT        NOT NULL CHECK (length(trim(body)) > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (user_id, book_id),                 -- una reseña por libro y usuario
    FOREIGN KEY (user_id, book_id)
        REFERENCES user_books (user_id, book_id) ON DELETE CASCADE
);


-- ---------------------------------------------------------------------
-- Índices: estructuras que aceleran búsquedas, como el índice de un
-- libro de papel. PRIMARY KEY y UNIQUE ya crean uno automáticamente;
-- aquí añadimos los que usamos para filtrar.
-- ---------------------------------------------------------------------
CREATE INDEX idx_user_books_status   ON user_books (user_id, status);
CREATE INDEX idx_book_authors_author ON book_authors (author_id);
CREATE INDEX idx_user_book_tags_tag  ON user_book_tags (tag_id);


-- ---------------------------------------------------------------------
-- Vista "library": una consulta guardada con nombre. Se usa como si
-- fuera una tabla (SELECT * FROM library) pero no guarda datos propios:
-- cada vez que la consultas ejecuta este SELECT con JOINs.
-- string_agg junta varios valores en un texto: "Autor 1, Autor 2".
-- ---------------------------------------------------------------------
CREATE VIEW library AS
SELECT
    ub.user_id,
    b.id    AS book_id,
    b.title,
    b.published_year,
    b.pages,
    b.cover_url,
    (SELECT string_agg(a.name, ', ' ORDER BY a.name)
       FROM book_authors ba JOIN authors a ON a.id = ba.author_id
      WHERE ba.book_id = b.id)                       AS authors,
    (SELECT string_agg(t.name, ', ' ORDER BY t.name)
       FROM user_book_tags ubt JOIN tags t ON t.id = ubt.tag_id
      WHERE ubt.user_id = ub.user_id AND ubt.book_id = b.id) AS tags,
    ub.status,
    ub.rating,
    ub.started_at,
    ub.finished_at,
    ub.added_at,
    r.body  AS review
FROM user_books ub
JOIN books b        ON b.id = ub.book_id
LEFT JOIN reviews r ON r.user_id = ub.user_id AND r.book_id = ub.book_id;
-- LEFT JOIN: incluye el libro aunque no tenga reseña (review saldrá NULL).
