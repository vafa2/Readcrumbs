// ============================================================================
// Readcrumbs · Inicio ("Lo más valorado ahora")
// ----------------------------------------------------------------------------
// Es la única pantalla que se ve sin cuenta (y la que indexa Google):
//   1. El ranking, con filtros de periodo y género.
//   2. Si has entrado: qué leen tus amigos y "Porque te gustó...".
//   3. Las etiquetas de ánimo ("¿Qué te apetece sentir?").
// ============================================================================

import { amigos, catalogo, libros, paraTi } from "./api.js";
import { botonQuieroLeer, libroEnFila } from "./acciones.js";
import { abrirAnadir } from "./anadir.js";
import { descripcion } from "./openlibrary.js";
import { iniciar } from "./marco.js";
import { rastroDecorativo } from "./ficha.js";
import {
  $, $$, DIAS, MESES, avatar, capitalizar, h, migas, nota, numero, plural, portada, tratarError, vacio,
} from "./ui.js";

const estado = { periodo: "semana", genero: "", yo: null, mios: new Map(), primeraVez: true };
const NOMBRES_PERIODO = { semana: "esta semana", mes: "este mes", ano: "este año", siempre: "" };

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
  pintarGeneros();
  pintarAnimos();
  pintarRanking();

  for (const chip of $$("#periodos .chip")) {
    chip.addEventListener("click", () => {
      estado.periodo = chip.dataset.periodo;
      marcar($$("#periodos .chip"), chip);
      pintarRanking();
    });
  }
  // Si cambia algo en tu biblioteca (desde la ficha o el +), repintamos.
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
// Filtros de género: solo los que tienen algún libro
// ---------------------------------------------------------------------------
async function pintarGeneros() {
  const grupo = $("#generos");
  try {
    const generos = (await catalogo.generos()).filter((g) => g.books > 0);
    for (const g of generos) {
      grupo.append(h("button", { type: "button", class: "chip", "aria-pressed": "false", data: { genero: g.slug }, text: g.name }));
    }
  } catch { /* sin géneros, solo "Todos" */ }
  for (const chip of $$(".chip", grupo)) {
    chip.addEventListener("click", () => {
      estado.genero = chip.dataset.genero;
      marcar($$(".chip", grupo), chip);
      pintarRanking();
    });
  }
}


// ---------------------------------------------------------------------------
// El ranking
// ---------------------------------------------------------------------------
async function pintarRanking() {
  const caja = $("#ranking");
  caja.setAttribute("aria-busy", "true");
  const aviso = $("#nota-periodo");
  aviso.textContent = "";
  let datos;
  try {
    datos = await catalogo.ranking(estado.periodo, estado.genero);
    // La primera vez, si esta semana aún hay muy pocas notas, enseñamos un
    // periodo más largo para que la página no salga casi vacía.
    if (estado.primeraVez && !estado.genero && datos.items.length < 3) {
      for (const periodo of ["mes", "ano", "siempre"]) {
        const otro = await catalogo.ranking(periodo);
        if (otro.items.length >= 3 || periodo === "siempre") {
          if (otro.items.length > datos.items.length) {
            aviso.textContent = `Esta semana aún hay pocas notas: te enseñamos lo más valorado ${periodo === "siempre" ? "de siempre" : NOMBRES_PERIODO[periodo]}.`;
            estado.periodo = periodo;
            marcar($$("#periodos .chip"), $(`#periodos [data-periodo="${periodo}"]`));
            datos = otro;
          }
          break;
        }
      }
    }
    estado.primeraVez = false;
  } catch (error) {
    caja.replaceChildren(vacio(error.message));
    return;
  }
  caja.removeAttribute("aria-busy");

  if (!datos.items.length) {
    caja.replaceChildren(vacio(
      estado.genero ? "Todavía nadie ha valorado libros de este género en este periodo." : "Todavía no hay notas en Readcrumbs. **Valora los libros que has leído** y aparecerán aquí.",
      estado.yo ? h("button", { type: "button", class: "boton", text: "Añadir libro", on: { click: () => abrirAnadir() } }) : null,
    ));
    return;
  }
  const [primero, ...resto] = datos.items;
  caja.replaceChildren(numeroUno(primero), h("ol", { class: "ranking__lista", start: 2 }, resto.slice(0, 6).map(fila)));
}

function numeroUno(item) {
  const libro = item.book;
  const notasTexto = `${plural(item.votes, "nota", "notas")}${NOMBRES_PERIODO[estado.periodo] ? " " + NOMBRES_PERIODO[estado.periodo] : ""}`;
  const leyendo = item.reading_now ? ` · ${plural(item.reading_now, "persona lo lee", "personas lo leen")} ahora` : "";
  const cita = h("blockquote", { class: "uno__cita", hidden: true });
  const pie = h("p", { class: "uno__pie", hidden: true });

  // Debajo del número va una frase sobre el libro:
  //   1. la sinopsis de Open Library, si la tiene;
  //   2. si no, el ánimo que más le han puesto ("dice el 75 %...").
  const ponerCita = (texto, deDonde) => {
    cita.textContent = texto;
    pie.textContent = deDonde;
    cita.hidden = pie.hidden = false;
  };
  const porAnimo = () => {
    const animo = item.moods[0];
    if (animo) ponerCita(`«${animo.name}», dice el ${animo.pct} % de quienes lo han leído.`, "Lo que más se repite al terminarlo");
  };
  if (libro.ol_key) {
    descripcion(libro.ol_key).then((texto) => {
      if (!texto) return porAnimo();
      ponerCita(texto.length > 220 ? `${texto.slice(0, 210).replace(/\s+\S*$/, "")}…` : texto, "Sinopsis · Open Library");
    }).catch(porAnimo);
  } else {
    porAnimo();
  }

  return h("article", { class: "uno panel-verde" },
    rastroDecorativo(),
    h("p", { class: "uno__num", "aria-label": "Número 1", text: "1" }),
    h("p", { class: "uno__sub", text: notasTexto + leyendo }),
    cita,
    pie,
    h("div", { class: "uno__fila" },
      h("button", { type: "button", class: "abre-ficha uno__portada", data: { libro: libro.id }, "aria-label": `Ficha de ${libro.title}` }, portada(libro)),
      h("div", { class: "uno__datos" },
        h("h2", { class: "uno__titulo" }, h("button", { type: "button", class: "abre-ficha", data: { libro: libro.id }, text: libro.title })),
        h("p", { class: "uno__autor", text: [libro.authors, libro.published_year].filter(Boolean).join(" · ") }),
        h("p", { class: "uno__nota" }, h("b", { text: nota(item.average) }), migas(item.average, { tamano: "15px", vacia: "rgba(255,255,255,.2)" })),
        item.moods.length ? h("p", { class: "uno__animos" }, item.moods.map((m) => h("span", { text: m.name }))) : null,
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
      h("p", { class: "pos__meta" }, h("b", { text: nota(item.average) }), migas(item.average, { tamano: "9px" }),
        item.reading_now ? ` · ${numero(item.reading_now)} leyéndolo` : ` · ${plural(item.votes, "nota", "notas")}`),
    ),
    tendencia(item.trend),
  );
}

function tendencia(t) {
  if (t === null || t === undefined) return h("span");
  if (t === "nuevo") return h("span", { class: "tend tend--nuevo", text: "Nuevo" });
  if (t > 0) return h("span", { class: "tend", "aria-label": `Sube ${t} puestos`, text: `↑ ${t}` });
  if (t < 0) return h("span", { class: "tend tend--baja", "aria-label": `Baja ${-t} puestos`, text: `↓ ${-t}` });
  return h("span", { class: "tend tend--igual", "aria-label": "Igual", text: "=" });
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
// ¿Qué te apetece sentir?
// ---------------------------------------------------------------------------
async function pintarAnimos() {
  let lista;
  try { lista = await catalogo.animos(); } catch { return; }
  const conLibros = lista.filter((a) => a.books > 0);
  const elegidos = (conLibros.length >= 5 ? conLibros.sort((a, b) => b.books - a.books) : lista).slice(0, 5);
  const libros = $("#animos-libros");
  $("#animos-lista").replaceChildren(...elegidos.map((animo) => h("button", {
    type: "button", class: `animo animo--${animo.slug}`, "aria-pressed": "false",
    on: { click: async (ev) => {
      const boton = ev.currentTarget;
      const abierto = boton.getAttribute("aria-pressed") === "true";
      marcar($$("#animos-lista .animo"), abierto ? null : boton);
      if (abierto) { libros.hidden = true; return; }
      try {
        const encontrados = await catalogo.librosDeAnimo(animo.slug);
        libros.replaceChildren(...(encontrados.length
          ? encontrados.map((l) => libroEnFila(l, l.average ? `${nota(l.average)} de media` : null))
          : [vacio("Todavía nadie ha puesto esta etiqueta a ningún libro.")]));
        libros.hidden = false;
      } catch (error) { tratarError(error); }
    } } },
    h("b", { text: animo.name }),
    h("span", { text: plural(animo.books, "libro", "libros") }),
    h("i", { class: "miga", "aria-hidden": "true" }),
  )));
}
