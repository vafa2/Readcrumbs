-- =====================================================================
--  BORRA TODO. Solo para tu ordenador, cuando quieras empezar de cero.
--      psql "postgresql://readcrumbs:readcrumbs@localhost:5432/readcrumbs" -f db/reset.sql
--  Después, al arrancar el backend, se vuelven a crear las tablas vacías
--  (schema.sql y luego las migraciones de db/migraciones).
--  (Con Docker también vale: docker compose down -v && docker compose up -d)
-- =====================================================================
DROP VIEW  IF EXISTS library, friends, book_cards CASCADE;
DROP TABLE IF EXISTS activity_likes, activity, recommendations, streaks, friendships,
                     dismissed_books, reading_goals, collection_books, collections,
                     user_book_moods, moods, journal_entries, reading_log, past_readings,
                     reviews, user_book_tags, user_books, tags, book_authors,
                     book_subjects, book_features, book_synopses,
                     books, genres, authors, sessions, users, open_library_cache, covers,
                     schema_migrations CASCADE;
DROP TYPE  IF EXISTS reading_status CASCADE;
