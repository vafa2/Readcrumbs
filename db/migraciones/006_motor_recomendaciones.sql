-- =====================================================================
--  Migración 006 · Lo que el motor de recomendaciones sabe de cada libro
-- =====================================================================
--  Para recomendarte libros parecidos a los que lees, el motor
--  (backend/app/recommender.py) necesita saber DE QUÉ va cada libro.
--  Eso lo sacamos de los "temas" (subjects) de Open Library: los ponen
--  bibliotecarios y lectores al catalogarlo ("magia", "dragones",
--  "viajes en el tiempo", "familia", "Segunda Guerra Mundial"...).
--
--  Aquí guardamos, para cada libro de nuestro catálogo:
--    · sus temas, ya limpios (book_subjects);
--    · su nota y sus lectores en Open Library (book_features), que sirven
--      para no recomendar libros que casi nadie ha leído o que gustan poco.
--
--  (Los números 003 y 005 son de la migración de idioma y ajustes y de la
--  de importar desde Goodreads; el 004, de las portadas.)
-- =====================================================================

CREATE TABLE book_features (
    book_id    INTEGER PRIMARY KEY REFERENCES books(id) ON DELETE CASCADE,
    found      BOOLEAN NOT NULL DEFAULT true,      -- false: lo buscamos y Open Library no lo tiene
    ol_work    TEXT,                               -- la obra de Open Library que le corresponde (/works/OL...W)
    ol_authors JSONB,                              -- sus autores allí: [["OL23919A", "J.K. Rowling"], ...]
    ol_rating  NUMERIC(3,2),                       -- nota media en Open Library (de 1 a 5)
    ol_ratings INTEGER NOT NULL DEFAULT 0,         -- cuántas notas tiene allí
    ol_readers INTEGER NOT NULL DEFAULT 0,         -- cuánta gente lo ha marcado como leído
    checked_at TIMESTAMPTZ NOT NULL DEFAULT now()  -- cuándo lo miramos por última vez
);

CREATE TABLE book_subjects (
    book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    subject TEXT    NOT NULL,     -- en minúsculas y sin tildes: "magic", "time travel"...
    PRIMARY KEY (book_id, subject)
);
-- La clave primaria ya sirve para "los temas de ESTE libro". Este otro
-- índice sirve para la pregunta al revés, "qué libros tienen ESTE tema",
-- que es la que hace el motor para encontrar candidatos.
CREATE INDEX idx_book_subjects_subject ON book_subjects (subject);

-- ON DELETE CASCADE: si un libro se borra del catálogo, sus temas y sus
-- datos de Open Library se borran con él.
