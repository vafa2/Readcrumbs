-- =====================================================================
--  BORRA TODO. Solo para tu ordenador, cuando quieras empezar de cero.
--      psql "postgresql://readcrumbs:readcrumbs@localhost:5432/readcrumbs" -f db/reset.sql
--  Después, al arrancar el backend, se vuelven a crear las tablas vacías.
--  (Con Docker también vale: docker compose down -v && docker compose up -d)
-- =====================================================================
DROP VIEW  IF EXISTS library CASCADE;
DROP TABLE IF EXISTS reviews, user_book_tags, user_books, tags, book_authors,
                     books, authors, sessions, users CASCADE;
DROP TYPE  IF EXISTS reading_status CASCADE;
