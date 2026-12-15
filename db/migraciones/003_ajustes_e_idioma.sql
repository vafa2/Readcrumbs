-- =====================================================================
--  Migración 003 · Ajustes de la cuenta e idioma (español / inglés)
-- =====================================================================
--  1. users: el idioma de cada persona y sus opciones de privacidad.
--  2. books: el título en inglés, para quien usa la app en inglés.
--  3. reviews: en qué idioma está escrita cada reseña.
--  4. Las vistas book_cards y library, con el título en inglés.
-- =====================================================================


-- ---------------------------------------------------------------------
-- 1. Idioma y privacidad
-- ---------------------------------------------------------------------
-- CHECK (... IN (...)) hace lo mismo que un ENUM pero es más fácil de
-- ampliar: para añadir francés bastaría con cambiar esta lista.
ALTER TABLE users ADD COLUMN language TEXT NOT NULL DEFAULT 'es'
    CHECK (language IN ('es', 'en'));

-- Quién puede ver tu biblioteca: tus amigos o nadie más que tú.
ALTER TABLE users ADD COLUMN library_visibility TEXT NOT NULL DEFAULT 'amigos'
    CHECK (library_visibility IN ('amigos', 'yo'));

-- Si tus amigos ven el libro que estás leyendo ahora.
ALTER TABLE users ADD COLUMN show_reading BOOLEAN NOT NULL DEFAULT true;

-- Si sales cuando alguien busca personas en Amigos.
ALTER TABLE users ADD COLUMN discoverable BOOLEAN NOT NULL DEFAULT true;


-- ---------------------------------------------------------------------
-- 2. Título en inglés
-- ---------------------------------------------------------------------
-- Los libros que llegan de Open Library traen el título de una edición
-- en inglés cuando existe. Si está vacío, se usa el de siempre (title).
ALTER TABLE books ADD COLUMN title_en TEXT;


-- ---------------------------------------------------------------------
-- 3. Idioma de cada reseña
-- ---------------------------------------------------------------------
-- Se rellena con el idioma de quien la escribe. Así la ficha enseña
-- primero las reseñas en tu idioma. Las que ya existían, en español.
ALTER TABLE reviews ADD COLUMN language TEXT NOT NULL DEFAULT 'es'
    CHECK (language IN ('es', 'en'));


-- ---------------------------------------------------------------------
-- 4. Vistas con la columna nueva
-- ---------------------------------------------------------------------
-- CREATE OR REPLACE VIEW solo deja AÑADIR columnas al final, sin tocar
-- las que ya había. Por eso title_en va la última.
CREATE OR REPLACE VIEW book_cards AS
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
      WHERE ba.book_id = b.id) AS authors,
    b.title_en
FROM books b;

CREATE OR REPLACE VIEW library AS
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
      WHERE p.user_id = ub.user_id AND p.book_id = b.id)     AS times_read_before,
    b.title_en
FROM user_books ub
JOIN books b        ON b.id = ub.book_id
LEFT JOIN reviews r ON r.user_id = ub.user_id AND r.book_id = ub.book_id;
