-- =====================================================================
--  Migración 005 · Traer tus libros de Goodreads y sinopsis en tu idioma
-- =====================================================================
--  (La 003 es la de ajustes e idioma y la 004 la de las portadas.)
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. Libros que llegan de Goodreads
-- ---------------------------------------------------------------------
-- Goodreads no sabe nada de Open Library: un libro importado llega solo
-- con su título, sus autores y (casi siempre) su ISBN. Después, un hilo
-- del servidor busca cada uno en Open Library para ponerle portada y su
-- clave (ver backend/app/importer.py). ol_checked_at apunta cuándo lo
-- buscamos, para no repetirlo una y otra vez si no aparece.
ALTER TABLE books ADD COLUMN ol_checked_at TIMESTAMPTZ;

-- Un índice "parcial": solo guarda los libros que faltan por buscar (sin
-- clave de Open Library y sin buscar aún), así que encontrarlos es
-- inmediato aunque el catálogo tenga miles.
CREATE INDEX idx_books_sin_buscar ON books (id) WHERE ol_checked_at IS NULL AND ol_key IS NULL;

-- Para no repetir un libro al importar, también lo buscamos por título y
-- autor. lower() en el índice hace que "Kokoro" y "kokoro" sean iguales.
CREATE INDEX idx_books_titulo ON books (lower(title));


-- ---------------------------------------------------------------------
-- 2. Sinopsis en tu idioma (Google Books)
-- ---------------------------------------------------------------------
-- Las sinopsis de Open Library casi siempre están en inglés. Para verlas
-- en español buscamos la edición en español en Google Books y usamos la
-- suya (ver backend/app/googlebooks.py). Cada sinopsis se pide UNA vez y
-- se guarda aquí, también cuando no hay ninguna (text NULL), para no
-- gastar consultas: Google deja hacer unas 1.000 al día.
CREATE TABLE book_synopses (
    book_id    INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    language   TEXT    NOT NULL CHECK (language IN ('es', 'en')),
    text       TEXT,                                  -- NULL = Google no tiene ninguna
    checked_at TIMESTAMPTZ NOT NULL DEFAULT now(),    -- cuándo lo miramos
    PRIMARY KEY (book_id, language)
);
