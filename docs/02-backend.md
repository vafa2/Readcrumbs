# 2. El backend con FastAPI

El backend vive en `backend/app/`. Es un programa de Python que se queda escuchando peticiones HTTP.

## Los ficheros

| Fichero | Qué hace |
|---|---|
| `main.py` | Crea la app, conecta las rutas, añade las cabeceras de seguridad y la protección CSRF, y muestra la página 404. |
| `config.py` | Lee la configuración de las variables de entorno (`.env`). |
| `db.py` | Abre una conexión a Postgres por cada petición y crea las tablas al arrancar si no existen. |
| `schemas.py` | Define con Pydantic la forma de los datos que entran y salen. |
| `security.py` | Contraseñas (Argon2), sesiones y cookies. |
| `ratelimit.py` | Límite de intentos de login fallidos. |
| `routes/auth.py` | `/api/auth/...`: registro, entrar, salir, "quién soy", exportar y borrar la cuenta. |
| `routes/books.py` | `/api/books`, `/api/tags` y `/api/stats`. |
| `routes/site.py` | Las páginas HTML, `robots.txt` y `sitemap.xml`. |

## Anatomía de una ruta

```python
@router.get("/books/{book_id}", response_model=LibraryEntry)
def get_book(book_id: int, user: dict = Depends(current_user), conn: Connection = Depends(get_conn)):
    return _fetch_entry(conn, user["id"], book_id)
```

- `@router.get(...)` es un **decorador**: le dice a FastAPI "cuando llegue un GET a esta ruta, llama a esta función".
- `{book_id}` en la ruta y `book_id: int` en la función: FastAPI saca el número de la URL y comprueba que es un entero.
- `Depends(current_user)` es una **dependencia**. Antes de ejecutar la función, FastAPI llama a `current_user`, que lee la cookie y busca la sesión. Si no hay sesión, responde 401 y la función ni se ejecuta.
- `Depends(get_conn)` es otra dependencia, que da una conexión a la base de datos y la cierra al terminar.
- `response_model=LibraryEntry`: FastAPI filtra y valida lo que devolvemos con ese esquema.

## SQL seguro

Nunca se mete un valor en el SQL con f-strings:

```python
# MAL: si tag fuera  x' OR '1'='1  devolvería datos de todo el mundo
conn.execute(f"SELECT * FROM tags WHERE name = '{tag}'")

# BIEN: psycopg manda el valor aparte y la base de datos nunca lo trata como SQL
conn.execute("SELECT * FROM tags WHERE name = %s", [tag])
```

Y **todas** las consultas de la biblioteca filtran por `user_id`. Esa es la regla que impide que una persona vea o cambie los libros de otra.

## Transacciones

`get_conn` usa `with psycopg.connect(...)`. Si la función termina bien, se hace `COMMIT`; si salta un error a mitad, se hace `ROLLBACK`. Por eso añadir un libro, que inserta en cinco tablas, es "todo o nada".

## La documentación automática

Con el servidor arrancado, abre http://localhost:8000/docs. Ahí aparecen todas las rutas, con qué datos esperan y qué devuelven, y puedes probarlas con el botón *Try it out*.

Sirve muy bien para probar el registro, el login y las rutas GET. Las rutas que cambian datos (POST, PATCH, PUT y DELETE) responderán 403 cuando ya tengas la sesión iniciada. Es la protección CSRF del capítulo 4 haciendo su trabajo: esas peticiones necesitan la cabecera `X-CSRF-Token`, que el frontend añade solo y que `/docs` no sabe añadir. Para probarlas, usa la propia web.
