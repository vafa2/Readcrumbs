// ============================================================================
// Readcrumbs · Inicio ("Lo más leído ahora")
// ----------------------------------------------------------------------------
// Es la única pantalla que se ve sin cuenta (y la que indexa Google):
//   1. Lo más leído ahora en Open Library, por periodo (hoy, semana...).
//   2. Si has entrado: qué leen tus amigos y "Porque te gustó...".
//   3. Etiquetas reales (Fantasía, Thriller...) con sus libros más leídos
//      y mejor valorados.
// Los datos de 1 y 3 los trae nuestro servidor de Open Library (ver
// backend/app/openlibrary.py): mientras Readcrumbs tenga pocas cuentas,
// así se ve lo que de verdad se está leyendo, no cuatro notas nuestras.
// ============================================================================

import { amigos, catalogo, libros, paraTi } from "./api.js";
import { botonQuieroLeer, libroEnFila } from "./acciones.js";
import { descripcion } from "./openlibrary.js";
import { iniciar } from "./marco.js";
import { rastroDecorativo } from "./ficha.js";
import {
  $, $$, DIAS, MESES, avatar, capitalizar, h, migas, nota, numero, plural, portada, vacio,
} from "./ui.js";

const estado = { periodo: "semana", etiqueta: "", orden: "leidos", yo: null, mios: new Map() };
const NOMBRES_PERIODO = { hoy: "hoy", semana: "esta semana", mes: "este mes", ano: "este año", siempre: "de siempre" };

arrancar();

async function arrancar() {
  const hoy = new Date();
  $("#hoy").textContent = capitalizar(`${DIAS[hoy.getDay()]}, ${hoy.getDate()} de ${MESES[hoy.getMonth()]}`);

  estado.yo = await iniciar({ pagina: "inicio", privada: false });
  $("#presentacion").hidden = Boolean(estado.yo);
  $("#bienvenida").hidden = Boolean(estado.yo);

  if (estado.yo) {
    await cargarMios();
    pintarAmigos();
    pintarPorque();
  }
  pintarRanking();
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
    datos = await catalogo.loMasLeido(periodo);
  } catch (error) {
    caja.removeAttribute("aria-busy");
    caja.replaceChildren(vacio(error.message));
    return;
  }
  // Si mientras llegaban los datos has pulsado otro periodo, estos ya no valen.
  if (periodo !== estado.periodo) return;
  caja.removeAttribute("aria-busy");

  if (!datos.items.length) {
    caja.replaceChildren(vacio("Ahora mismo no nos llegan libros de Open Library. Vuelve a probar en un rato."));
    return;
  }
  const [primero, ...resto] = datos.items;
  caja.replaceChildren(numeroUno(primero), h("ol", { class: "ranking__lista", start: 2 }, resto.slice(0, 6).map(fila)));
}

function numeroUno(item) {
  const libro = item.book;
  const cita = h("blockquote", { class: "uno__cita", hidden: true });
  const pie = h("p", { class: "uno__pie", hidden: true });

  // Debajo del número va la sinopsis de Open Library, si la tiene.
  if (libro.ol_key) {
    descripcion(libro.ol_key).then((texto) => {
      if (!texto) return;
      cita.textContent = texto.length > 220 ? `${texto.slice(0, 210).replace(/\s+\S*$/, "")}…` : texto;
      pie.textContent = "Sinopsis · Open Library";
      cita.hidden = pie.hidden = false;
    }).catch(() => {});
  }

  const leyendo = item.reading_now ? ` · ${plural(item.reading_now, "persona lo está", "personas lo están")} leyendo` : "";
  return h("article", { class: "uno panel-verde" },
    rastroDecorativo(),
    h("p", { class: "uno__num", "aria-label": "Número 1", text: "1" }),
    h("p", { class: "uno__sub", text: `El libro más leído ${NOMBRES_PERIODO[estado.periodo]}${leyendo}` }),
    cita,
    pie,
    h("div", { class: "uno__fila" },
      h("button", { type: "button", class: "abre-ficha uno__portada", data: { libro: libro.id }, "aria-label": `Ficha de ${libro.title}` }, portada(libro)),
      h("div", { class: "uno__datos" },
        h("h2", { class: "uno__titulo" }, h("button", { type: "button", class: "abre-ficha", data: { libro: libro.id }, text: libro.title })),
        h("p", { class: "uno__autor", text: [libro.authors, libro.published_year].filter(Boolean).join(" · ") }),
        item.rating
          ? h("p", { class: "uno__nota" }, h("b", { text: nota(item.rating) }),
            migas(item.rating, { tamano: "15px", vacia: "rgba(255,255,255,.2)" }),
            h("span", { class: "uno__notas", text: plural(item.ratings, "nota", "notas") }))
          : null,
        h("div", { class: "uno__botones" }, botonLibro(libro),
          h("button", { type: "button", class: "boton boton--linea", data: { libro: libro.id }, text: "Ver ficha" })),
      ),
    ),
  );
}

function fila(item) {
  const libro = item.book;
  return h("li", { class: "pos" },
    h("span", { class: "pos__n", "aria-hidden": "true", text: item.position }),
    h("button", { type: "button", class: "abre-ficha", data: { libro: libro.id }, "aria-label": `Ficha de ${libro.title}`, tabindex: "-1" }, portada(libro)),
    h("div", { class: "pos__textos" },
      h("h3", {}, h("button", { type: "button", class: "abre-ficha", data: { libro: libro.id }, text: libro.title })),
      h("p", { class: "pos__autor", text: libro.authors || "" }),
      item.rating
        ? h("p", { class: "pos__meta" }, h("b", { text: nota(item.rating) }), migas(item.rating, { tamano: "9px" }), ` · ${plural(item.ratings, "nota", "notas")}`)
        : h("p", { class: "pos__meta", text: "Aún sin notas" }),
    ),
    item.reading_now ? h("span", { class: "leyendo-ya", text: `${numero(item.reading_now)} leyéndolo` }) : null,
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
    if (racha?.days) linea = h("p", {}, "Racha de lectura: ", h("b", { text: plural(racha.days, "día", "días") }));
    else if (ultimo?.book?.id === libro.id && ultimo.kind === "termina" && ultimo.rating) linea = h("p", {}, "Le ha dado ", migas(ultimo.rating, { tamano: "8px" }));
    else if (ultimo?.book?.id === libro.id && ultimo.kind === "quiere") linea = h("p", { text: "Lo quiere leer" });
    else if (ultimo?.book?.id === libro.id && ultimo.kind === "resena") linea = h("p", { text: "Escribió una reseña" });
    else linea = h("p", { text: "Lo está leyendo" });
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
  $("#porque-titulo").textContent = `Porque te gustó ${datos.seed.title}`;
  $("#porque-lista").replaceChildren(...datos.items.map(({ book, label }) => libroEnFila(book, label)));
  $("#porque").hidden = false;
}

// ---------------------------------------------------------------------------
// Etiquetas: temas reales de Open Library con sus libros
// ---------------------------------------------------------------------------
async function pintarEtiquetas() {
  let lista;
  try { lista = await catalogo.etiquetas(); } catch { $("#etiquetas").hidden = true; return; }
  $("#etiquetas-lista").replaceChildren(...lista.map((etiqueta) => h("button", {
    type: "button", class: "chip", "aria-pressed": "false", data: { etiqueta: etiqueta.slug }, text: etiqueta.name,
    on: { click: () => elegirEtiqueta(etiqueta.slug) },
  })));
  for (const boton of $$("#etiqueta-orden button")) {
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
    datos = await catalogo.librosDeEtiqueta(etiqueta, orden);
  } catch (error) {
    caja.removeAttribute("aria-busy");
    caja.replaceChildren(vacio(error.message));
    return;
  }
  if (etiqueta !== estado.etiqueta || orden !== estado.orden) return;   // ya has pulsado otra
  caja.removeAttribute("aria-busy");
  caja.replaceChildren(...(datos.items.length
    ? datos.items.map((item) => libroEnFila(item.book, textoDeEtiqueta(item, orden)))
    : [vacio("No hemos encontrado libros con esta etiqueta.")]));
  caja.scrollLeft = 0;
}

// Debajo de cada libro: cuánta gente lo lee ahora o qué nota tiene.
function textoDeEtiqueta(item, orden) {
  if (orden === "valorados" && item.rating) return `${nota(item.rating)} · ${plural(item.ratings, "nota", "notas")}`;
  if (item.reading_now) return `${numero(item.reading_now)} leyéndolo`;
  return item.rating ? `${nota(item.rating)} de media` : null;
}
