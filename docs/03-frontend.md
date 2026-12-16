# 3. El frontend: lo que ve el navegador

El frontend vive en `frontend/`. Son archivos que el navegador descarga y muestra tal cual. No hay frameworks ni nada que compilar: solo HTML, CSS y JavaScript.

- **HTML** dice *qué hay* en la página: un título, un formulario, una lista.
- **CSS** dice *cómo se ve*: colores, letras, tamaños, posiciones.
- **JavaScript** dice *qué pasa* cuando haces algo: pulsar un botón, escribir en un buscador.

## Los archivos

```
frontend/
├── index.html          ← Inicio: lo más leído ahora (pública, la que ve Google)
├── para-ti.html        ← Para ti: recomendaciones
├── amigos.html         ← Amigos: rachas, actividad y perfiles
├── biblioteca.html     ← tu biblioteca con estanterías, reto y colecciones
├── diario.html         ← el diario de lectura y el calendario de migas
├── entrar.html         ← entrar y crear cuenta
├── portada.html        ← la portada para quien no ha entrado (y "Sobre Readcrumbs" con sesión)
├── ajustes.html        ← Ajustes: cuenta, contraseña, privacidad, idioma, tema y tus datos
├── privacidad.html     ← qué datos se guardan y quién ve qué
├── 404.html            ← página para direcciones que no existen
└── assets/
    ├── site.webmanifest  ← datos para "instalar" la web en el móvil
    ├── css/
    │   ├── base.css        ← colores, letras, botones, migas y portadas (empieza por aquí)
    │   ├── app.css         ← lo común de la aplicación: cabecera, barra del móvil, baldas, ficha, diálogos
    │   ├── inicio.css, para-ti.css, amigos.css, biblioteca.css, diario.css
    │   ├── entrar.css      ← entrar, privacidad y 404
    │   ├── ajustes.css     ← la página de Ajustes
    │   └── portada.css     ← la portada pública
    ├── js/
    │   ├── api.js          ← todas las llamadas al backend
    │   ├── ui.js           ← piezas pequeñas: h(), portadas, migas, avatares, fechas en español
    │   ├── marco.js        ← la cabecera, la barra del móvil, el menú de tu cuenta y la sesión
    │   ├── tema.js         ← modo claro u oscuro (se carga antes de pintar)
    │   ├── ficha.js        ← el panel con la ficha de un libro
    │   ├── anadir.js       ← la hoja "Buscar libro" (botón de la cabecera en el ordenador, + en el móvil)
    │   ├── i18n.js         ← t(): traduce los textos al inglés si hace falta
    │   ├── en.js           ← el diccionario español → inglés
    │   ├── pie.js          ← el selector de idioma del pie (páginas sin sesión)
    │   ├── goodreads.js    ← lee el fichero .csv de Goodreads y lo envía por grupos (Ajustes)
    │   ├── ajustes.js, portada.js
    │   ├── dialogos.js     ← ventanas reutilizables: confirmar, actualizar página, anotar...
    │   ├── acciones.js     ← "Quiero leer", baldas y otras piezas que usan varias pestañas
    │   ├── openlibrary.js  ← búsquedas en Open Library
    │   └── inicio.js, para-ti.js, amigos.js, biblioteca.js, diario.js, entrar.js
    ├── fonts/              ← las tipografías, dentro del proyecto
    └── img/                ← favicon, iconos, imagen para compartir y portada/ (capturas de la portada)
```

El backend (`backend/app/routes/site.py`) sirve cada página en una dirección limpia: `/` → `index.html`, `/para-ti` → `para-ti.html`, etc. Antes de enviarla cambia el texto `%SITE_URL%` por el dominio real. Todo lo de `assets/` se sirve tal cual en `/assets/...`.

> **Ojo al cambiar un `.html`:** `site.py` lee las páginas una sola vez, al arrancar. Si cambias un HTML con el servidor en marcha, guarda también cualquier `.py` (o para y arranca el servidor) para que `--reload` lo vuelva a leer. Los `.css` y `.js` se ven al recargar la página.

## La identidad visual

*Readcrumbs* une *read* (leer) y *breadcrumbs* (migas de pan): las migas que vas dejando por el camino para saber volver. Cada libro que lees deja una, y todo el diseño sale de esa idea.

- **La miga.** Es la pieza que se repite en todo el sitio: en el logo, en las notas (de media en media miga), en la barra de progreso de lo que estás leyendo, en el reto del año, en el calendario del diario y en la semana de cada racha. Cada una es un cuadrado recortado con `clip-path` en un polígono irregular (`.miga` en `base.css`). Hay tres formas (`.miga`, `.miga--2` y `.miga--3`) para que, puestas en fila, no parezcan todas iguales.
- **Los colores.** Fondo casi blanco con un toque verde (`--papel`), tarjetas blancas, texto verde muy oscuro (`--tinta`) y paneles de verde hondo (`--verde-hondo`) para lo destacado, como el número 1 del ranking o la racha principal. El acento es *corteza*, el color de la corteza del pan. Cada estado tiene su color: *pizarra* (azul) para "Quiero leer", *corteza* para "Leyendo", *musgo* (verde) para "Leído" y gris para "Abandonado". Sin degradados grisáceos ni velos: los colores van limpios.
- **Las letras.** *Bricolage Grotesque* para titulares, números grandes y títulos de libros; *Hanken Grotesk* para todo lo demás. Las dos son de palo seco (sin serifa). El nombre se escribe en minúsculas en el logo (`readcrumbs`) y con mayúscula en los textos (Readcrumbs).
- **Las estanterías.** En la biblioteca los libros están de pie sobre baldas con profundidad: beige en modo claro y verde oscuro en modo oscuro, con la misma forma en los dos. Cada libro proyecta una sombra suave sobre la balda.
- **Modo claro y oscuro.** Por defecto sigue al sistema, y desde el menú de tu cuenta puedes fijar uno.

## CSS: las ideas que hay que conocer

### Variables

Al principio de `base.css` está el bloque `:root { ... }` con todas las decisiones de diseño:

```css
:root {
  --papel:    light-dark(#f5f7f3, #101715);
  --tinta:    light-dark(#1c2b25, #eef2ee);
  --corteza:  light-dark(#c8783a, #e89a5c);
  ...
}
```

Después se usan así: `color: var(--tinta);`. Si cambias `--corteza`, cambian todas las migas de la web.

`light-dark(claro, oscuro)` guarda los dos colores juntos y el navegador elige según el modo. ¿Qué modo? El que diga `color-scheme`: por defecto el del sistema, pero si eliges uno en el menú de tu cuenta, `tema.js` pone `data-tema="claro"` u `"oscuro"` en `<html>` y ese manda. Lo guarda en `localStorage`, un pequeño almacén del navegador, para recordarlo la próxima vez.

### Nombres de clase

Las clases siguen un patrón llamado **BEM**: `bloque__parte--variante`. Por ejemplo, `.libro` es la fila entera, `.libro__titulo` es su título y `.boton--hueco` es la variante del botón sin relleno. Así, al leer el HTML se sabe qué pertenece a qué.

### Rejilla (`grid`) y `flex`

- `display: grid` coloca los elementos en filas y columnas. La biblioteca, por ejemplo, tiene dos columnas: las estanterías y, a la derecha, el reto y las colecciones (`grid-template-columns: minmax(0, 1fr) 340px`).
- `display: flex` coloca los elementos en una sola línea, como los libros de una balda o los botones de la cabecera.
- `minmax(0, 1fr)` y `min-width: 0` evitan un fallo típico: sin ellos, una balda muy larga ensancha toda la página en el móvil en vez de desplazarse de lado.

### Responsive

Hay tres formatos, y no dependen solo del ancho sino también del **tipo de pantalla**. `@media (pointer: coarse)` es verdad cuando se maneja con el dedo (móviles y tablets) y falso con ratón o trackpad:

| Formato | Cuándo | Cómo se ve |
|---|---|---|
| Ordenador | Con ratón, a cualquier ancho desde 600 px | Cápsula de secciones arriba. Si la ventana se estrecha (por ejemplo, a media pantalla), la cabecera se encoge por pasos: "Buscar" se queda en la lupa, el logo en las migas... pero nunca pasa al formato del móvil. |
| Tablet | Táctil, de 701 a 1400 px (un iPad de 13" en horizontal mide 1376) | Como el móvil (cabecera con el logo y tu cuenta, barra flotante abajo con el +), pero más grande y con el contenido en varias columnas. |
| Móvil | Táctil hasta 700 px, o cualquier ventana de 600 px o menos | La barra flotante de abajo y todo en una columna. |

En los CSS se escribe así (la coma de un `@media` significa "o"):

```css
/* Móvil y tablet: cabecera sencilla y barra de abajo */
@media (max-width: 600px), (pointer: coarse) and (max-width: 1400px) { ... }
/* Solo móvil */
@media (max-width: 600px), (pointer: coarse) and (max-width: 700px) { ... }
```

Cuando el JavaScript necesita saberlo (por ejemplo, para calcular cuántos libros caben en una balda) usa `esMovil()` de `ui.js`, que pregunta lo mismo con `matchMedia`. Los tamaños de letra usan `clamp(mínimo, ideal, máximo)` para crecer poco a poco con la pantalla.

### Portadas dibujadas y *container queries*

Las portadas llegan de nuestro servidor (`/portadas/123-M.jpg`, ver [2. El backend](02-backend.md)). Las listas se pintan en cuanto llegan los datos, sin esperar a las imágenes: mientras llega cada portada se ve una provisional dibujada con el título, y la de verdad aparece encima con un fundido (`.portada--cargada`). Inicio también guarda lo que ya ha pedido y, cuando el navegador está libre (`requestIdleCallback`), prepara los otros periodos con sus portadas (`precargarPortadas()`); las etiquetas se piden en cuanto pasas el ratón por encima.

Esa portada dibujada (y la que se queda si un libro no tiene portada) la hace `ui.js` con su título, su autor y un color que sale del título, así que el mismo libro siempre tiene el mismo color. Como la misma portada puede salir pequeña en una lista o grande en la ficha, la letra se mide en unidades `cqi` (un porcentaje del ancho de la portada) gracias a `container-type: inline-size`. Es como un `@media`, pero mirando el tamaño de la caja en vez del de la pantalla.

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

Un ataque XSS consiste en colar código en la página, por ejemplo con un libro titulado `<img src=x onerror=...>`. Para que eso no pase, el texto que escribe la persona se mete **siempre** con `textContent`, que lo trata como texto, y **nunca** con `innerHTML`, que lo interpretaría como HTML.

Para no escribir `document.createElement` cien veces, `ui.js` tiene una función pequeña, `h()`:

```js
h("button", { class: "boton", on: { click: guardar } }, "Guardar")
// crea <button class="boton">Guardar</button> y le pone el clic
```

Por dentro usa `textContent` para los textos, así que todo lo que se pinta con `h()` está a salvo. Cuando hace falta un color o una medida que depende de los datos (la altura de una miga, el color de una portada), se pasa como variable CSS con `style.setProperty`, que la CSP sí permite.

La CSP del backend añade una segunda capa: aunque alguien lograra colar un `<script>`, el navegador no lo ejecutaría. Por eso no hay código JavaScript ni `style=""` dentro de los HTML.

### Avisar a las demás partes de la página

Cuando cambias algo en la ficha de un libro (lo terminas, le pones nota), la pantalla de detrás tiene que enterarse. `ui.js` lanza un evento propio, `readcrumbs:cambio`, con `anunciarCambio()`, y cada página lo escucha para volver a pintar lo que haga falta. Así la ficha no necesita saber en qué pestaña está.

### Cada pestaña, en pocas líneas

Todas empiezan igual: `iniciar({ pagina: "..." })` de `marco.js` comprueba la sesión, pinta la cabecera y la barra del móvil, y devuelve quién eres. Si la página es privada y no hay sesión, te manda a `/entrar?volver=/la-pagina` y, al entrar, vuelves a donde estabas.

- **Inicio** (`inicio.js`): pide lo más leído en Open Library del periodo elegido (hoy, semana, mes, año o siempre). El número 1 va en un panel verde con su sinopsis y del 2 al 7 en una lista con su nota y cuánta gente lo está leyendo. Debajo, lo que leen tus amigos, "Porque te gustó..." y las etiquetas (Fantasía, Thriller, Poesía...): al pulsar una salen sus libros más leídos o mejor valorados. Empieza con la primera elegida para que nunca salga vacía.
- **Para ti** (`para-ti.js`): la apuesta del día con su porcentaje de afinidad y los motivos, libros según cómo te sientes, lo que te recomiendan tus amigos, libros cortos para el reto y más de autores que te gustan. Todo lo elige el servidor (`recommender.py`); si contesta `preparing` (aún está mirando de qué van tus libros), la página enseña lo que hay y vuelve a preguntar cada 4 segundos, como mucho 5 veces. "No me interesa" lo quita para siempre.
- **Amigos** (`amigos.js`): arriba, quién está leyendo; después la racha principal con la semana en migas y "Te toca a ti" si hoy aún no has leído; la actividad con "me gusta", "Quiero leer" y "Leerlo juntos"; y con quién coincides más.
- **Biblioteca** (`biblioteca.js`): los filtros (Todo, Leyendo, Quiero leer, Leídos, Abandonados) y "Ordenar", que es un botón con un menú propio en vez de un `<select>`: el desplegable del sistema sale distinto en cada navegador y con su azul. El menú usa el atributo `popover` de HTML, que se cierra solo con Esc o al pulsar fuera, y se recorre con las flechas del teclado. Después, lo que estás leyendo con su progreso en migas y las estanterías. A la derecha, el reto del año en un círculo de migas, tus cifras, "Tu año en migas" y las colecciones.
- **Diario** (`diario.js`): los días del mes con lo que leíste, las notas y las citas; el calendario de migas y tus cifras del mes. Las notas y citas son solo tuyas.

Las piezas que salen en varias pestañas no se repiten:

- **La ficha** (`ficha.js`) se abre como panel lateral en el ordenador y a pantalla completa en el móvil. Si en Readcrumbs nadie le ha puesto nota todavía, enseña la de los lectores de Open Library. Ahí cambias el estado, la nota (pulsando entre dos migas pones media), los ánimos, la reseña (con la casilla de spoilers) y la página por la que vas.
- **Añadir libro** (`anadir.js`) es la hoja que sale del botón +. Busca en [Open Library](https://openlibrary.org), un catálogo abierto y gratuito, mientras escribes (espera 350 ms a que pares y cancela la búsqueda anterior con `AbortController`). El botón de escanear no enciende la cámara: escanear códigos de barras será cosa de la app del móvil, así que en la web enseña un aviso con "Descargar la app" y recuerda que el ISBN se puede escribir en el buscador. Mientras la app no exista, el botón de descarga sale desactivado con un "Muy pronto"; el día que exista, basta con poner su enlace en `ENLACE_APP_MOVIL`.
- **Las ventanas** (`dialogos.js`) usan `<dialog>`, el elemento nativo del navegador para ventanas emergentes.

## Accesibilidad

Que la web la pueda usar cualquiera, también con teclado o con un lector de pantalla:

- Todo funciona con el teclado. `Tab` avanza y el elemento activo siempre se ve (`:focus-visible`).
- Las ventanas emergentes usan `<dialog>`, que es nativo: mantiene el foco dentro y se cierra con `Escape`.
- Los atributos `aria-*` dan información extra a los lectores de pantalla. Por ejemplo, `aria-current` dice en qué pestaña estás, `aria-pressed` qué filtro está activo y `aria-live` lee en voz alta los mensajes que aparecen. Las migas de una nota llevan un texto como "4,5 de 5" para quien no las ve.
- Las imágenes decorativas llevan `aria-hidden="true"` o `alt=""` para que no se lean.
- Los colores de texto cumplen el contraste mínimo, y si pides al sistema menos animaciones, se desactivan (`prefers-reduced-motion`).

## SEO: que Google la encuentre

Solo Inicio y la página de privacidad deben aparecer en Google. En `index.html`:

- `<title>` y `<meta name="description">` son el título y el texto del resultado de búsqueda.
- `<link rel="canonical">` es la dirección "oficial" de la página.
- Las etiquetas `og:*` y `twitter:*` controlan la tarjeta que aparece al compartir el enlace, con `assets/img/og-image.png` (1200×630).
- El bloque `<script type="application/ld+json">` no es código: son datos estructurados que le explican a Google qué es la web.

Las demás (`entrar`, `para-ti`, `amigos`, `biblioteca`, `diario` y `404`) llevan `<meta name="robots" content="noindex">` para que Google no las muestre: son privadas y sin sesión solo enseñarían la puerta de entrada.

## Tipografías propias

Las fuentes están en `assets/fonts/` en vez de cargarse desde Google Fonts. Así la web va más rápida, no envía la IP de cada visitante a otra empresa (en Europa eso cuenta como dato personal) y cumple la CSP, que solo permite fuentes del propio dominio. Todas tienen licencia libre SIL OFL; los textos de las licencias están en la misma carpeta.

## Para practicar

- Cambia `--corteza` en `base.css` por otro color y mira cómo cambia toda la web, en claro y en oscuro.
- Añade un orden nuevo en el selector "Orden" de la biblioteca (por ejemplo, por año): una `<option>` en `biblioteca.html` y un `if` más en la función `ordenar` de `biblioteca.js`.
- Añade un periodo nuevo al ranking ("hoy"): en `PERIOD_DAYS` de `catalog.py` y en los botones de `index.html`.

## Dos idiomas: español e inglés

- Los textos se escriben en español. En JavaScript van dentro de `t("Tu biblioteca")`; en HTML llevan `data-t` (y `data-t-attr="placeholder,aria-label"` para atributos). `i18n.js` busca la frase en `en.js` y, si la app está en inglés, la cambia. Para frases con datos: `t("{n} libros", { n: 3 })`.
- **Si añades un texto nuevo**, añade también su versión inglesa a `en.js`. Si se te olvida, sale en español: no se rompe nada.
- `tema.js` decide el idioma antes de pintar (lo elegido en Ajustes, si no la cookie, si no el idioma del navegador) y oculta la página un instante mientras se traduce, para que no "parpadee" en español.
- `api.js` avisa al backend del idioma (cabecera `X-Idioma`) y, en inglés, usa el título inglés del libro (`title_en`) si lo hay.
- Las sinopsis: `sinopsisDe(libro)` (en `openlibrary.js`) pide primero la de Google Books en español y, si no hay, usa la de Open Library. En inglés, al revés.
- Las reseñas no se traducen solas: primero salen las de tu idioma y las otras llevan la etiqueta "Escrita en inglés/español".

## Buscar libro y buscar amigos

En el ordenador la cabecera tiene un solo botón, **Buscar libro**, que abre la hoja de `anadir.js` (antes había además un + que hacía lo mismo). En el móvil ese botón es el + de la barra de abajo. Buscar personas solo está en la pestaña Amigos.

