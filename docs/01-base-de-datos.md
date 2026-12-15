# 1. La base de datos

Todo está en [`db/schema.sql`](../db/schema.sql), comentado línea a línea. Aquí va la idea general.

## Las tablas

```
users ──< sessions
  │
  └──< user_books >── books ──< book_authors >── authors
           │
           ├──< user_book_tags >── tags
           └── reviews
```

| Tabla | Qué guarda |
|---|---|
| `users` | Cada cuenta: email, nombre de usuario, nombre visible y el *hash* de la contraseña. |
| `sessions` | Las sesiones abiertas: qué token pertenece a qué usuario y cuándo caduca. |
| `books` | Datos objetivos de un libro: título, año, páginas y portada. |
| `authors`, `tags` | Autores y etiquetas, cada nombre una sola vez. |
| `book_authors` | Tabla intermedia para la relación **muchos a muchos** entre libros y autores. |
| `user_book_tags` | Qué etiquetas ha puesto cada usuario a cada libro de su biblioteca. |
| `user_books` | Lo personal: estado de lectura, nota y fechas de **cada usuario** con **cada libro**. |
| `reviews` | La reseña de un usuario sobre un libro de su biblioteca. |

## Ideas importantes

**Separar el libro de "mi relación con el libro".** El título es del libro; "lo estoy leyendo y le doy un 4" es tuyo. Por eso `books` y `user_books` son tablas distintas. Con varias personas usando la web esto es imprescindible.

**Las etiquetas son de cada persona.** Por eso `user_book_tags` cuelga de `user_books` y no de `books`: si dos personas tienen el mismo libro, cada una ve solo sus etiquetas.

**Claves primarias compuestas.** `user_books` tiene `PRIMARY KEY (user_id, book_id)`, así que un libro solo puede estar una vez en la biblioteca de cada persona.

**Restricciones (`CHECK`, `UNIQUE`, `REFERENCES`).** La base de datos se protege sola. Rechaza una nota de 7, una fecha de fin anterior a la de inicio o dos cuentas con el mismo email, aunque el código de Python tuviera un fallo.

**Índices sobre `lower(email)`.** Así "Ana@Mail.com" y "ana@mail.com" cuentan como el mismo email.

**`ON DELETE CASCADE`.** Si se borra un usuario, se borran también sus sesiones, su biblioteca y sus reseñas. Así funciona "borrar mi cuenta".

**La vista `library`.** Es un `SELECT` con varios `JOIN` guardado con nombre. Desde Python basta con `SELECT * FROM library WHERE user_id = ...`.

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
```

Para salir: `\q`. Para ver las tablas: `\dt`. Para ver cómo es una tabla: `\d user_books`.
