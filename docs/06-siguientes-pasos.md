# 6. Ejercicios y siguientes pasos

Ideas para seguir aprendiendo, más o menos de menos a más difícil. Cada una toca una parte distinta del proyecto.

## Base de datos
- [ ] Añadir una columna `notes` a `user_books` para apuntes privados. Cómo se cambia una tabla que ya tiene datos: `ALTER TABLE`.
- [ ] Guardar el libro "favorito" del año. ¿Columna nueva o tabla nueva? ¿Por qué?
- [ ] Evitar libros duplicados en el catálogo cuando dos personas añaden el mismo (pista: usar el ISBN o la clave de Open Library).

## Backend
- [ ] Ruta `GET /api/stats/years`: cuántos libros terminaste cada año (`GROUP BY date_part('year', finished_at)`).
- [ ] Cambiar contraseña: `POST /api/auth/password` que pida la actual y la nueva.
- [ ] "Olvidé mi contraseña": exige enviar emails (un servicio como Resend o Brevo tiene plan gratuito).
- [ ] Tests automáticos con `pytest` y el `TestClient` de FastAPI.

## Producto
- [ ] Perfil público opcional (`/@usuario`) con los libros leídos. Además ayudaría al SEO, porque serían páginas nuevas que Google puede indexar.
- [ ] Objetivo de lectura anual ("quiero leer 24 libros este año") con barra de progreso.
- [ ] Importar la biblioteca desde un CSV.

## Publicación
- [ ] Publicar en Render y Neon (capítulo 5).
- [ ] Convertir la web en PWA instalable (service worker + manifest).
- [ ] Llevarla a Google Play con PWABuilder o Bubblewrap.

## App de escritorio (capítulo 7)
- [ ] Publicar la primera versión (`v1.0.0`) en GitHub Releases.
- [ ] Recordar el tamaño y la posición de la ventana al cerrarla (pista: guardar `ventana.getBounds()` en un JSON dentro de `app.getPath("userData")`).
- [ ] Versión para Linux en AppImage (gratis).
- [ ] Un aviso de "novedades" dentro de la app tras actualizarse, leyendo las notas de la release.
