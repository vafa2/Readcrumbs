-- =====================================================================
--  Migración 004 · Portadas guardadas en Readcrumbs
-- =====================================================================
--  Hasta ahora cada portada la cargaba tu navegador desde Open Library,
--  que la busca en archive.org: a veces tardaba varios segundos y se
--  veía un hueco mientras tanto. Ahora el servidor descarga cada portada
--  UNA vez, la guarda aquí y la sirve desde /portadas/123-M.jpg
--  (ver backend/app/covers.py).
--
--  (El número 003 lo usa la migración de idioma y ajustes.)
-- =====================================================================

CREATE TABLE covers (
    cover_id   BIGINT NOT NULL,                     -- el número de la portada en Open Library
    size       TEXT NOT NULL CHECK (size IN ('S', 'M', 'L')),   -- pequeña, mediana o grande
    image      BYTEA NOT NULL,                      -- la imagen JPEG, tal cual
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),  -- cuándo la descargamos
    used_on    DATE NOT NULL DEFAULT current_date,  -- el último día que alguien la vio
    PRIMARY KEY (cover_id, size)
);
-- BYTEA es el tipo de Postgres para guardar bytes: aquí, una imagen.
-- Una portada mediana ocupa unos 15-30 KB, así que mil portadas son
-- unos 25 MB. Las que llevan 60 días sin verse y no están en ninguna
-- biblioteca se borran solas (cleanup() en covers.py).

-- Los libros que ya teníamos apuntaban a covers.openlibrary.org. Les
-- ponemos la dirección nueva: https://covers.openlibrary.org/b/id/123-M.jpg
-- pasa a ser /portadas/123-M.jpg. regexp_replace cambia el texto que
-- encaja con la expresión regular; \1 y \2 son lo que hay entre paréntesis.
UPDATE books
SET cover_url = regexp_replace(cover_url,
                               '^https://covers\.openlibrary\.org/b/id/(\d+)-([SML])\.jpg$',
                               '/portadas/\1-\2.jpg')
WHERE cover_url ~ '^https://covers\.openlibrary\.org/b/id/\d+-[SML]\.jpg$';
