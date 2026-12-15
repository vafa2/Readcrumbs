# 0. Cómo funciona todo junto

Readcrumbs tiene tres piezas que hablan entre sí:

```
  Navegador                    Servidor (Python)                 Base de datos
 ┌───────────┐   HTTP + JSON   ┌──────────────────┐     SQL      ┌──────────────┐
 │ HTML, CSS │ ──────────────> │ FastAPI          │ ───────────> │ PostgreSQL   │
 │ JavaScript│ <────────────── │ (backend/app/)   │ <─────────── │ (tablas)     │
 └───────────┘                 └──────────────────┘              └──────────────┘
```

1. **El navegador** pide una página, por ejemplo `/biblioteca`. El servidor le devuelve el HTML, y el HTML carga su CSS (el aspecto) y su JavaScript (el comportamiento).
2. **El JavaScript** pide los datos a la API con `fetch("/api/books")`. Es una petición HTTP, igual que cuando abres una web, pero la respuesta es JSON en vez de HTML.
3. **FastAPI** recibe la petición y comprueba quién eres mirando la cookie de sesión. Después ejecuta una consulta SQL filtrando por tu usuario y devuelve el resultado como JSON.
4. **El JavaScript** recibe el JSON y "pinta" los libros en la página.

Cuando cambias algo, como el estado de un libro, el camino es el mismo pero al revés. El JavaScript manda un `PATCH /api/books/3` con `{"status": "leido"}`, FastAPI valida los datos y ejecuta un `UPDATE` en Postgres.

## Vocabulario mínimo

| Palabra | Qué significa |
|---|---|
| **Cliente / servidor** | El cliente (navegador) pide cosas; el servidor (Python) responde. |
| **HTTP** | El "idioma" de la web. Cada petición tiene un método (GET, POST, PATCH, PUT, DELETE) y una ruta (`/api/books`). |
| **API** | El conjunto de rutas que el servidor ofrece para leer y cambiar datos. |
| **JSON** | Un formato de texto para datos: `{"title": "Kitchen", "rating": 5}`. Python lo ve como un diccionario y JavaScript como un objeto. |
| **Código de estado** | Un número que acompaña a cada respuesta: 200 OK, 201 creado, 204 hecho y sin contenido, 401 no has iniciado sesión, 403 prohibido, 404 no existe, 409 conflicto (ya existe), 422 datos inválidos, 429 demasiados intentos. |
| **Cookie** | Un dato pequeño que el servidor guarda en tu navegador y que el navegador le reenvía en cada petición. Es lo que mantiene tu sesión. |
| **Variables de entorno** | Configuración que vive fuera del código (en `.env` o en el panel del hosting), como la dirección de la base de datos. |

## Por dónde empezar a leer el código

1. `db/schema.sql`: qué datos guardamos.
2. `backend/app/main.py`: cómo se monta la app.
3. `backend/app/routes/books.py`: las rutas de la biblioteca, que son SQL dentro de funciones de Python.
4. `backend/app/security.py`: cómo funcionan el login y las sesiones.
5. `frontend/`: cómo se ve y cómo llama a la API.
