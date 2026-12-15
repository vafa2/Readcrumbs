-- =====================================================================
--  Migración 002 · Copia de lo que nos dice Open Library
-- =====================================================================
--  Inicio enseña lo más leído en Open Library y los libros de cada
--  etiqueta (ver backend/app/openlibrary.py). Guardamos aquí la última
--  respuesta de cada consulta, para:
--    - no preguntar a Open Library en cada visita (como mucho una vez
--      por hora y consulta);
--    - seguir enseñando algo si Open Library está caído o va lento;
--    - no perderlo cuando Render "duerme" el servidor y lo despierta
--      (la memoria se borra, la base de datos no).
-- =====================================================================

CREATE TABLE open_library_cache (
    url        TEXT PRIMARY KEY,                    -- la consulta exacta a Open Library
    data       JSONB NOT NULL,                      -- su respuesta, tal cual
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT now()   -- cuándo la pedimos
);
-- JSONB guarda un JSON en una columna, en un formato binario que
-- Postgres sabe leer y consultar. Aquí solo lo guardamos y lo leemos entero.
