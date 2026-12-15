# 5. Publicar Readcrumbs en internet (gratis) y aparecer en Google

Ahora mismo Readcrumbs solo funciona en tu ordenador (`localhost`). Para que cualquiera pueda entrar hacen falta tres cosas:

1. **Un servidor** que ejecute el backend de Python las 24 horas: usaremos **Render**.
2. **Una base de datos** en internet: usaremos **Neon**, que es Postgres en la nube.
3. **Una dirección** (dominio) para encontrarla: Render te da una gratis.

Todo con planes gratuitos.

## ¿Qué es un dominio?

Los ordenadores de internet se localizan por números (direcciones IP, como `216.24.57.1`). Un **dominio** es un nombre fácil de recordar, como `readcrumbs.onrender.com`, que apunta a ese número. La "agenda" que traduce nombres a números se llama **DNS**.

Hay dos tipos de dirección:

| Tipo | Ejemplo | Precio |
|---|---|---|
| **Subdominio** de un servicio | `readcrumbs.onrender.com` | Gratis. Render te lo da al publicar, con HTTPS incluido. |
| **Dominio propio** | `readcrumbs.es`, `readcrumbs.app` | De pago, unos 10-15 € al año. |
| **Dominio propio gratuito** | `readcrumbs.eu.org` | Gratis, pero hay que pedirlo y la aprobación puede tardar semanas o meses. |

**Recomendación:** empieza con `readcrumbs.onrender.com`. Google indexa los subdominios igual que cualquier otra web, y más adelante puedes añadir un dominio propio sin tocar el código, cambiando solo la variable `SITE_URL`.

Si quieres probar con el gratuito `eu.org`, se pide en https://nic.eu.org. Necesita un servicio de DNS gratuito (por ejemplo Cloudflare) y, cuando te lo aprueben, se conecta a Render en *Settings → Custom Domains*.

## Paso 1. Base de datos en Neon

1. Entra en https://neon.com y crea una cuenta. Puedes entrar con tu cuenta de GitHub.
2. Crea un proyecto llamado `readcrumbs` y elige una región de Europa (por ejemplo, Frankfurt).
3. En *Connect*, copia la **connection string**. Es algo así:
   `postgresql://usuario:contraseña@ep-algo-123.eu-central-1.aws.neon.tech/neondb?sslmode=require`
4. Guárdala en un sitio seguro: es la llave de tu base de datos. **Nunca la subas a GitHub.**

No hace falta crear las tablas: el backend lo hace solo la primera vez que arranca.

El plan gratuito incluye 1 GB, de sobra para miles de usuarios con sus bibliotecas. La base de datos se "duerme" tras 5 minutos sin uso y se despierta en menos de un segundo.

## Paso 2. Servidor en Render

1. Entra en https://render.com y crea una cuenta con GitHub. Dale acceso al repositorio `readcrumbs`.
2. Pulsa **New → Blueprint** y elige el repositorio. Render lee el fichero `render.yaml` y lo configura todo.
3. Te pedirá los valores que faltan:
   - `DATABASE_URL`: la connection string de Neon.
   - `SITE_URL`: la dirección que tendrá la web, por ejemplo `https://readcrumbs.onrender.com`. Si el nombre `readcrumbs` ya está cogido, Render te asignará otro (como `readcrumbs-ab12`); en ese caso, vuelve luego y corrige `SITE_URL` en *Environment*.
   - `GOOGLE_VERIFICATION_FILE`: déjalo vacío de momento.
   - `GOOGLE_BOOKS_KEY`: la clave de Google Books para las sinopsis en español (ver docs/02-backend.md). Si la dejas vacía, la web funciona igual, con las sinopsis de Open Library.
4. Pulsa **Apply**. En unos minutos la web estará en `https://<nombre>.onrender.com`.

A partir de aquí, **cada vez que hagas push a `main`, Render vuelve a publicar la web sola**.

Lo que hay que saber del plan gratuito de Render: si nadie entra en 15 minutos, el servidor se duerme, y la siguiente visita tarda alrededor de un minuto en cargar. Después va normal. Para un proyecto que empieza no es un problema.

## Paso 3. Aparecer en Google

Google encuentra las webs solo, pero tarda. Para acelerarlo y ver cómo te va, usa **Google Search Console**, que es gratis.

1. Entra en https://search.google.com/search-console con tu cuenta de Google.
2. Añade una propiedad de tipo **Prefijo de URL** con tu dirección, por ejemplo `https://readcrumbs.onrender.com`.
3. Elige el método de verificación **Archivo HTML**. Google te da un archivo llamado algo como `google1a2b3c4d5e6f.html`. No hace falta descargarlo: copia solo su **nombre**.
4. En Render, en *Environment*, pon ese nombre en `GOOGLE_VERIFICATION_FILE` y guarda. Render reinicia la web.
5. Vuelve a Search Console y pulsa **Verificar**.
6. En el menú **Sitemaps**, añade `sitemap.xml` y envíalo.
7. En **Inspección de URLs**, pega la dirección de la portada y pulsa **Solicitar indexación**.

En unos días, a veces un par de semanas, Readcrumbs empezará a salir al buscar "Readcrumbs diario de lecturas".

## Qué hace Readcrumbs para gustarle a Google (SEO)

SEO (*Search Engine Optimization*) es preparar la web para que los buscadores la entiendan bien.

| Pieza | Dónde | Para qué |
|---|---|---|
| `<title>` y `<meta name="description">` | `frontend/index.html` | El título y el texto que Google muestra en los resultados. |
| `<link rel="canonical">` | páginas públicas | La dirección "oficial" de cada página, para que no cuente como duplicada. |
| Etiquetas Open Graph (`og:`) | `index.html` | La tarjeta con imagen que aparece al compartir el enlace en WhatsApp o en redes. |
| Datos estructurados (JSON-LD) | `index.html` | Le explican a Google que es una aplicación web gratuita. |
| `robots.txt` | lo genera `routes/site.py` | Le dice a los buscadores que no entren en `/api/`. |
| `sitemap.xml` | lo genera `routes/site.py` | La lista de páginas públicas que queremos que indexe. |
| `noindex` | entrar, biblioteca y 404 | Páginas que no tiene sentido mostrar en Google. |
| `lang="es"`, HTTPS y web rápida | todo | Google prioriza webs seguras, rápidas y que funcionan bien en móvil. |

El marcador `%SITE_URL%` que verás en el HTML lo cambia el backend por la dirección real. Así las etiquetas llevan el dominio correcto tanto en tu ordenador como en internet.

## La app de escritorio

La app de Windows abre esta misma web publicada, así que primero tiene que estar en Render. Todo en [el capítulo 7](07-app-de-escritorio.md).

## Más adelante: Google Play y App Store

La web ya incluye un `site.webmanifest`, que es el primer paso para convertirla en una **PWA** (una web que se instala como una app). A partir de una PWA se puede publicar en Google Play con herramientas como Bubblewrap o PWABuilder. La cuenta de desarrollador de Google Play cuesta un pago único de 25 $ y la de Apple 99 $ al año. Eso será otro capítulo.
