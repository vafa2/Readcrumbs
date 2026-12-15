# 3. El frontend: lo que ve el navegador

El frontend vive en `frontend/`. Son archivos que el navegador descarga y muestra tal cual. No hay frameworks ni nada que compilar: solo HTML, CSS y JavaScript.

- **HTML** dice *qué hay* en la página: un título, un formulario, una lista.
- **CSS** dice *cómo se ve*: colores, letras, tamaños, posiciones.
- **JavaScript** dice *qué pasa* cuando haces algo: pulsar un botón, escribir en un buscador.

## Los archivos

```
frontend/
├── index.html          ← portada pública (la que ve Google)
├── entrar.html         ← entrar y crear cuenta
├── biblioteca.html     ← tu biblioteca (solo con sesión)
├── privacidad.html     ← qué datos se guardan
├── 404.html            ← página para direcciones que no existen
└── assets/
    ├── site.webmanifest  ← datos para "instalar" la web en el móvil
    ├── css/
    │   ├── base.css        ← colores, letras y piezas comunes (empieza por aquí)
    │   ├── portada.css     ← portada, privacidad y 404
    │   ├── entrar.css
    │   └── biblioteca.css
    ├── js/
    │   ├── api.js          ← todas las llamadas al backend
    │   ├── entrar.js
    │   └── biblioteca.js
    ├── fonts/              ← las tipografías, dentro del proyecto
    └── img/                ← favicon, iconos e imagen para compartir
```

El backend (`backend/app/routes/site.py`) sirve cada página en una dirección limpia: `/` → `index.html`, `/entrar` → `entrar.html`, etc. Antes de enviarla cambia el texto `%SITE_URL%` por el dominio real. Todo lo de `assets/` se sirve tal cual en `/assets/...`.

## La identidad visual

*Readcrumbs* une *read* (leer) y *breadcrumbs* (migas de pan): las migas que vas dejando por el camino para saber volver. Cada libro que lees deja una, y todo el diseño sale de esa idea.

- **La miga.** Es la pieza que se repite en todo el sitio. En el logo hay un rastro de migas que van menguando. Hay migas caídas bajo la balda de la portada, una en cada fila de la biblioteca con el color de su estante, y las notas del 1 al 5 también son migas. Cada una es un cuadrado recortado con `clip-path` en un polígono irregular (`.miga` en `base.css`). Hay tres formas (`.miga`, `.miga--2` y `.miga--3`) para que, puestas en fila, no parezcan todas iguales.
- **Los colores** salen del pan y del papel, todos apagados: fondo de papel gris verdoso (no crema), tinta verde casi negra y *corteza*, el color de la corteza del pan, para las migas. Cada estante tiene su color: *pizarra* (azul grisáceo) para "Quiero leer", *corteza* para "Leyendo" y *musgo* (verde) para "Leído". La corteza clara no tiene contraste suficiente para leerse como texto sobre el papel, así que para texto se usa `--corteza-texto`, una versión más oscura.
- **Las letras.** *Literata* es una tipografía con serifa diseñada para leer libros en pantalla, y se usa en el logo, los títulos, las reseñas y todo lo que "es del libro". *Instrument Sans*, sin serifa, se usa en botones, formularios y todo lo que "es de la aplicación". El nombre se escribe en minúsculas en el logo (`readcrumbs`) y con mayúscula en los textos (Readcrumbs).
- **Composición de libro, no de aplicación.** La portada se organiza como un libro: un índice con números romanos y puntos guía, una ficha de biblioteca de cartulina y un colofón en el pie. La biblioteca es un registro de filas, no una cuadrícula de portadas. Las notas se dibujan como migas, no como estrellas.
- **Modo oscuro automático.** Si tu sistema está en modo oscuro, la web también. Solo cambian los valores de las variables de color (ver más abajo).

## CSS: las ideas que hay que conocer

### Variables

Al principio de `base.css` está el bloque `:root { ... }` con todas las decisiones de diseño:

```css
:root {
  --papel: #eef0eb;
  --tinta: #22302b;
  --corteza: #c27a3e;
  ...
}
```

Después se usan así: `color: var(--tinta);`. Si cambias `--corteza`, cambian todas las migas de la web. El modo oscuro es solo otro bloque que da otros valores a las mismas variables dentro de `@media (prefers-color-scheme: dark)`.

### Nombres de clase

Las clases siguen un patrón llamado **BEM**: `bloque__parte--variante`. Por ejemplo, `.libro` es la fila entera, `.libro__titulo` es su título y `.boton--hueco` es la variante del botón sin relleno. Así, al leer el HTML se sabe qué pertenece a qué.

### Rejilla (`grid`) y `flex`

- `display: grid` coloca los elementos en filas y columnas. La portada usa 12 columnas (`grid-template-columns: repeat(12, ...)`) y el texto ocupa 7 (`grid-column: 1 / span 7`).
- `display: flex` coloca los elementos en una sola línea, como los botones de la cabecera.

### Responsive

`@media (max-width: 40rem) { ... }` aplica reglas solo en pantallas estrechas (móviles). Además, los tamaños de letra usan `clamp(mínimo, ideal, máximo)` para crecer poco a poco con la pantalla.

## JavaScript: cómo habla con el backend

### Módulos

Las páginas cargan su script con `<script type="module" src="...">`. Un módulo puede importar funciones de otro:

```js
import { cuenta, libros } from "./api.js";
```

### `api.js`: una sola puerta

Todas las peticiones pasan por la función `pedir` de `api.js`, que:

1. Envía y recibe JSON con `fetch`, la función del navegador para hacer peticiones HTTP.
2. En las peticiones que cambian algo (POST, PUT, PATCH, DELETE) lee la cookie `csrf_token` y la copia en la cabecera `X-CSRF-Token`. Es la protección CSRF del capítulo 4.
3. Si el servidor responde con un error, lanza un `ErrorApi` con el código (401, 404...) y un mensaje en español.

`async` y `await` sirven para esperar la respuesta sin congelar la página:

```js
const persona = await cuenta.yo();   // espera a que responda /api/auth/me
```

### Pintar sin riesgos (XSS)

Un ataque XSS consiste en colar código en la página, por ejemplo con un libro titulado `<img src=x onerror=...>`. Para que eso no pase, el texto que escribe la persona se mete **siempre** con `textContent`, que lo trata como texto, y **nunca** con `innerHTML`, que lo interpretaría como HTML. Las filas de la biblioteca se crean copiando una `<template>` del HTML y rellenando sus huecos con `textContent`.

La CSP del backend añade una segunda capa: aunque alguien lograra colar un `<script>`, el navegador no lo ejecutaría. Por eso no hay código JavaScript ni `style=""` dentro de los HTML.

### La biblioteca, paso a paso

`biblioteca.js` está ordenado por secciones numeradas:

1. **Estado**: un objeto `estado` con los libros y los filtros elegidos.
2. **Arranque**: pide `/api/auth/me`. Si responde 401, te manda a `/entrar`. Si no, carga los libros con `/api/books`.
3. **Pintar**: filtra y ordena los libros en el navegador (sin volver a llamar al servidor), crea las filas y escribe la frase de resumen.
4. **Añadir libro**: busca en [Open Library](https://openlibrary.org), un catálogo abierto y gratuito, y rellena el formulario con el resultado. La búsqueda espera 350 ms a que dejes de escribir y cancela la anterior con `AbortController`.
5. **Ficha**: al guardar, compara con lo que había y envía solo lo que ha cambiado (`PATCH /api/books/{id}`). La reseña va aparte (`PUT /api/books/{id}/review`).
6. **Cuenta**: menú, salir, descargar tus datos y borrar la cuenta (pide otra vez la contraseña, por si alguien encuentra tu sesión abierta).

## Accesibilidad

Que la web la pueda usar cualquiera, también con teclado o con un lector de pantalla:

- Todo funciona con el teclado. `Tab` avanza y el elemento activo siempre se ve (`:focus-visible`). En las pestañas, las flechas cambian de pestaña.
- Las ventanas emergentes usan `<dialog>`, que es nativo: mantiene el foco dentro y se cierra con `Escape`.
- Los atributos `aria-*` dan información extra a los lectores de pantalla. Por ejemplo, `aria-selected` dice qué pestaña está activa y `aria-live` lee en voz alta los mensajes que aparecen.
- Las imágenes decorativas llevan `aria-hidden="true"` o `alt=""` para que no se lean.
- Los colores de texto cumplen el contraste mínimo, y si pides al sistema menos animaciones, se desactivan (`prefers-reduced-motion`).

## SEO: que Google la encuentre

Solo la portada y la página de privacidad deben aparecer en Google. En `index.html`:

- `<title>` y `<meta name="description">` son el título y el texto del resultado de búsqueda.
- `<link rel="canonical">` es la dirección "oficial" de la página.
- Las etiquetas `og:*` y `twitter:*` controlan la tarjeta que aparece al compartir el enlace, con `assets/img/og-image.png` (1200×630).
- El bloque `<script type="application/ld+json">` no es código: son datos estructurados que le explican a Google qué es la web.

`entrar.html`, `biblioteca.html` y `404.html` llevan `<meta name="robots" content="noindex">` para que Google no las muestre.

## Tipografías propias

Las fuentes están en `assets/fonts/` en vez de cargarse desde Google Fonts. Así la web va más rápida, no envía la IP de cada visitante a otra empresa (en Europa eso cuenta como dato personal) y cumple la CSP, que solo permite fuentes del propio dominio. Todas tienen licencia libre SIL OFL; los textos de las licencias están en la misma carpeta.

## Para practicar

- Cambia `--corteza` en `base.css` por otro color y mira cómo cambia toda la web.
- Añade un orden nuevo en el selector "Orden" (por ejemplo, por año): una `<option>` en `biblioteca.html` y una entrada en el objeto `ordenes` de `biblioteca.js`.
- Usa `GET /api/stats` para mostrar la nota media en el resumen de la biblioteca.
