// ============================================================================
// Readcrumbs · Inicio ("Lo más leído ahora")
// ----------------------------------------------------------------------------
// Es lo primero que ves al entrar con tu cuenta. (Sin cuenta, la dirección
// "/" enseña la portada, portada.html: ver backend/app/site.py.)
//   1. Lo más leído ahora en Open Library, por periodo (hoy, semana...).
//   2. Qué leen tus amigos y "Porque te gustó...".
//   3. Etiquetas reales (Fantasía, Thriller...) con sus libros más leídos
//      y mejor valorados.
// Los datos de 1 y 3 los trae nuestro servidor de Open Library (ver
// backend/app/openlibrary.py): mientras Readcrumbs tenga pocas cuentas,
// así se ve lo que de verdad se está leyendo, no cuatro notas nuestras.
//
// Para que todo salga al momento:
//   - el servidor tiene las listas y las portadas preparadas de antemano;
//   - cada lista se pinta en cuanto llegan los datos: mientras llega una
//     portada se ve una provisional con su título (ver portada() en ui.js);
//   - lo que ya hemos pedido se guarda mientras estás en la página, y
//     los otros periodos se preparan cuando el navegador está libre,
//     portadas incluidas: al pulsar "Mes" o "Año" ya está todo.
// ============================================================================

import { amigos, catalogo, libros, paraTi } from "./api.js";
import { botonQuieroLeer, libroEnFila } from "./acciones.js";
import { sinopsisDe } from "./openlibrary.js";
import { iniciar } from "./marco.js";
import { rastroDecorativo } from "./ficha.js";
import { t } from "./i18n.js";
import {
  $, $$, DIAS, avatar, diaYMes, capitalizar, h, migas, nota, numero, plural, portada, precargarPortadas, vacio,
} from "./ui.js";

const estado = { periodo: "semana", etiqueta: "", orden: "leidos", yo: null, mios: new Map() };
// Cómo se dice cada periodo dentro de la frase "El libro más leído ...".
const NOMBRES_PERIODO = { hoy: t("hoy"), semana: t("esta semana"), mes: t("este mes"), ano: t("este año"), siempre: t("de siempre") };

// Lo que ya hemos pedido en esta visita: {"periodo:mes" → promesa con los datos}.
// Guardamos la PROMESA (no los datos) para que, si pides lo mismo dos veces
// mientras llega, solo se haga una petición.
const pedidos = new Map();
function pedirUnaVez(clave, pedir) {
  if (!pedidos.has(clave)) {
    const promesa = pedir().then((datos) => {
      precargarPortadas(datos.items.map((item) => item.book.cover_url));
      return datos;
    });
    promesa.catch(() => pedidos.delete(clave));    // si falla, la próxima vez se vuelve a intentar
    pedidos.set(clave, promesa);
  }
  return pedidos.get(clave);
}
const pedirRanking = (periodo) => pedirUnaVez(`periodo:${periodo}`, () => catalogo.loMasLeido(periodo));
const pedirEtiqueta = (slug, orden) => pedirUnaVez(`etiqueta:${slug}:${orden}`, () => catalogo.librosDeEtiqueta(slug, orden));

// Cuando el navegador no tiene nada que hacer (requestIdleCallback),
// preparamos los demás periodos. Safari no tiene requestIdleCallback:
// allí esperamos un segundo y medio.
function cuandoEsteLibre(tarea) {
  if ("requestIdleCallback" in window) requestIdleCallback(tarea, { timeout: 4000 });
  else setTimeout(tarea, 1500);
}

arrancar();

async function arrancar() {
  const hoy = new Date();
  $("#hoy").textContent = capitalizar(`${DIAS[hoy.getDay()]}, ${diaYMes(hoy)}`);

  estado.yo = await iniciar({ pagina: "inicio", privada: false });

  if (estado.yo) {
    await cargarMios();
    pintarAmigos();
    pintarPorque();
  }
  pintarRanking().then(() => cuandoEsteLibre(() => {
    for (const periodo of Object.keys(NOMBRES_PERIODO)) pedirRanking(periodo).catch(() => {});
  }));
  pintarEtiquetas();

  for (const chip of $$("#periodos .chip")) {
    chip.addEventListener("click", () => {
      estado.periodo = chip.dataset.periodo;
      marcar($$("#periodos .chip"), chip);
      pintarRanking();
    });
  }
  // Si cambia algo en tu biblioteca (desde la ficha o el +), repintamos
  // para que salga "En tu biblioteca" en vez de "+ Quiero leer".
  document.addEventListener("readcrumbs:cambio", async () => {
    await cargarMios();
    pintarRanking();
  });
}

function marcar(chips, elegido) {
  for (const c of chips) c.setAttribute("aria-pressed", String(c === elegido));
}

// Los libros que ya tienes, para poner "En tu biblioteca" en vez de "+ Quiero leer".
async function cargarMios() {
  try {
    const lista = await libros.listar();
    estado.mios = new Map(lista.map((l) => [l.book_id, l]));
  } catch { /* sin biblioteca no pasa nada */ }
}


// ---------------------------------------------------------------------------
// Lo más leído ahora
// ---------------------------------------------------------------------------
async function pintarRanking() {
  const caja = $("#ranking");
  caja.setAttribute("aria-busy", "true");
  const periodo = estado.periodo;
  let datos;
  try {
    datos = await pedirRanking(periodo);
  } catch (error) {
    caja.removeAttribute("aria-busy");
    caja.replaceChildren(vacio(error.message));
    return;
  }
  // Si mientras llegaban los datos has pulsado otro periodo, estos ya no valen.
  if (periodo !== estado.periodo) return;
  caja.removeAttribute("aria-busy");

  if (!datos.items.length) {
    caja.replaceChildren(vacio(t("Ahora mismo no nos llegan libros de Open Library. Vuelve a probar en un rato.")));
    return;
  }
  const [primero, ...resto] = datos.items;
  caja.replaceChildren(numeroUno(primero), h("ol", { class: "ranking__lista", start: 2 }, resto.slice(0, 6).map(fila)));
}

function numeroUno(item) {
  const libro = item.book;
  const cita = h("blockquote", { class: "uno__cita", hidden: true });
  const pie = h("p", { class: "uno__pie", hidden: true });

  // Debajo del número va la sinopsis en tu idioma, si la encontramos
  // (Google Books u Open Library: ver sinopsisDe en openlibrary.js).
  sinopsisDe(libro).then((encontrada) => {
    if (!encontrada) return;
    const { texto, fuente } = encontrada;
    cita.textContent = texto.length > 220 ? `${texto.slice(0, 210).replace(/\s+\S*$/, "")}…` : texto;
    pie.textContent = fuente === "Google Books" ? t("Sinopsis · Google Books") : t("Sinopsis · Open Library");
    cita.hidden = pie.hidden = false;
  });

  const leyendo = item.reading_now ? ` · ${t("{n} leyéndolo ahora", { n: numero(item.reading_now) })}` : "";
  return h("article", { class: "uno panel-verde" },
    rastroDecorativo(),
    h("p", { class: "uno__num", "aria-label": t("Número 1"), text: "1" }),
    h("p", { class: "uno__sub", text: `${t("El libro más leído {periodo}", { periodo: NOMBRES_PERIODO[estado.periodo] })}${leyendo}` }),
    cita,
    pie,
    h("div", { class: "uno__fila" },
      h("button", { type: "button", class: "abre-ficha uno__portada", data: { libro: libro.id }, "aria-label": t("Ficha de {titulo}", { titulo: libro.title }) }, portada(libro, { cargar: "eager" })),
      h("div", { class: "uno__datos" },
        h("h2", { class: "uno__titulo" }, h("button", { type: "button", class: "abre-ficha", data: { libro: libro.id }, text: libro.title })),
        h("p", { class: "uno__autor", text: [libro.authors, libro.published_year].filter(Boolean).join(" · ") }),
        item.rating
          ? h("p", { class: "uno__nota" }, h("b", { text: nota(item.rating) }),
            migas(item.rating, { tamano: "15px", vacia: "rgba(255,255,255,.2)" }),
            h("span", { class: "uno__notas", text: plural(item.ratings, "nota", "notas") }))
          : null,
        h("div", { class: "uno__botones" }, botonLibro(libro),
          h("button", { type: "button", class: "boton boton--linea", data: { libro: libro.id }, text: t("Ver ficha") })),
      ),
    ),
  );
}

function fila(item) {
  const libro = item.book;
  return h("li", { class: "pos" },
    h("span", { class: "pos__n", "aria-hidden": "true", text: item.position }),
    h("button", { type: "button", class: "abre-ficha", data: { libro: libro.id }, "aria-label": t("Ficha de {titulo}", { titulo: libro.title }), tabindex: "-1" }, portada(libro, { cargar: "eager" })),
    h("div", { class: "pos__textos" },
      h("h3", {}, h("button", { type: "button", class: "abre-ficha", data: { libro: libro.id }, text: libro.title })),
      h("p", { class: "pos__autor", text: libro.authors || "" }),
      item.rating
        ? h("p", { class: "pos__meta" }, h("b", { text: nota(item.rating) }), migas(item.rating, { tamano: "9px" }), ` · ${plural(item.ratings, "nota", "notas")}`)
        : h("p", { class: "pos__meta", text: t("Aún sin notas") }),
    ),
    item.reading_now ? h("span", { class: "leyendo-ya", text: t("{n} leyéndolo", { n: numero(item.reading_now) }) }) : null,
  );
}

// "+ Quiero leer" si no lo tienes; "En tu biblioteca" si ya lo tienes;
// "Crear cuenta" si no has entrado.
function botonLibro(libro) {
  return botonQuieroLeer(libro, { sinCuenta: !estado.yo, tengo: estado.mios.has(libro.id) });
}


// ---------------------------------------------------------------------------
// Tus amigos están leyendo
// ---------------------------------------------------------------------------
async function pintarAmigos() {
  let pagina, actividad;
  try {
    [pagina, actividad] = await Promise.all([amigos.pagina(), amigos.actividad(40)]);
  } catch { return; }
  const rachas = new Map(pagina.streaks.map((r) => [r.friend_id, r]));
  const tarjetas = [];
  for (const amigo of pagina.friends) {
    const ultimo = actividad.find((e) => e.user.id === amigo.id && e.book && e.kind !== "recomienda");
    const libro = amigo.reading || ultimo?.book;
    if (!libro) continue;
    let linea;
    const racha = rachas.get(amigo.id);
    if (racha?.days) linea = h("p", {}, t("Racha de lectura: "), h("b", { text: plural(racha.days, "día", "días") }));
    else if (ultimo?.book?.id === libro.id && ultimo.kind === "termina" && ultimo.rating) linea = h("p", {}, t("Le ha dado "), migas(ultimo.rating, { tamano: "8px" }));
    else if (ultimo?.book?.id === libro.id && ultimo.kind === "quiere") linea = h("p", { text: t("Lo quiere leer") });
    else if (ultimo?.book?.id === libro.id && ultimo.kind === "resena") linea = h("p", { text: t("Escribió una reseña") });
    else linea = h("p", { text: t("Lo está leyendo") });
    tarjetas.push(h("button", { type: "button", class: "amigo-lee", data: { libro: libro.id } },
      portada(libro),
      h("span", { class: "amigo-lee__textos" },
        h("span", { class: "amigo-lee__quien" }, avatar(amigo, "24px"), amigo.display_name),
        h("b", { text: libro.title }),
        linea,
      ),
    ));
    if (tarjetas.length === 4) break;
  }
  if (!tarjetas.length) return;
  $("#amigos-leyendo-lista").replaceChildren(...tarjetas);
  $("#amigos-leyendo").hidden = false;
}


// ---------------------------------------------------------------------------
// Porque te gustó...
// ---------------------------------------------------------------------------
async function pintarPorque() {
  let datos;
  try { datos = await paraTi.porqueTeGusto(); } catch { return; }
  if (!datos.seed || !datos.items.length) return;
  $("#porque-titulo").textContent = t("Porque te gustó {titulo}", { titulo: datos.seed.title });
  $("#porque-lista").replaceChildren(...datos.items.map(({ book, label }) => libroEnFila(book, label)));
  $("#porque").hidden = false;
}

// ---------------------------------------------------------------------------
// Etiquetas: temas reales de Open Library con sus libros
// ---------------------------------------------------------------------------
async function pintarEtiquetas() {
  let lista;
  try { lista = await catalogo.etiquetas(); } catch { $("#etiquetas").hidden = true; return; }
  // Al pasar el ratón por encima (o enfocar con el teclado, o empezar a
  // tocar en el móvil) ya pedimos sus libros: al hacer clic, suelen estar.
  const preparar = (slug) => () => pedirEtiqueta(slug, estado.orden).catch(() => {});
  $("#etiquetas-lista").replaceChildren(...lista.map((etiqueta) => h("button", {
    type: "button", class: "chip", "aria-pressed": "false", data: { etiqueta: etiqueta.slug }, text: etiqueta.name,
    on: {
      click: () => elegirEtiqueta(etiqueta.slug),
      pointerenter: preparar(etiqueta.slug), pointerdown: preparar(etiqueta.slug), focus: preparar(etiqueta.slug),
    },
  })));
  for (const boton of $$("#etiqueta-orden button")) {
    const prepararOrden = () => pedirEtiqueta(estado.etiqueta, boton.dataset.orden).catch(() => {});
    boton.addEventListener("pointerenter", prepararOrden);
    boton.addEventListener("focus", prepararOrden);
    boton.addEventListener("click", () => {
      estado.orden = boton.dataset.orden;
      marcar($$("#etiqueta-orden button"), boton);
      pintarLibrosDeEtiqueta();
    });
  }
  // Empezamos con la primera elegida para que la sección nunca salga vacía.
  if (lista.length) elegirEtiqueta(lista[0].slug);
}

function elegirEtiqueta(slug) {
  estado.etiqueta = slug;
  marcar($$("#etiquetas-lista .chip"), $(`#etiquetas-lista [data-etiqueta="${slug}"]`));
  pintarLibrosDeEtiqueta();
}

async function pintarLibrosDeEtiqueta() {
  const caja = $("#etiqueta-libros");
  const { etiqueta, orden } = estado;
  caja.setAttribute("aria-busy", "true");
  let datos;
  try {
    datos = await pedirEtiqueta(etiqueta, orden);
  } catch (error) {
    caja.removeAttribute("aria-busy");
    caja.replaceChildren(vacio(error.message));
    return;
  }
  if (etiqueta !== estado.etiqueta || orden !== estado.orden) return;   // ya has pulsado otra
  caja.removeAttribute("aria-busy");
  caja.replaceChildren(...(datos.items.length
    ? datos.items.map((item) => libroEnFila(item.book, textoDeEtiqueta(item, orden), { cargar: "eager" }))
    : [vacio(t("No hemos encontrado libros con esta etiqueta."))]));
  caja.scrollLeft = 0;
}

// Debajo de cada libro: cuánta gente lo lee ahora o qué nota tiene.
function textoDeEtiqueta(item, orden) {
  if (orden === "valorados" && item.rating) return `${nota(item.rating)} · ${plural(item.ratings, "nota", "notas")}`;
  if (item.reading_now) return t("{n} leyéndolo", { n: numero(item.reading_now) });
  return item.rating ? t("{nota} de media", { nota: nota(item.rating) }) : null;
}
