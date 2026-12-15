# 6. Ejercicios y siguientes pasos

Ideas para seguir aprendiendo, más o menos de menos a más difícil. Cada una toca una parte distinta del proyecto.

## Base de datos
- [ ] Escribir tu primera migración (`db/migraciones/003_...sql`): por ejemplo, una columna `favorite` en `user_books` para marcar el libro favorito del año. ¿Columna nueva o tabla nueva? ¿Por qué?
- [ ] Un índice que acelere el ranking cuando haya miles de notas. Pista: `EXPLAIN ANALYZE` delante de la consulta de `_ranking` dice qué tarda.

## Backend
- [ ] Cuando Readcrumbs tenga muchas cuentas: volver a enseñar en Inicio el ranking con nuestras notas (`/api/rankings`), o mezclarlo con el de Open Library (por ejemplo, la mitad de cada uno).
- [ ] Ruta `GET /api/years`: cuántos libros terminaste cada año (`GROUP BY date_part('year', finished_at)`), para comparar un año con otro en "Tu año en migas".
- [ ] Cambiar contraseña: `POST /api/auth/password` que pida la actual y la nueva.
- [ ] "Olvidé mi contraseña": exige enviar emails (un servicio como Resend o Brevo tiene plan gratuito).
- [ ] Tests automáticos con `pytest` y el `TestClient` de FastAPI. Empieza por las funciones puras de `common.py`, como `streak_length`: no necesitan base de datos.
- [ ] Avisos (en la web o por email) cuando alguien te manda una solicitud de amistad o cuando tu racha está a punto de romperse.

## Producto
- [ ] Perfil público opcional (`/@usuario`) con los libros leídos. Además ayudaría al SEO, porque serían páginas nuevas que Google puede indexar.
- [ ] Una página pública por libro (`/libro/kokoro`) con su media, sus ánimos y sus reseñas sin spoilers: más páginas para Google.
- [ ] Traducir las reseñas escritas en otro idioma con un botón "Traducir". Necesita un servicio de traducción (DeepL, Google Translate...), con su clave y su coste, y guardar la traducción para no pagarla dos veces.
- [ ] Más idiomas: basta con otro diccionario como `en.js` y otra opción en Ajustes.
- [ ] Transiciones y pequeñas animaciones entre pestañas (la API *View Transitions* del navegador).

## Publicación
- [x] Publicar en Render y Neon (capítulo 5).
- [ ] Convertir la web en PWA instalable (service worker + manifest).
- [ ] Llevarla a Google Play con PWABuilder o Bubblewrap.
- [ ] La **app del móvil**, con el escáner de códigos de barras: apuntas a la contraportada y el libro aparece solo. Cuando esté publicada, pon su enlace en `ENLACE_APP_MOVIL` (`anadir.js`) y el botón "Descargar la app" del aviso de la web se activa.
- [ ] El **widget** de la pantalla de inicio ("vas por la página 120 de Kokoro", "racha de 12 días") necesita una app nativa de móvil: una web no puede poner widgets. Queda para cuando haya app para iPhone o Android.

## App de escritorio (capítulo 7)
- [ ] Recordar el tamaño y la posición de la ventana al cerrarla (pista: guardar `ventana.getBounds()` en un JSON dentro de `app.getPath("userData")`).
- [ ] Versión para Linux en AppImage (gratis).
- [ ] Un aviso de "novedades" dentro de la app tras actualizarse, leyendo las notas de la release.
