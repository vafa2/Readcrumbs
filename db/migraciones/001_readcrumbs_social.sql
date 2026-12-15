-- =====================================================================
--  Migración 001 · El nuevo Readcrumbs
-- =====================================================================
--  Una MIGRACIÓN es un fichero SQL que cambia una base de datos que ya
--  existe sin perder lo que hay dentro. schema.sql crea las tablas desde
--  cero; las migraciones añaden lo que ha ido llegando después, en orden
--  (001, 002, ...). Así la base de datos de tu ordenador y la de Neon
--  (que ya tiene cuentas y libros) acaban exactamente iguales.
--
--  db.py las aplica solas al arrancar el servidor y apunta en la tabla
--  schema_migrations cuáles ya se han ejecutado, para no repetirlas.
--  Cada migración va dentro de una transacción: o se aplica entera o no
--  se aplica nada.
--
--  Qué añade esta:
--    · estado "abandonado", medias notas (4,5) y progreso por páginas
--    · catálogo compartido: un mismo libro es la misma fila para todos
--      (hace falta para los rankings), con género
--    · registro diario de lectura (rachas, calendario, diario)
--    · diario con notas y citas, relecturas, reto anual, colecciones
--    · etiquetas de ánimo, reseñas con spoilers
--    · amigos, rachas con amigos, recomendaciones y actividad
--
--  Mapa de las tablas nuevas (las de antes están en schema.sql):
--
--      users ──< friendships >── users        (amistades)
--      users ──< streaks >── users            (rachas entre dos amigos)
--      users ──< recommendations >── books
--      users ──< activity >── books ──< activity_likes
--      user_books ──< reading_log             (páginas leídas cada día)
--      user_books ──< past_readings           (lecturas anteriores)
--      user_books ──< user_book_moods >── moods
--      users ──< journal_entries               (notas y citas del diario)
--      users ──< collections ──< collection_books >── user_books
--      users ──< reading_goals                 (reto de cada año)
--      books >── genres
-- =====================================================================


-- ---------------------------------------------------------------------
-- 1. Un estado más: "abandonado".
-- ALTER TYPE ... ADD VALUE añade un valor a un ENUM que ya existe.
-- (Postgres no deja USAR el valor nuevo dentro de la misma transacción,
-- por eso en este fichero no aparece 'abandonado' en ningún otro sitio.)
-- ---------------------------------------------------------------------
ALTER TYPE reading_status ADD VALUE IF NOT EXISTS 'abandonado';


-- ---------------------------------------------------------------------
-- 2. Zona horaria de cada persona.
-- "Hoy" no es el mismo día en Madrid que en Buenos Aires. Para contar
-- rachas y días de lectura usamos la zona de cada usuario, que el
-- navegador nos dice al entrar (Intl.DateTimeFormat en JavaScript).
-- ---------------------------------------------------------------------
ALTER TABLE users ADD COLUMN time_zone TEXT NOT NULL DEFAULT 'Europe/Madrid';


-- ---------------------------------------------------------------------
-- 3. Géneros: una tabla pequeña de consulta ("lookup table").
-- En vez de dejar que cada libro tenga un texto libre ("novela",
-- "Novela", "novelas"...), books.genre apunta a una de estas filas.
-- ---------------------------------------------------------------------
CREATE TABLE genres (
    slug     TEXT PRIMARY KEY,          -- identificador corto, sin tildes ni espacios
    name     TEXT NOT NULL,             -- cómo se muestra
    position SMALLINT NOT NULL          -- orden en los filtros
);

INSERT INTO genres (slug, name, position) VALUES
    ('novela',          'Novela',                1),
    ('clasicos',        'Clásicos',              2),
    ('ensayo',          'Ensayo',                3),
    ('fantasia',        'Fantasía',              4),
    ('ciencia-ficcion', 'Ciencia ficción',       5),
    ('misterio',        'Misterio y thriller',   6),
    ('romantica',       'Romántica',             7),
    ('historica',       'Novela histórica',      8),
    ('terror',          'Terror',                9),
    ('poesia',          'Poesía',               10),
    ('biografias',      'Biografías y memorias',11),
    ('juvenil',         'Juvenil',              12),
    ('comic',           'Cómic y manga',        13),
    ('divulgacion',     'Divulgación',          14);


-- ---------------------------------------------------------------------
-- 4. books: el catálogo pasa a ser COMPARTIDO.
-- Hasta ahora cada vez que alguien añadía un libro se creaba una fila
-- nueva. Para saber qué libros son los más valorados hace falta que
-- "Kokoro" sea la misma fila para todo el mundo, así que guardamos la
-- clave de Open Library (ol_key, por ejemplo "/works/OL45883W") y antes
-- de crear un libro buscamos si ya existe (ver routes/books.py).
-- ---------------------------------------------------------------------
ALTER TABLE books ADD COLUMN ol_key TEXT;
ALTER TABLE books ADD COLUMN genre  TEXT REFERENCES genres(slug) ON UPDATE CASCADE;

-- Índice UNIQUE "parcial" (WHERE ...): no puede haber dos libros con la
-- misma clave, pero sí muchos sin clave (los que se escriben a mano).
CREATE UNIQUE INDEX books_ol_key_unique ON books (ol_key) WHERE ol_key IS NOT NULL;
CREATE INDEX idx_books_isbn  ON books (isbn) WHERE isbn IS NOT NULL;
CREATE INDEX idx_books_genre ON books (genre);


-- ---------------------------------------------------------------------
-- 5. user_books: medias notas, progreso y fechas de cambios.
-- Primero hay que borrar la vista library, porque depende de la columna
-- rating y Postgres no deja cambiarle el tipo mientras la vista exista.
-- Al final de este fichero se vuelve a crear, con más columnas.
-- ---------------------------------------------------------------------
DROP VIEW library;

-- rating pasa de SMALLINT (1, 2, 3...) a NUMERIC(2,1): un número con
-- 2 cifras en total y 1 decimal (4.5). La regla CHECK nueva solo deja
-- valores entre 0,5 y 5 que vayan de medio en medio punto.
ALTER TABLE user_books DROP CONSTRAINT user_books_rating_check;
ALTER TABLE user_books ALTER COLUMN rating TYPE NUMERIC(2,1);
ALTER TABLE user_books ADD CONSTRAINT user_books_rating_check
    CHECK (rating BETWEEN 0.5 AND 5 AND rating * 2 = trunc(rating * 2));

ALTER TABLE user_books ADD COLUMN current_page INTEGER CHECK (current_page >= 0);
ALTER TABLE user_books ADD COLUMN rated_at     TIMESTAMPTZ;  -- cuándo pusiste la nota (para los rankings por semana/mes)
ALTER TABLE user_books ADD COLUMN updated_at   TIMESTAMPTZ NOT NULL DEFAULT now();

-- Las notas que ya existían: damos por hecho que se pusieron al terminar
-- el libro (o al añadirlo, si no hay fecha de fin).
UPDATE user_books
   SET rated_at = coalesce(finished_at::timestamptz, added_at)
 WHERE rating IS NOT NULL;

CREATE INDEX idx_user_books_book    ON user_books (book_id);
CREATE INDEX idx_user_books_ratings ON user_books (rated_at) WHERE rating IS NOT NULL;


-- ---------------------------------------------------------------------
-- 6. reviews: las reseñas pueden avisar de que contienen spoilers.
-- ---------------------------------------------------------------------
ALTER TABLE reviews ADD COLUMN spoiler BOOLEAN NOT NULL DEFAULT false;


-- ---------------------------------------------------------------------
-- 7. past_readings: las lecturas ANTERIORES de un libro (relecturas).
-- La lectura actual sigue en user_books (started_at, finished_at).
-- Al pulsar "Volver a leer", la lectura terminada se copia aquí y
-- user_books empieza de nuevo.
-- ---------------------------------------------------------------------
CREATE TABLE past_readings (
    id          SERIAL PRIMARY KEY,
    user_id     INTEGER NOT NULL,
    book_id     INTEGER NOT NULL,
    started_at  DATE,
    finished_at DATE,
    rating      NUMERIC(2,1),
    FOREIGN KEY (user_id, book_id) REFERENCES user_books (user_id, book_id) ON DELETE CASCADE
);
CREATE INDEX idx_past_readings ON past_readings (user_id, book_id);


-- ---------------------------------------------------------------------
-- 8. reading_log: cuántas páginas leíste cada día de cada libro.
-- Es la base del progreso, de tu racha, del calendario del diario y de
-- las rachas con amigos. Una fila por (persona, libro, día): si
-- actualizas la página dos veces el mismo día, se suma a la misma fila.
-- Apunta a users y books (no a user_books) para que tus días de lectura
-- no desaparezcan si un día quitas el libro de tu biblioteca.
-- ---------------------------------------------------------------------
CREATE TABLE reading_log (
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id    INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    day        DATE    NOT NULL,
    pages      INTEGER NOT NULL DEFAULT 0 CHECK (pages >= 0),
    from_page  INTEGER CHECK (from_page >= 0),
    to_page    INTEGER CHECK (to_page >= 0),
    minutes    INTEGER CHECK (minutes BETWEEN 1 AND 1440),   -- opcional: cuánto rato
    PRIMARY KEY (user_id, book_id, day)
);
CREATE INDEX idx_reading_log_day ON reading_log (user_id, day);


-- ---------------------------------------------------------------------
-- 9. journal_entries: el diario. Notas sueltas y citas que guardas.
-- book_id puede ser NULL: una nota no tiene por qué ser de un libro.
-- ---------------------------------------------------------------------
CREATE TABLE journal_entries (
    id         SERIAL PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id    INTEGER REFERENCES books(id) ON DELETE SET NULL,
    kind       TEXT    NOT NULL CHECK (kind IN ('nota', 'cita')),
    body       TEXT    NOT NULL CHECK (length(trim(body)) BETWEEN 1 AND 5000),
    page       INTEGER CHECK (page > 0),
    day        DATE    NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_journal_user_day ON journal_entries (user_id, day DESC);


-- ---------------------------------------------------------------------
-- 10. Etiquetas de ánimo: cómo te hizo sentir un libro.
-- moods es la lista cerrada; user_book_moods guarda qué etiquetas puso
-- cada persona a cada libro. Juntando las de todos sale el "Así lo
-- siente la gente" de la ficha (sin decir quién puso qué).
-- ---------------------------------------------------------------------
CREATE TABLE moods (
    slug     TEXT PRIMARY KEY,
    name     TEXT NOT NULL,
    position SMALLINT NOT NULL
);

INSERT INTO moods (slug, name, position) VALUES
    ('lento',         'Lectura lenta',       1),
    ('engancha',      'No puedo soltarlo',   2),
    ('ligero',        'Ligero',              3),
    ('llorar',        'Para llorar un rato', 4),
    ('pensar',        'Te deja pensando',    5),
    ('divertido',     'Divertido',           6),
    ('melancolico',   'Melancólico',         7),
    ('reconfortante', 'Reconfortante',       8),
    ('inquietante',   'Inquietante',         9);

CREATE TABLE user_book_moods (
    user_id INTEGER NOT NULL,
    book_id INTEGER NOT NULL,
    mood    TEXT    NOT NULL REFERENCES moods(slug) ON UPDATE CASCADE,
    PRIMARY KEY (user_id, book_id, mood),
    FOREIGN KEY (user_id, book_id) REFERENCES user_books (user_id, book_id) ON DELETE CASCADE
);
CREATE INDEX idx_user_book_moods_book ON user_book_moods (book_id, mood);


-- ---------------------------------------------------------------------
-- 11. Colecciones propias ("Verano 2026", "Japón"...).
-- UNIQUE (id, user_id) parece redundante (id ya es único), pero permite
-- que collection_books apunte a la PAREJA (colección, dueña) y así
-- Postgres garantiza que solo metes en tus colecciones libros que están
-- en TU biblioteca.
-- ---------------------------------------------------------------------
CREATE TABLE collections (
    id         SERIAL PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name       TEXT    NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 60),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, user_id)
);
CREATE UNIQUE INDEX collections_name_unique ON collections (user_id, lower(name));

CREATE TABLE collection_books (
    collection_id INTEGER NOT NULL,
    user_id       INTEGER NOT NULL,
    book_id       INTEGER NOT NULL,
    added_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (collection_id, book_id),
    FOREIGN KEY (collection_id, user_id) REFERENCES collections (id, user_id) ON DELETE CASCADE,
    FOREIGN KEY (user_id, book_id)       REFERENCES user_books (user_id, book_id) ON DELETE CASCADE
);


-- ---------------------------------------------------------------------
-- 12. Reto anual: cuántos libros quieres leer cada año.
-- ---------------------------------------------------------------------
CREATE TABLE reading_goals (
    user_id INTEGER  NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    year    SMALLINT NOT NULL,
    goal    SMALLINT NOT NULL CHECK (goal BETWEEN 1 AND 1000),
    PRIMARY KEY (user_id, year)
);


-- ---------------------------------------------------------------------
-- 13. Amigos.
-- Una fila por solicitud: quién la envía (requester) y a quién
-- (addressee). Cuando la otra persona acepta, status pasa a 'aceptada'.
-- El índice sobre LEAST/GREATEST impide que existan a la vez "Ana → Luis"
-- y "Luis → Ana": la pareja es la misma la mires como la mires.
-- ---------------------------------------------------------------------
CREATE TABLE friendships (
    requester_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    addressee_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    status       TEXT    NOT NULL DEFAULT 'pendiente' CHECK (status IN ('pendiente', 'aceptada')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    accepted_at  TIMESTAMPTZ,
    PRIMARY KEY (requester_id, addressee_id),
    CHECK (requester_id <> addressee_id)
);
CREATE UNIQUE INDEX friendships_pair ON friendships
    (LEAST(requester_id, addressee_id), GREATEST(requester_id, addressee_id));
CREATE INDEX idx_friendships_addressee ON friendships (addressee_id);

-- Vista de ayuda: una fila por cada dirección de una amistad aceptada,
-- para poder escribir simplemente "WHERE user_id = yo" y obtener a mis
-- amigos en friend_id. UNION ALL junta dos consultas en una.
CREATE VIEW friends AS
    SELECT requester_id AS user_id, addressee_id AS friend_id, accepted_at
      FROM friendships WHERE status = 'aceptada'
    UNION ALL
    SELECT addressee_id, requester_id, accepted_at
      FROM friendships WHERE status = 'aceptada';


-- ---------------------------------------------------------------------
-- 14. Rachas con amigos: días seguidos en los que leéis los dos.
-- Se guarda la pareja (siempre el id pequeño en user_a, para que no haya
-- dos filas para la misma pareja), desde cuándo cuenta y, si queréis,
-- el libro que estáis leyendo juntas. Los días se calculan a partir de
-- reading_log, así que aquí no hay que ir sumando nada.
-- ---------------------------------------------------------------------
CREATE TABLE streaks (
    id         SERIAL PRIMARY KEY,
    user_a     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    user_b     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id    INTEGER REFERENCES books(id) ON DELETE SET NULL,
    started_on DATE    NOT NULL,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (user_a < user_b),
    UNIQUE (user_a, user_b)
);


-- ---------------------------------------------------------------------
-- 15. Recomendaciones de una persona a un amigo.
-- ---------------------------------------------------------------------
CREATE TABLE recommendations (
    id         SERIAL PRIMARY KEY,
    from_user  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    to_user    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id    INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    message    TEXT CHECK (length(message) <= 280),
    dismissed  BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (from_user, to_user, book_id),
    CHECK (from_user <> to_user)
);
CREATE INDEX idx_recommendations_to ON recommendations (to_user, created_at DESC);


-- ---------------------------------------------------------------------
-- 16. Actividad: lo que ven tus amigos ("Paula terminó Intermezzo").
-- La API escribe aquí una fila cada vez que pasa algo que merece la pena
-- contar. Solo la ven tus amigos aceptados.
-- ---------------------------------------------------------------------
CREATE TABLE activity (
    id         BIGSERIAL PRIMARY KEY,                -- BIGSERIAL: como SERIAL pero con números más grandes
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id    INTEGER REFERENCES books(id) ON DELETE CASCADE,
    kind       TEXT    NOT NULL CHECK (kind IN
                 ('quiere', 'empieza', 'termina', 'abandona', 'relee', 'resena', 'coleccion')),
    rating     NUMERIC(2,1),
    detail     TEXT,                                 -- un trocito de reseña, el nombre de la colección...
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_activity_user ON activity (user_id, created_at DESC);

CREATE TABLE activity_likes (
    activity_id BIGINT  NOT NULL REFERENCES activity(id) ON DELETE CASCADE,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (activity_id, user_id)
);


-- ---------------------------------------------------------------------
-- 17. "No me interesa" en Para ti: libros que no te volveremos a sugerir.
-- ---------------------------------------------------------------------
CREATE TABLE dismissed_books (
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id    INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, book_id)
);


-- ---------------------------------------------------------------------
-- 18. Vista book_cards: los datos de un libro tal y como se pintan en
-- una tarjeta (con los autores ya juntos en un texto). La usan casi todas
-- las consultas de la API para no repetir el mismo JOIN una y otra vez.
-- ---------------------------------------------------------------------
CREATE VIEW book_cards AS
SELECT
    b.id,
    b.title,
    b.cover_url,
    b.pages,
    b.published_year,
    b.genre,
    b.ol_key,
    b.isbn,
    (SELECT string_agg(a.name, ', ' ORDER BY a.name)
       FROM book_authors ba JOIN authors a ON a.id = ba.author_id
      WHERE ba.book_id = b.id) AS authors
FROM books b;


-- ---------------------------------------------------------------------
-- 19. La vista library, otra vez, con las columnas nuevas.
-- array_agg junta varios valores en una lista (en Python llega como
-- list); string_agg los junta en un texto separado por comas.
-- ---------------------------------------------------------------------
CREATE VIEW library AS
SELECT
    ub.user_id,
    b.id    AS book_id,
    b.title,
    b.published_year,
    b.pages,
    b.cover_url,
    b.isbn,
    b.ol_key,
    b.genre,
    (SELECT string_agg(a.name, ', ' ORDER BY a.name)
       FROM book_authors ba JOIN authors a ON a.id = ba.author_id
      WHERE ba.book_id = b.id)                       AS authors,
    (SELECT string_agg(t.name, ', ' ORDER BY t.name)
       FROM user_book_tags ubt JOIN tags t ON t.id = ubt.tag_id
      WHERE ubt.user_id = ub.user_id AND ubt.book_id = b.id) AS tags,
    (SELECT coalesce(array_agg(m.mood ORDER BY m.mood), '{}')
       FROM user_book_moods m
      WHERE m.user_id = ub.user_id AND m.book_id = b.id)    AS moods,
    ub.status,
    ub.rating,
    ub.current_page,
    ub.started_at,
    ub.finished_at,
    ub.added_at,
    ub.updated_at,
    r.body    AS review,
    r.spoiler AS review_spoiler,
    (SELECT count(*) FROM past_readings p
      WHERE p.user_id = ub.user_id AND p.book_id = b.id)     AS times_read_before
FROM user_books ub
JOIN books b        ON b.id = ub.book_id
LEFT JOIN reviews r ON r.user_id = ub.user_id AND r.book_id = ub.book_id;
