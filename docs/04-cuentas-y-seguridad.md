# 4. Cuentas y seguridad

Una web con cuentas tiene que cuidar varias cosas. Así lo resuelve Readcrumbs.

## Contraseñas: nunca en claro

Al registrarte, `security.hash_password` pasa la contraseña por **Argon2** y guarda solo el resultado (el *hash*), algo como `$argon2id$v=19$m=19456,t=2,p=1$...`. Para comprobar un login se vuelve a calcular y se compara. Si alguien robara la base de datos, no podría leer ninguna contraseña. Argon2 es lento y gasta memoria a propósito, para que probar millones de contraseñas cueste muchísimo.

Ese gasto de memoria tiene un precio en un servidor pequeño. Por eso usamos los parámetros mínimos que recomienda OWASP (19 MiB por cálculo, en vez de los 64 MiB por defecto) y un **semáforo** que deja hacer como mucho 4 cálculos a la vez. Si algún día cambiamos los parámetros, `needs_rehash` rehace el hash de cada persona la próxima vez que entra.

## Sesiones con cookie

Al entrar:

1. El servidor genera un token aleatorio de 32 bytes con `secrets.token_urlsafe`.
2. Guarda en la tabla `sessions` el **hash** del token (no el token) junto con tu `user_id` y la fecha de caducidad, a 30 días.
3. Manda el token al navegador en la cookie `readcrumbs_session`.

En cada petición, el navegador devuelve la cookie y `current_user` busca la sesión. La cookie tiene tres atributos importantes:

| Atributo | Para qué |
|---|---|
| `HttpOnly` | El JavaScript de la página no puede leerla. Si alguien colara código malicioso, no podría robar la sesión. |
| `SameSite=Lax` | El navegador no la envía en peticiones POST que vienen de otras webs. |
| `Secure` (solo en producción) | Solo viaja por HTTPS, cifrada. Se activa sola cuando `SITE_URL` empieza por `https://`. |
| Prefijo `__Host-` (solo en producción) | El navegador solo acepta la cookie si es `Secure` y pertenece exactamente a este dominio, así que ninguna otra web, ni siquiera un subdominio, puede sustituirla. |

## CSRF

CSRF (*Cross-Site Request Forgery*) es cuando una web maliciosa intenta que tu navegador haga algo en Readcrumbs en tu nombre, aprovechando que tienes la sesión iniciada. Hay dos defensas:

1. `SameSite=Lax`, ya explicado.
2. **Double submit cookie**: al entrar recibes también la cookie `csrf_token`, que el JavaScript sí puede leer. En cada POST, PUT, PATCH o DELETE, el frontend copia su valor en la cabecera `X-CSRF-Token`. El middleware `csrf_protect` (en `main.py`) comprueba que cookie y cabecera coinciden. Otra web no puede leer tus cookies de Readcrumbs, así que no puede poner la cabecera correcta.

Entrar y crear cuenta (`/api/auth/login` y `/api/auth/signup`) no piden el token, porque son justo las rutas que lo dan: si el navegador conservara una cookie de sesión vieja sin su token, no podrías volver a entrar. Siguen protegidas porque solo aceptan JSON, y una web ajena no puede enviar JSON a Readcrumbs sin que el navegador lo bloquee.

**Un detalle al salir.** Para borrar una cookie, el servidor la vuelve a enviar caducada y con los mismos atributos. Con el prefijo `__Host-` el navegador exige `Secure` también al borrarla; si falta, ignora la orden y la sesión vieja se queda guardada. Por eso `end_session` repite `secure`, `httponly` y `samesite`.

## Límite de intentos

`ratelimit.py` cuenta los intentos recientes y responde **429** cuando alguien se pasa:

| Qué | Límite |
|---|---|
| Logins fallidos de una cuenta desde una misma IP | 8 cada 15 minutos |
| Logins fallidos de una cuenta en total | 50 cada 15 minutos |
| Logins fallidos desde una IP (a cualquier cuenta) | 30 cada 15 minutos |
| Cuentas nuevas desde una IP | 5 cada hora |

¿Por qué tantas reglas? Si solo contáramos por cuenta, cualquiera podría bloquear la tuya fallando 8 veces a propósito. Contando por (cuenta, IP), quien falla se bloquea a sí mismo, y tú puedes seguir entrando desde tu casa. El límite de registros evita que alguien cree miles de cuentas falsas.

**Ojo con la IP.** En internet, Render pone un *proxy* delante de la app, y la IP del visitante llega en la cabecera `X-Forwarded-For`. El visitante puede escribir lo que quiera al principio de esa cabecera, así que `client_ip` solo se fía de la **última** entrada, que es la que añade Render (y solo si `TRUST_PROXY=true`).

## No dar pistas

- Si el email no existe o la contraseña es incorrecta, el mensaje es el mismo: "Email o contraseña incorrectos".
- Si el email no existe, igualmente se calcula un hash de mentira (`verify_dummy`) para tardar lo mismo. Si no, midiendo el tiempo de respuesta se podría averiguar qué emails tienen cuenta.

## Cabeceras de seguridad

El middleware `security_headers` añade a cada respuesta:

- **Content-Security-Policy**: una lista blanca de orígenes desde los que la página puede cargar scripts, estilos, fuentes e imágenes. Por eso en el frontend no hay `<script>` con código dentro, ni `onclick=""`, ni `style=""`: todo va en ficheros `.js` y `.css` propios. Las imágenes solo pueden venir de nuestra propia web (`img-src 'self'`): las portadas de Open Library las servimos nosotros desde `/portadas/`.
- `X-Content-Type-Options: nosniff` y `Referrer-Policy`: pequeños endurecimientos del navegador.
- `Permissions-Policy: camera=(), microphone=(), geolocation=()`: ninguna página, ni siquiera la nuestra, puede pedir la cámara, el micrófono o la ubicación. La web no los necesita: escanear códigos de barras será cosa de la app del móvil.
- `Strict-Transport-Security` (solo en producción): obliga a usar siempre HTTPS.
- `Cache-Control`: cuánto puede guardar el navegador cada respuesta. La API nunca se guarda (`no-store`). El HTML, el CSS y el JS se guardan pero se comprueban antes de usarlos (`no-cache`), para que después de publicar una versión nueva nadie vea la página con los estilos viejos. Ver `cache_control` en `main.py`.

## Quién ve qué

Con amigos, la privacidad ya no es solo "cada uno lo suyo". Las reglas son estas, y la página `/privacidad` las cuenta igual:

| Quién | Qué ve |
|---|---|
| Solo tú | Tu email, tus notas y citas del diario, qué libros hay en cada colección y los libros que marcaste "No me interesa". |
| Tus amigos | Qué lees y por qué página vas, tus notas del 1 al 5, tus reseñas (con los spoilers tapados), tus estanterías y tu actividad. |
| Cualquiera | Los rankings y las medias de cada libro, siempre **agregados**: "4,6 de media con 12 notas", nunca la nota de una persona concreta. |

En el código eso se traduce en dos reglas:

1. Las rutas que enseñan algo de otra persona (`/api/friends/{usuario}`, la actividad, las rachas, las recomendaciones) comprueban antes con `are_friends` que de verdad sois amigos. Si no, responden 404 ("no encontrado").
2. Las rutas públicas de `catalog.py` solo devuelven medias, recuentos y porcentajes.

Buscar personas (`/api/users/search`) encuentra por el principio del nombre de usuario o del nombre, y solo devuelve esos dos datos: nunca el email.

### Lo que puedes cambiar en Ajustes

- **Quién ve tu biblioteca** (`library_visibility`): tus amigos o solo tú. Con "Solo yo", tus amigos ven tu perfil pero no tus libros.
- **Mostrar qué estás leyendo** (`show_reading`): si lo apagas, tus amigos no ven tus "leyendo" ni por qué página vas.
- **Que te encuentren al buscar** (`discoverable`): si lo apagas, no sales en la búsqueda de personas.

Las rutas lo respetan con dos piezas de `common.py`: `sharing_friend_ids` (amigos que comparten su biblioteca) y `reading_visible_ids` (amigos que enseñan lo que leen).

## Cambiar el nombre de usuario y la contraseña

- **Nombre de usuario**: `GET /api/auth/username-available` dice mientras escribes si está libre; `PATCH /api/auth/me` lo guarda. La base de datos también lo comprueba (es `UNIQUE`), por si dos personas lo piden a la vez.
- **Contraseña**: `POST /api/auth/password` pide la actual. Si no coincide responde 403. Si coincide, guarda la nueva (con Argon2) y cierra las demás sesiones abiertas, por si alguien tenía la tuya.

## Volver a donde estabas, sin abrir la puerta a otras webs

Si abres `/amigos` sin sesión, te manda a `/entrar?volver=/amigos` y, al entrar, vuelves ahí. Parece inocente, pero es una trampa conocida (*open redirect*): alguien podría enviarte un enlace a `/entrar?volver=https://web-falsa.com` para que, tras escribir tu contraseña en la web de verdad, acabes en una copia. Por eso `entrar.js` solo acepta un `volver` que empiece por una sola `/` (una página de Readcrumbs) y, si no, te lleva a la biblioteca.

## Tus datos (RGPD)

En Europa, quien usa una web tiene derecho a llevarse sus datos y a borrarlos. Para eso están:

Los dos están en Ajustes → Tus datos.

- `GET /api/auth/export`: descarga todo en un JSON, también el diario, las colecciones, los días de lectura y las amistades.
- `DELETE /api/auth/me` con `{"password": "..."}`: borra la cuenta. Pide la contraseña otra vez, por si alguien encuentra tu sesión abierta. Gracias a `ON DELETE CASCADE` desaparece todo lo tuyo.

Y la página `/privacidad` explica qué se guarda. Solo hay una cookie, y es imprescindible para la sesión, así que no hace falta el típico aviso de cookies.
