// ============================================================================
// Readcrumbs · la ficha de un libro (panel lateral)
// ----------------------------------------------------------------------------
// Se abre desde cualquier pantalla al pulsar un libro. Arriba, en verde,
// la portada y los datos; debajo, lo tuyo (estado, nota en migas, progreso,
// ánimos, reseña, colecciones) y lo de los demás (qué sienten al leerlo,
// reparto de notas, reseñas de tus amigos).
//
// En el móvil ocupa toda la pantalla. La dirección cambia a ?libro=ID
// para que, si recargas, la ficha siga abierta.
// ============================================================================

import { catalogo, colecciones, libros } from "./api.js";
import { actualizarPagina, anotar, confirmar, ocupado, pedirTexto, recomendar } from "./dialogos.js";
import { descripcion, enOpenLibrary } from "./openlibrary.js";
import {
  ESTADOS, anunciarCambio, avatar, avisar, fechaLarga, h, hace, icono, leerFecha,
  mesYAnio, migaEstado, migas, nota, numero, plural, portada, tratarError,
} from "./ui.js";

const PAGINAS_POR_HORA = 40;   // ritmo medio para calcular "~6 h de lectura"

let yo = null;          // la persona con sesión (o null)
let panel = null;       // el <dialog> abierto
let datos = null;       // lo último que devolvió /api/catalog/{id}
let animos = null;      // lista de etiquetas de ánimo (se pide una vez)
let generos = null;
let misColecciones = null;

export function configurarFicha(usuario) {
  yo = usuario;
}

export async function abrirFicha(id) {
  if (panel) panel.close();
  const cuerpo = h("div", { class: "panel__contenido" }, h("div", { class: "esqueleto ficha-cargando" }));
  panel = h("dialog", { tabindex: "-1", class: "panel ficha", "aria-label": "Ficha del libro" },
    h("button", { type: "button", class: "panel__cerrar", "aria-label": "Cerrar la ficha", on: { click: () => panel.close() } }, icono("cerrar")),
    cuerpo,
  );
  panel.addEventListener("click", (evento) => { if (evento.target === panel) panel.close(); });
  panel.addEventListener("close", () => {
    const url = new URL(location.href);
    url.searchParams.delete("libro");
    history.replaceState(history.state, "", url);
    panel?.remove();
    panel = null;
  });
  document.body.append(panel);
  panel.showModal();
  panel.focus();   // el foco al panel, no a la ×

  const url = new URL(location.href);
  url.searchParams.set("libro", id);
  history.replaceState(history.state, "", url);

  try {
    const peticiones = [catalogo.ficha(id), animos || catalogo.animos(), generos || catalogo.generos()];
    if (yo && !misColecciones) peticiones.push(colecciones.listar());
    const [ficha, listaAnimos, listaGeneros, listaColecciones] = await Promise.all(peticiones);
    animos = listaAnimos;
    generos = listaGeneros;
    if (listaColecciones) misColecciones = listaColecciones;
    datos = ficha;
    pintar();
  } catch (error) {
    cuerpo.replaceChildren(h("div", { class: "panel__cuerpo" }, h("p", { class: "vacio", text: error.message || "No se ha podido abrir la ficha." })));
  }
}

// Vuelve a pedir la ficha y la repinta (después de cambiar algo).
async function recargar() {
  if (!panel || !datos) return;
  const id = datos.book.id;
  const scroll = panel.scrollTop;
  datos = await catalogo.ficha(id);
  pintar();
  panel.scrollTop = scroll;
}

function pintar() {
  const { book } = datos;
  const contenido = panel.querySelector(".panel__contenido");
  contenido.replaceChildren(cabecera(book), h("div", { class: "panel__cuerpo" },
    yo ? (datos.mine ? loMio() : anadirAMiBiblioteca()) : invitarACrearCuenta(),
    sinopsis(book),
    loQueSienten(),
    valoracion(),
    resenasDeAmigos(),
    amigosQueLoTienen(),
    datos.mine && quitar(),
  ));
}


// ---------------------------------------------------------------------------
// Cabecera verde con la portada
// ---------------------------------------------------------------------------
function cabecera(libro) {
  const horas = libro.pages ? Math.max(1, Math.round(libro.pages / PAGINAS_POR_HORA)) : null;
  const antes = [datos.genre_name, libro.published_year].filter(Boolean).join(" · ");
  const meta = [libro.pages && `${numero(libro.pages)} páginas`, horas && `~${horas} h de lectura`].filter(Boolean).join(" · ");
  return h("header", { class: "ficha__top" },
    rastroDecorativo(),
    h("div", { class: "ficha__dentro" },
      portada(libro),
      h("div", {},
        antes && h("p", { class: "ficha__antes", text: antes }),
        h("h2", { class: "ficha__titulo", text: libro.title }),
        h("p", { class: "ficha__autor", text: libro.authors || "Autor desconocido" }),
        meta && h("p", { class: "ficha__meta", text: meta }),
      ),
    ),
  );
}

// Unas migas que cruzan la cabecera, de adorno.
export function rastroDecorativo() {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "rastro-decorativo");
  svg.setAttribute("viewBox", "0 0 640 260");
  svg.setAttribute("preserveAspectRatio", "xMaxYMin slice");
  svg.setAttribute("aria-hidden", "true");
  // Cinco migas cada vez más pequeñas, como un rastro que se aleja.
  const puntos = [
    ["438,62 458,54 476,64 472,86 450,92 436,80", ".9"],
    ["506,112 520,106 532,114 529,129 514,132", ".75"],
    ["554,156 563,152 571,158 568,168 558,169", ".6"],
    ["588,198 595,195 600,200 597,206 590,206", ".45"],
    ["613,233 617,231 621,234 619,238 614,238", ".35"],
  ];
  for (const [p, opacidad] of puntos) {
    const poligono = document.createElementNS("http://www.w3.org/2000/svg", "polygon");
    poligono.setAttribute("points", p);
    poligono.setAttribute("opacity", opacidad);
    svg.append(poligono);
  }
  return svg;
}


// ---------------------------------------------------------------------------
// Sin cuenta / sin el libro
// ---------------------------------------------------------------------------
function invitarACrearCuenta() {
  return h("div", { class: "ficha__invitar" },
    h("p", {}, h("b", { text: "Guarda este libro en tu biblioteca." }), " Apunta por dónde vas, ponle nota en migas y mira qué leen tus amigos."),
    h("div", { class: "ficha__botones" },
      h("a", { class: "boton", href: "/entrar#crear", text: "Crear mi cuenta" }),
      h("a", { class: "boton boton--suave", href: "/entrar", text: "Ya tengo cuenta" }),
    ),
  );
}

function anadirAMiBiblioteca() {
  const boton = (estado, texto, clase) => h("button", { type: "button", class: `boton ${clase}`, on: { click: (ev) => anadir(ev.currentTarget, estado) } },
    migaEstado(estado, "10px"), texto);
  return h("div", { class: "ficha__invitar" },
    h("p", { class: "ficha__pregunta", text: "¿Lo añades a tu biblioteca?" }),
    h("div", { class: "ficha__botones" },
      boton("quiero_leer", "Quiero leer", ""), boton("leyendo", "Lo estoy leyendo", "boton--suave"), boton("leido", "Ya lo he leído", "boton--suave"),
    ),
  );
}

async function anadir(boton, estado) {
  const b = datos.book;
  try {
    const entrada = await ocupado(boton, () => libros.crear({
      title: b.title, authors: (b.authors || "Desconocido").split(", "), published_year: b.published_year,
      pages: b.pages, cover_url: b.cover_url, ol_key: b.ol_key, genre: b.genre, status: estado,
    }));
    anunciarCambio("libro", { entrada });
    avisar(`«${b.title}» está en tu biblioteca.`);
    await recargar();
  } catch (error) {
    tratarError(error);
  }
}


// ---------------------------------------------------------------------------
// Lo tuyo
// ---------------------------------------------------------------------------
function loMio() {
  const mio = datos.mine;
  return h("div", { class: "ficha__mio" },
    tuNota(mio),
    estados(mio),
    mio.status === "leyendo" && progreso(mio),
    acciones(mio),
    tusLecturas(mio),
    tusAnimos(mio),
    tuResena(mio),
    tusColecciones(mio),
    tuGenero(),
  );
}

async function cambiar(cambios, mensaje) {
  try {
    const entrada = await libros.cambiar(datos.book.id, cambios);
    anunciarCambio("libro", { entrada });
    if (mensaje) avisar(mensaje);
    await recargar();
  } catch (error) {
    tratarError(error);
  }
}

function tuNota(mio) {
  const estado = ESTADOS[mio.status];
  const valor = h("span", { class: "mi-nota__valor", text: mio.rating ? nota(mio.rating) : "–" });
  return h("div", { class: "mi-nota" },
    h("div", { class: "mi-nota__izq" },
      migaEstado(mio.status, "12px"),
      h("span", { text: `${estado.nombre} · tu nota` }),
      selectorNota(mio.rating, (nueva) => {
        valor.textContent = nueva ? nota(nueva) : "–";
        cambiar({ rating: nueva || null }, nueva ? `Le has dado ${nota(nueva)} migas.` : "Nota quitada.");
      }),
    ),
    valor,
  );
}

// Selector de nota con medias migas. Por debajo hay un <input type="range">
// (de 0 a 5 en pasos de 0,5) para que funcione con el teclado y con
// lectores de pantalla; con el ratón o el dedo se pulsa sobre las migas:
// la mitad izquierda de una miga es media, la derecha es entera.
export function selectorNota(valor, alCambiar) {
  let actual = valor || 0;
  const rango = h("input", { type: "range", min: "0", max: "5", step: "0.5", value: String(actual), class: "selector-nota__rango",
    "aria-label": "Tu nota en migas, de media a cinco" });
  const visual = h("span", { class: "selector-nota__migas" }, migas(actual, { tamano: "21px" }));
  const caja = h("span", { class: "selector-nota" }, visual, rango);

  const pintarCon = (v) => {
    visual.replaceChildren(migas(v, { tamano: "21px" }));
    rango.setAttribute("aria-valuetext", v ? `${nota(v)} migas` : "Sin nota");
  };
  const desdePuntero = (evento) => {
    const caja = visual.getBoundingClientRect();
    const fraccion = Math.min(1, Math.max(0, (evento.clientX - caja.left) / caja.width));
    return Math.max(0.5, Math.ceil(fraccion * 10) / 2);
  };
  visual.addEventListener("pointermove", (evento) => pintarCon(desdePuntero(evento)));
  visual.addEventListener("pointerleave", () => pintarCon(actual));
  visual.addEventListener("click", (evento) => {
    const nuevo = desdePuntero(evento);
    actual = nuevo === actual ? 0 : nuevo;   // pulsar la misma nota la quita
    rango.value = String(actual);
    pintarCon(actual);
    alCambiar(actual);
  });
  rango.addEventListener("input", () => pintarCon(Number(rango.value)));
  rango.addEventListener("change", () => {
    actual = Number(rango.value);
    alCambiar(actual);
  });
  pintarCon(actual);
  return caja;
}

function estados(mio) {
  const grupo = h("div", { class: "segmentos ficha__estados", role: "group", "aria-label": "Estante" });
  for (const [clave, estado] of Object.entries(ESTADOS)) {
    grupo.append(h("button", { type: "button", "aria-pressed": String(mio.status === clave),
      on: { click: () => mio.status !== clave && cambiar({ status: clave }, `Movido a «${estado.nombre}».`) } },
      migaEstado(clave, "9px"), estado.nombre));
  }
  return grupo;
}

function progreso(mio) {
  const total = mio.pages;
  const pagina = mio.current_page || 0;
  const porcentaje = total ? Math.round((100 * pagina) / total) : null;
  return h("div", { class: "tarjeta ficha__progreso" },
    total && rastroProgreso(porcentaje, 20),
    h("p", { class: "ficha__progreso-texto" },
      porcentaje !== null ? h("b", { text: `${porcentaje} %` }) : null,
      porcentaje !== null ? " · " : "",
      total ? `página ${numero(pagina)} de ${numero(total)}` : `página ${numero(pagina)}`,
      total && pagina < total ? ` · te quedan ~${Math.max(1, Math.round((total - pagina) / PAGINAS_POR_HORA))} h` : "",
    ),
    h("button", { type: "button", class: "boton boton--suave boton--pequeno", text: "Actualizar página",
      on: { click: () => actualizarPagina(mio) } }),
  );
}

// Una fila de migas: las primeras rellenas según el porcentaje.
export function rastroProgreso(porcentaje, cuantas = 20, colorVacia) {
  const llenas = Math.round(((porcentaje || 0) / 100) * cuantas);
  const fila = h("span", { class: "rastro-prog", role: "img", "aria-label": `${porcentaje || 0} % leído` });
  for (let i = 0; i < cuantas; i++) {
    fila.append(h("span", { class: i < llenas ? "miga" : "miga miga--vacia", vars: colorVacia ? { "--v": colorVacia } : null }));
  }
  return fila;
}

function acciones(mio) {
  return h("div", { class: "ficha__botones" },
    h("button", { type: "button", class: "boton boton--suave boton--pequeno", on: { click: () => anotar({ libro: mio }) } }, icono("lapiz"), "Anotar en el diario"),
    h("button", { type: "button", class: "boton boton--suave boton--pequeno", on: { click: () => recomendar(datos.book) } }, "Recomendar"),
    ["leido", "abandonado"].includes(mio.status) && h("button", { type: "button", class: "boton boton--suave boton--pequeno", text: "Volver a leer",
      on: { click: async (ev) => {
        const ok = await confirmar({ titulo: "¿Volver a leerlo?", texto: "Tu lectura anterior se guarda en el historial y el libro vuelve a «Leyendo» desde la página 0.", si: "Releer" });
        if (!ok) return;
        try {
          const entrada = await libros.releer(datos.book.id);
          anunciarCambio("libro", { entrada });
          avisar("¡A por la relectura!");
          await recargar();
        } catch (error) { tratarError(error); }
      } } }),
  );
}

function tusLecturas(mio) {
  const tarjetas = [];
  const duracion = (inicio, fin) => {
    if (!inicio || !fin) return null;
    const dias = Math.round((leerFecha(fin) - leerFecha(inicio)) / 86400000) + 1;
    return dias < 14 ? plural(dias, "día", "días") : plural(Math.round(dias / 7), "semana", "semanas");
  };
  const veces = mio.past_readings.length;
  if (mio.started_at) {
    const titulo = mio.finished_at ? mesYAnio(mio.finished_at) : mio.status === "leyendo" ? "Ahora" : mesYAnio(mio.started_at);
    const detalle = [mio.finished_at ? duracion(mio.started_at, mio.finished_at) : `desde el ${fechaLarga(mio.started_at)}`,
      veces ? "releído" : "primera vez"].filter(Boolean).join(" · ");
    tarjetas.push(h("div", {}, h("b", { text: titulo }), h("span", { text: detalle })));
  }
  mio.past_readings.forEach((lectura, i) => {
    tarjetas.push(h("div", {},
      h("b", { text: lectura.finished_at ? mesYAnio(lectura.finished_at) : "Sin fecha" }),
      h("span", { text: [duracion(lectura.started_at, lectura.finished_at), i === veces - 1 ? "primera vez" : "releído"].filter(Boolean).join(" · ") }),
    ));
  });
  if (mio.quotes) tarjetas.push(h("a", { href: "/diario#citas" }, h("b", { text: plural(mio.quotes, "cita", "citas") }), h("span", { text: "guardadas" })));
  if (!tarjetas.length) return null;
  return h("section", { class: "bloque" }, h("h3", { text: "Tus lecturas" }), h("div", { class: "historial" }, tarjetas));
}

function tusAnimos(mio) {
  const elegidos = new Set(mio.moods);
  const chips = h("div", { class: "chips" });
  for (const animo of animos) {
    chips.append(h("button", { type: "button", class: "chip", "aria-pressed": String(elegidos.has(animo.slug)), text: animo.name,
      on: { click: () => {
        if (elegidos.has(animo.slug)) elegidos.delete(animo.slug);
        else if (elegidos.size >= 3) return avisar("Como mucho tres: quédate con lo que más lo define.");
        else elegidos.add(animo.slug);
        cambiar({ moods: [...elegidos] });
      } } }));
  }
  return h("section", { class: "bloque" }, h("h3", { text: "¿Cómo te hizo sentir? (hasta 3)" }), chips);
}

function tuResena(mio) {
  const texto = h("textarea", { class: "entrada", id: "ficha-resena", maxlength: 20000, placeholder: "Unas líneas para acordarte de él dentro de diez años…" });
  texto.value = mio.review || "";
  const spoiler = h("input", { type: "checkbox", id: "ficha-spoiler" });
  spoiler.checked = Boolean(mio.review_spoiler);
  const boton = h("button", { type: "submit", class: "boton boton--pequeno", text: "Guardar reseña" });
  const formulario = h("form", { class: "ficha__resena" },
    h("label", { class: "solo-lector", for: "ficha-resena", text: "Tu reseña" }), texto,
    h("div", { class: "ficha__resena-pie" },
      h("label", { class: "casilla", for: "ficha-spoiler" }, spoiler, "Contiene spoilers"),
      boton,
    ),
  );
  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    try {
      const entrada = await ocupado(boton, () => libros.guardarResena(datos.book.id, texto.value, spoiler.checked));
      anunciarCambio("libro", { entrada });
      avisar(texto.value.trim() ? "Reseña guardada. Tus amigos la verán." : "Reseña borrada.");
      await recargar();
    } catch (error) { tratarError(error); }
  });
  return h("section", { class: "bloque" }, h("h3", { text: "Tu reseña" }), formulario);
}

function tusColecciones(mio) {
  const dentro = new Set(mio.collections);
  const chips = h("div", { class: "chips" });
  for (const coleccion of misColecciones || []) {
    chips.append(h("button", { type: "button", class: "chip", "aria-pressed": String(dentro.has(coleccion.id)), text: coleccion.name,
      on: { click: async () => {
        try {
          if (dentro.has(coleccion.id)) await colecciones.sacar(coleccion.id, datos.book.id);
          else await colecciones.meter(coleccion.id, datos.book.id);
          misColecciones = await colecciones.listar();
          anunciarCambio("colecciones", {});
          await recargar();
        } catch (error) { tratarError(error); }
      } } }));
  }
  chips.append(h("button", { type: "button", class: "chip chip--plano", text: "+ Nueva colección", on: { click: async () => {
    const nombre = await pedirTexto({ titulo: "Nueva colección", etiqueta: "Nombre", boton: "Crear y añadir" });
    if (!nombre) return;
    try {
      const nueva = await colecciones.crear(nombre);
      await colecciones.meter(nueva.id, datos.book.id);
      misColecciones = await colecciones.listar();
      anunciarCambio("colecciones", {});
      await recargar();
    } catch (error) { tratarError(error); }
  } } }));
  return h("section", { class: "bloque" }, h("h3", { text: "Colecciones" }), chips);
}

function tuGenero() {
  const selector = h("select", { class: "entrada", id: "ficha-genero" },
    h("option", { value: "", text: "Sin género" }),
    generos.map((g) => h("option", { value: g.slug, text: g.name, selected: g.slug === datos.book.genre })),
  );
  selector.addEventListener("change", () => cambiar({ genre: selector.value || null }, "Género cambiado."));
  return h("section", { class: "bloque ficha__genero" },
    h("h3", {}, h("label", { for: "ficha-genero", text: "Género" })),
    selector,
    h("p", { class: "campo__ayuda", text: "Es el mismo para todo el mundo: sirve para los rankings por género." }),
  );
}

function quitar() {
  return h("p", { class: "ficha__quitar" }, h("button", { type: "button", class: "enlace", text: "Quitar de mi biblioteca", on: { click: async () => {
    const ok = await confirmar({ titulo: "¿Quitar este libro?", texto: "Se borrarán tu nota, tu reseña y sus ánimos. Tus días de lectura se quedan.", si: "Quitar", peligro: true });
    if (!ok) return;
    try {
      await libros.borrar(datos.book.id);
      anunciarCambio("libro", { borrado: datos.book.id });
      avisar("Quitado de tu biblioteca.");
      await recargar();
    } catch (error) { tratarError(error); }
  } } }));
}


// ---------------------------------------------------------------------------
// Lo de los demás
// ---------------------------------------------------------------------------
function sinopsis(libro) {
  if (!libro.ol_key) return null;
  const bloque = h("section", { class: "bloque", hidden: true }, h("h3", { text: "De qué va" }));
  descripcion(libro.ol_key).then((texto) => {
    if (!texto) return;
    const corto = texto.length > 520 ? texto.slice(0, 500).replace(/\s+\S*$/, "") + "…" : texto;
    bloque.append(h("p", { class: "ficha__sinopsis", text: corto }), h("p", { class: "campo__ayuda", text: "Sinopsis de Open Library (puede estar en inglés)." }));
    bloque.hidden = false;
  }).catch(() => {});
  return bloque;
}

function loQueSienten() {
  const lista = datos.community.moods;
  if (!lista.length) return null;
  return h("section", { class: "bloque" }, h("h3", { text: "Así lo siente la gente" }),
    h("div", { class: "chips" }, lista.map((a) => h("span", { class: "chip", text: `${a.name} · ${a.pct} %` }))));
}

function valoracion() {
  const c = datos.community;
  if (!c.votes) {
    // Nadie le ha puesto nota en Readcrumbs. Si es un libro de Open Library,
    // enseñamos la nota de sus lectores en cuanto llegue (es la misma que sale en Inicio).
    const caja = h("p", { class: "vacio", text: "Todavía nadie le ha puesto nota. ¡Estrénalo!" });
    const bloque = h("section", { class: "bloque" }, h("h3", { text: "Valoración" }), caja);
    enOpenLibrary(datos.book.ol_key).then((ol) => {
      if (!ol) return;
      bloque.replaceChildren(h("h3", { text: "Valoración en Open Library" }),
        h("div", { class: "resumen-nota resumen-nota--fuera" },
          h("div", {}, h("div", { class: "resumen-nota__grande", text: nota(ol.nota) }), migas(ol.nota, { tamano: "11px" }),
            h("small", { text: plural(ol.notas, "nota", "notas") })),
          h("p", { class: "campo__ayuda" },
            ol.leyendo ? `${plural(ol.leyendo, "persona lo está", "personas lo están")} leyendo ahora en Open Library. ` : "",
            "En Readcrumbs aún no tiene notas: ¡estrénalo!"),
        ));
    }).catch(() => {});
    return bloque;
  }
  const titulo = c.genre_rank && datos.genre_name ? `Valoración · N.º ${c.genre_rank} en ${datos.genre_name.toLowerCase()}` : "Valoración";
  const barras = h("div", { class: "barras" });
  for (const estrellas of ["5", "4", "3", "2", "1"]) {
    barras.append(h("div", {}, estrellas, h("span", {}, h("i", { vars: { "--ancho": `${c.distribution[estrellas]}%` } }))));
  }
  return h("section", { class: "bloque" }, h("h3", { text: titulo }),
    h("div", { class: "resumen-nota" },
      h("div", {}, h("div", { class: "resumen-nota__grande", text: nota(c.average) }), migas(c.average, { tamano: "11px" }),
        h("small", { text: plural(c.votes, "nota", "notas") })),
      barras,
    ),
    c.reading_now ? h("p", { class: "campo__ayuda ficha__leyendo", text: `${plural(c.reading_now, "persona lo está", "personas lo están")} leyendo ahora` }) : null,
  );
}

function resenasDeAmigos() {
  if (!datos.reviews.length) return null;
  const leido = datos.friends.filter((a) => a.status === "leido").length;
  return h("section", { class: "bloque" },
    h("h3", { text: `Reseñas de tus amigos${leido ? ` · ${plural(leido, "amigo lo ha", "amigos lo han")} leído` : ""}` }),
    datos.reviews.map(resena),
  );
}

export function resena(r) {
  const texto = h("p", { text: r.body });
  const caja = h("article", { class: `resena ${r.spoiler ? "resena--spoiler" : ""}` },
    h("header", {}, avatar({ username: r.username, display_name: r.display_name }, "28px"), h("b", { text: r.display_name }),
      r.rating ? migas(r.rating, { tamano: "10px" }) : null, h("small", { text: hace(r.updated_at) })),
    texto,
  );
  if (r.spoiler) {
    // El texto se difumina con CSS y un botón lo destapa.
    texto.setAttribute("aria-hidden", "true");
    caja.append(h("button", { type: "button", class: "resena__tapa", text: "Contiene spoilers · Mostrar", on: { click: (ev) => {
      caja.classList.remove("resena--spoiler");
      texto.removeAttribute("aria-hidden");
      ev.currentTarget.remove();
    } } }));
  }
  return caja;
}

function amigosQueLoTienen() {
  if (!datos.friends.length) return null;
  return h("section", { class: "bloque" }, h("h3", { text: "Tus amigos y este libro" }),
    h("ul", { class: "amigos-libro" }, datos.friends.map((a) => h("li", {},
      avatar(a, "30px"),
      h("span", {}, h("b", { text: a.display_name }), " ", ESTADOS[a.status].nombre.toLowerCase()),
      a.rating ? migas(a.rating, { tamano: "10px" }) : null,
    ))),
  );
}

