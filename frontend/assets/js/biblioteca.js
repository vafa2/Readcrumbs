// ============================================================================
// Readcrumbs · Tu biblioteca
// ----------------------------------------------------------------------------
//   · Filtros por estado (Todo, Leyendo, Quiero leer, Leídos, Abandonados)
//     y orden.
//   · Lo que estás leyendo, con el progreso hecho de migas.
//   · Las baldas: "Leídos en 2026", "Quiero leer", "Leídos antes"...
//   · Al lado: el reto del año (un aro de migas), tus datos, "Tu año en
//     migas" y tus colecciones.
// ============================================================================

import { amigos, cifras, colecciones, libros } from "./api.js";
import { balda } from "./acciones.js";
import { abrirAnadir } from "./anadir.js";
import { actualizarPagina, anotar, confirmar, pedirTexto } from "./dialogos.js";
import { rastroDecorativo, rastroProgreso } from "./ficha.js";
import { iniciar } from "./marco.js";
import { idioma, t } from "./i18n.js";
import {
  $, $$, ESTADOS, MESES, avisar, esMovil, h, icono, leerFecha, nota, numero, plural, portada, tratarError, vacio,
} from "./ui.js";

const ANIO = new Date().getFullYear();
// Los leídos sin fecha de fin se agrupan aparte con esta clave.
const SIN_FECHA = "sin-fecha";
const PAGINAS_POR_HORA = 40;

const estado = {
  libros: [],
  resumen: null,
  colecciones: [],
  leyendoAmigos: new Map(),   // id del libro → nombres de amigos que lo leen
  filtro: "",
  orden: "recientes",
};

arrancar();

async function arrancar() {
  const yo = await iniciar({ pagina: "biblioteca" });
  if (!yo) return;

  // /biblioteca?ver=leido abre directamente ese filtro.
  const ver = new URLSearchParams(location.search).get("ver");
  if (ver && ESTADOS[ver]) estado.filtro = ver;

  for (const chip of $$("#estados .chip")) {
    chip.addEventListener("click", () => elegirFiltro(chip.dataset.estado));
  }
  prepararOrden();
  $("#nueva-coleccion").addEventListener("click", nuevaColeccion);
  $("#tu-anio").addEventListener("click", () => abrirAnio(ANIO));
  // Si cambias algo desde la ficha, el + o un diálogo, recargamos.
  document.addEventListener("readcrumbs:cambio", () => cargar());
  // Al cambiar el ancho de la ventana, cambian los libros que caben por balda.
  let espera;
  addEventListener("resize", () => { clearTimeout(espera); espera = setTimeout(pintarEstantes, 200); });

  await cargar();
  amigosLeyendo();
}

async function cargar() {
  try {
    [estado.libros, estado.resumen, estado.colecciones] = await Promise.all([libros.listar(), cifras.resumen(), colecciones.listar()]);
  } catch (error) {
    $("#estantes").replaceChildren(vacio(error.message));
    return;
  }
  pintarCuentas();
  pintarLeyendo();
  pintarEstantes();
  pintarReto();
  pintarTuAnio();
  pintarColecciones();
}

// Qué amigos están leyendo tus mismos libros ("Marta también lo lee").
async function amigosLeyendo() {
  try {
    const { friends } = await amigos.pagina();
    for (const amigo of friends) {
      if (!amigo.reading) continue;
      const lista = estado.leyendoAmigos.get(amigo.reading.id) || [];
      lista.push(amigo.display_name);
      estado.leyendoAmigos.set(amigo.reading.id, lista);
    }
    if (estado.leyendoAmigos.size) pintarLeyendo();
  } catch { /* sin amigos no pasa nada */ }
}

function elegirFiltro(filtro) {
  estado.filtro = filtro;
  const url = new URL(location.href);
  if (filtro) url.searchParams.set("ver", filtro); else url.searchParams.delete("ver");
  history.replaceState(history.state, "", url);
  pintarCuentas();
  pintarLeyendo();
  pintarEstantes();
}


// ---------------------------------------------------------------------------
// Cabecera y filtros
// ---------------------------------------------------------------------------
function pintarCuentas() {
  const total = estado.libros.length;
  $("#cuantos").textContent = total ? t("{libros} en tu rastro", { libros: plural(total, "libro", "libros") }) : t("Todavía sin libros");
  const cuentas = { total, leyendo: 0, quiero_leer: 0, leido: 0, abandonado: 0 };
  for (const libro of estado.libros) cuentas[libro.status] += 1;
  for (const b of $$("#estados [data-cuenta]")) b.textContent = cuentas[b.dataset.cuenta];
  for (const chip of $$("#estados .chip")) {
    chip.setAttribute("aria-pressed", String(chip.dataset.estado === estado.filtro));
    // "Abandonados" solo aparece si tienes alguno (o si es el filtro elegido).
    if (chip.dataset.estado === "abandonado") chip.hidden = !cuentas.abandonado && estado.filtro !== "abandonado";
  }
}

function ordenar(lista) {
  const copia = [...lista];
  const texto = (a, b) => a.localeCompare(b, idioma, { sensitivity: "base" });
  if (estado.orden === "titulo") return copia.sort((a, b) => texto(a.title, b.title));
  if (estado.orden === "autor") return copia.sort((a, b) => texto(a.authors || "", b.authors || ""));
  if (estado.orden === "nota") return copia.sort((a, b) => (b.rating ?? -1) - (a.rating ?? -1));
  // Recientes: lo último que has tocado (o terminado) primero.
  const fecha = (l) => l.finished_at || l.updated_at || l.added_at || "";
  return copia.sort((a, b) => fecha(b).localeCompare(fecha(a)));
}


// ---------------------------------------------------------------------------
// Leyendo ahora
// ---------------------------------------------------------------------------
function pintarLeyendo() {
  const caja = $("#leyendo");
  const leyendo = ordenar(estado.libros.filter((l) => l.status === "leyendo"));
  const ver = estado.filtro === "" || estado.filtro === "leyendo";
  caja.hidden = !ver || !leyendo.length;
  if (caja.hidden) return caja.replaceChildren();
  caja.replaceChildren(...leyendo.map(tarjetaLeyendo));
}

function tarjetaLeyendo(entrada) {
  const total = entrada.pages;
  const pagina = entrada.current_page || 0;
  const pct = total ? Math.min(100, Math.round((pagina / total) * 100)) : null;
  const quedan = total && pagina < total ? Math.max(1, Math.round((total - pagina) / PAGINAS_POR_HORA)) : null;
  const companeros = estado.leyendoAmigos.get(entrada.book_id);
  const datos = [
    pct !== null ? h("b", { text: `${pct} %` }) : null,
    total ? t("página {n} de {total}", { n: numero(pagina), total: numero(total) }) : t("vas por la página {n}", { n: numero(pagina) }),
    quedan ? t("te quedan ~{n} h", { n: quedan }) : null,
    companeros ? t(companeros.length > 1 ? "{nombres} también lo leen" : "{nombres} también lo lee", { nombres: companeros.join(t(" y ")) }) : null,
  ].filter(Boolean);

  return h("article", { class: "tarjeta tarjeta-leyendo" },
    h("button", { type: "button", class: "tarjeta-leyendo__portada", data: { libro: entrada.book_id }, "aria-label": t("Ficha de {titulo}", { titulo: entrada.title }) }, portada(entrada)),
    h("div", { class: "tarjeta-leyendo__textos" },
      h("h2", {}, h("button", { type: "button", data: { libro: entrada.book_id }, text: entrada.title })),
      h("p", { class: "tarjeta-leyendo__autor", text: entrada.authors }),
      rastroProgreso(pct ?? 0, 20),
      h("p", { class: "tarjeta-leyendo__datos" }, ...datos.flatMap((d, i) => (i ? [" · ", d] : [d]))),
      h("div", { class: "tarjeta-leyendo__botones" },
        h("button", { type: "button", class: "boton boton--suave boton--pequeno", text: t("Actualizar página"), on: { click: () => actualizarPagina(entrada) } }),
        h("button", { type: "button", class: "boton boton--suave boton--pequeno", text: t("Anotar en el diario"), on: { click: () => anotar({ libro: entrada }) } }),
      ),
    ),
  );
}


// ---------------------------------------------------------------------------
// Ordenar: el botón y su menú
// ---------------------------------------------------------------------------
// El menú es un "popover" de HTML: el propio navegador lo abre al pulsar el
// botón (atributo popovertarget) y lo cierra con Esc o al pulsar fuera.
// Aquí solo lo colocamos debajo del botón, marcamos la opción elegida y
// dejamos moverse por las opciones con las flechas del teclado.
function prepararOrden() {
  const boton = $("#orden");
  const menu = $("#orden-menu");
  const opciones = $$("button", menu);

  menu.addEventListener("toggle", (ev) => {
    const abierto = ev.newState === "open";
    boton.setAttribute("aria-expanded", String(abierto));
    if (!abierto) return;
    // Debajo del botón, sin salirse de la pantalla por la derecha.
    const caja = boton.getBoundingClientRect();
    const x = Math.min(caja.left, window.innerWidth - menu.offsetWidth - 12);
    menu.style.setProperty("--x", `${Math.max(12, x)}px`);
    menu.style.setProperty("--y", `${caja.bottom + 8}px`);
    (opciones.find((o) => o.getAttribute("aria-checked") === "true") || opciones[0]).focus();
  });
  // Si la página se mueve, el menú se quedaría flotando en otro sitio: lo cerramos.
  for (const suceso of ["resize", "scroll"]) {
    window.addEventListener(suceso, () => { if (menu.matches(":popover-open")) menu.hidePopover(); }, { passive: true });
  }

  for (const opcion of opciones) {
    opcion.addEventListener("click", () => {
      estado.orden = opcion.dataset.orden;
      for (const o of opciones) o.setAttribute("aria-checked", String(o === opcion));
      $("#orden-texto").textContent = opcion.textContent.toLowerCase();
      menu.hidePopover();
      boton.focus();
      pintarEstantes();
    });
  }
  // Flechas arriba/abajo, Inicio y Fin para moverse por el menú.
  menu.addEventListener("keydown", (ev) => {
    const i = opciones.indexOf(document.activeElement);
    const destino = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: opciones.length - 1 }[ev.key];
    if (destino === undefined) return;
    ev.preventDefault();
    opciones[(destino + opciones.length) % opciones.length].focus();
  });
}


// ---------------------------------------------------------------------------
// Las baldas
// ---------------------------------------------------------------------------
// Cuántos libros caben en una balda con el ancho que hay ahora.
function porBalda() {
  const ancho = $("#estantes").clientWidth || 900;
  const libro = esMovil() ? 96 : 134;
  return Math.max(3, Math.floor((ancho - 30) / libro));
}

function trocear(lista, tamano) {
  const trozos = [];
  for (let i = 0; i < lista.length; i += tamano) trozos.push(lista.slice(i, i + tamano));
  return trozos.length ? trozos : [[]];
}

function pintarEstantes() {
  const caja = $("#estantes");
  caja.removeAttribute("aria-busy");
  const deEstado = (s) => ordenar(estado.libros.filter((l) => l.status === s));

  if (!estado.libros.length) {
    caja.replaceChildren(vacio(t("Tu biblioteca está vacía. Pulsa **Buscar libro** para encontrar uno y guardarlo en «Quiero leer», «Leyendo» o «Leídos»."),
      h("button", { type: "button", class: "boton", text: t("Añadir mi primer libro"), on: { click: () => abrirAnadir() } }),
      // Quien viene de Goodreads puede traerse todo de golpe (Ajustes → Tus datos).
      h("a", { class: "boton boton--suave", href: "/ajustes#goodreads", text: t("Traer mis libros de Goodreads") })));
    return;
  }

  const estantes = [];
  if (estado.filtro === "") {
    // Vista "Todo": una balda por grupo, con un "Ver todos".
    const cabe = esMovil() ? 12 : porBalda();
    const leidos = deEstado("leido");
    const esteAnio = leidos.filter((l) => leerFecha(l.finished_at)?.getFullYear() === ANIO);
    const antes = leidos.filter((l) => !esteAnio.includes(l));
    const reto = estado.resumen?.goal ? t("{n} de {total}", { n: estado.resumen.read_this_year, total: estado.resumen.goal }) : null;
    estantes.push(estante(t("Leídos en {anio}", { anio: ANIO }), esteAnio, { cabe, filtro: "leido", vacia: t("Aún no has terminado ningún libro este año."), extra: reto }));
    estantes.push(estante(t("Quiero leer"), deEstado("quiero_leer"), { cabe, filtro: "quiero_leer", vacia: t("Guarda aquí los libros que te apetece leer.") }));
    if (antes.length) estantes.push(estante(t("Leídos antes"), antes, { cabe, filtro: "leido" }));
    const abandonados = deEstado("abandonado");
    if (abandonados.length) estantes.push(estante(t("Abandonados"), abandonados, { cabe, filtro: "abandonado" }));
  } else if (estado.filtro === "leyendo") {
    if (!deEstado("leyendo").length) estantes.push(vacio(t("Ahora mismo no estás leyendo nada. Abre un libro de «Quiero leer» y márcalo como «Leyendo».")));
  } else if (estado.filtro === "leido") {
    // Los leídos, agrupados por el año en que los terminaste.
    const porAnio = new Map();
    for (const libro of deEstado("leido")) {
      const anio = leerFecha(libro.finished_at)?.getFullYear() ?? SIN_FECHA;
      porAnio.set(anio, [...(porAnio.get(anio) || []), libro]);
    }
    const anios = [...porAnio.keys()].sort((a, b) => (b === SIN_FECHA ? -1 : a === SIN_FECHA ? 1 : b - a));
    for (const anio of anios) estantes.push(estante(anio === SIN_FECHA ? t("Sin fecha") : t("Leídos en {anio}", { anio }), porAnio.get(anio), { todo: true }));
    if (!anios.length) estantes.push(vacio(t("Todavía no has terminado ningún libro.")));
  } else {
    estantes.push(estante(ESTADOS[estado.filtro].plural, deEstado(estado.filtro), { todo: true, vacia: t("No hay libros aquí.") }));
  }
  caja.replaceChildren(...estantes);
}

function estante(titulo, entradas, { cabe = 8, filtro, vacia, todo = false, extra } = {}) {
  const cab = h("div", { class: "estante__cab" },
    h("h3", {}, titulo, h("small", { text: plural(entradas.length, "libro", "libros") })),
    extra && !todo ? h("span", { class: "estante__extra", text: extra }) : null,
    !todo && filtro && entradas.length > cabe
      ? h("button", { type: "button", class: "ver", text: t("Ver todos"), on: { click: () => { elegirFiltro(filtro); scrollTo({ top: 0, behavior: "smooth" }); } } })
      : null,
  );
  const baldas = todo
    ? trocear(entradas, porBalda()).map((trozo) => balda(trozo, { vacia }))
    : [balda(entradas.slice(0, cabe), { vacia })];
  return h("section", { class: "estante" }, cab, ...baldas);
}


// ---------------------------------------------------------------------------
// Reto del año: un aro de migas
// ---------------------------------------------------------------------------
function pintarReto() {
  const r = estado.resumen;
  // Ojo: replaceChildren(null) escribiría la palabra "null"; por eso el
  // botón solo se añade si ya tienes reto.
  $("#reto-titulo").replaceChildren(t("Reto {anio}", { anio: r.year }),
    ...(r.goal ? [h("button", { type: "button", class: "reto__cambiar", text: t("Cambiar"), on: { click: cambiarReto } })] : []));
  const aro = $("#reto-aro");
  const ritmo = $("#reto-ritmo");

  if (!r.goal) {
    aro.replaceChildren(h("div", { class: "reto__sin" },
      h("p", { text: t("¿Cuántos libros quieres leer en {anio}? Cada uno que termines será una miga del aro.", { anio: r.year }) }),
      h("button", { type: "button", class: "boton", text: t("Ponerme un reto"), on: { click: cambiarReto } }),
    ));
    ritmo.textContent = "";
  } else {
    // Como mucho 48 migas en el aro; si el reto es mayor, cada miga vale más de un libro.
    const cuantas = Math.min(r.goal, 48);
    const llenas = Math.min(cuantas, Math.round((r.read_this_year / r.goal) * cuantas));
    const migasAro = [];
    for (let i = 0; i < cuantas; i++) {
      migasAro.push(h("span", { class: `miga reto__miga${i < llenas ? "" : " miga--vacia"}`, vars: { "--angulo": `${(i / cuantas) * 360}deg` } }));
    }
    aro.replaceChildren(
      h("div", { class: "reto__circulo", role: "img", "aria-label": t("{n} de {total}", { n: r.read_this_year, total: plural(r.goal, "libro", "libros") }) }, ...migasAro),
      h("p", { class: "reto__centro", "aria-hidden": "true" }, h("b", { text: r.read_this_year }), h("span", { text: t("de {total}", { total: plural(r.goal, "libro", "libros") }) })),
    );
    if (r.read_this_year >= r.goal) ritmo.textContent = t("¡Reto cumplido! Todo lo que leas ahora es de regalo.");
    else if (r.ahead > 0) ritmo.textContent = t("Vas {libros} por delante de tu ritmo", { libros: plural(r.ahead, "libro", "libros") });
    else if (r.ahead === 0) ritmo.textContent = t("Vas justo a tu ritmo");
    else ritmo.textContent = t("Vas {libros} por detrás de tu ritmo", { libros: plural(-r.ahead, "libro", "libros") });
  }

  const dato = (valor, texto) => h("li", {}, h("b", { text: valor }), h("span", { text: texto }));
  $("#datos").replaceChildren(
    dato(numero(r.pages_this_year), t("páginas leídas")),
    dato(r.avg_rating ? nota(r.avg_rating) : "–", t("tu nota media")),
    dato(r.favourite_genre || "–", t("género favorito")),
    dato(plural(r.streak, "día", "días"), t("racha de lectura")),
  );
}

async function cambiarReto() {
  const valor = await pedirTexto({
    titulo: t("Reto {anio}", { anio: estado.resumen.year }),
    etiqueta: t("¿Cuántos libros quieres leer este año?"),
    valor: estado.resumen.goal || 12,
    tipo: "number",
    max: 500,
    ayuda: t("Lo puedes cambiar cuando quieras. Mejor un número que te apetezca que uno que te agobie."),
  });
  if (!valor) return;
  const meta = Number(valor);
  if (!Number.isInteger(meta) || meta < 1 || meta > 500) return avisar(t("Pon un número entre 1 y 500."));
  try {
    await cifras.reto(estado.resumen.year, meta);
    avisar(t("Reto guardado: {libros} en {anio}.", { libros: plural(meta, "libro", "libros"), anio: estado.resumen.year }));
    cargar();
  } catch (error) { tratarError(error); }
}


// ---------------------------------------------------------------------------
// Tu año en migas
// ---------------------------------------------------------------------------
function pintarTuAnio() {
  const diciembre = new Date().getMonth() === 11;
  $("#tu-anio-antes").textContent = diciembre ? t("Ya está aquí · {anio}", { anio: ANIO }) : t("Así va tu {anio}", { anio: ANIO });
  $("#tu-anio-texto").textContent = diciembre
    ? t("El resumen de todo lo que has leído en {anio}: tus favoritos, tus meses y lo que más sentiste.", { anio: ANIO })
    : t("Lo que llevas leído este año, mes a mes. El resumen completo, en diciembre.");
}

async function abrirAnio(anio) {
  const cuerpo = h("div", { class: "esqueleto ficha-cargando" });
  const panel = h("dialog", { tabindex: "-1", class: "panel anio", "aria-label": t("Tu año en migas, {anio}", { anio }) },
    h("button", { type: "button", class: "panel__cerrar", "aria-label": t("Cerrar"), on: { click: () => panel.close() } }, icono("cerrar")),
    cuerpo,
  );
  panel.addEventListener("click", (ev) => { if (ev.target === panel) panel.close(); });
  panel.addEventListener("click", (ev) => { if (ev.target.closest("[data-libro]")) panel.close(); }, true);
  panel.addEventListener("close", () => panel.remove());
  document.body.append(panel);
  panel.showModal();
  panel.focus();   // el foco al panel, no a la ×

  let a;
  try { a = await cifras.anio(anio); } catch (error) { cuerpo.replaceWith(vacio(error.message)); return; }

  const horas = Math.round(a.minutes / 60);
  const maximo = Math.max(1, ...a.by_month);
  const cifra = (valor, texto) => h("li", {}, h("b", { text: valor }), h("span", { text: texto }));

  cuerpo.replaceWith(
    h("header", { class: "anio__cab" },
      rastroDecorativo(),
      h("p", { class: "anio__antes", text: t("Tu año en migas") }),
      h("h2", { class: "anio__numero", text: anio }),
      h("p", { class: "anio__frase", text: a.count
        ? `${t("{libros} y {paginas} páginas.", { libros: plural(a.count, "libro", "libros"), paginas: numero(a.pages) })} ${a.best_month ? t("Tu mejor mes fue {mes}.", { mes: a.best_month }) : ""}`
        : t("Todavía no has terminado ningún libro este año. ¡Aún estás a tiempo!") }),
    ),
    h("div", { class: "panel__cuerpo" },
      h("ul", { class: "anio__cifras" },
        cifra(numero(a.count), a.count === 1 ? t("libro") : t("libros")),
        cifra(numero(a.pages), t("páginas")),
        cifra(horas ? `${numero(horas)} h` : "–", t("leyendo (apuntadas)")),
        cifra(numero(a.days_read), t("días con lectura")),
        cifra(plural(a.longest_streak, "día", "días"), t("racha más larga")),
        cifra(a.avg_rating ? nota(a.avg_rating) : "–", t("nota media")),
      ),
      h("section", { class: "bloque" },
        h("h3", { text: t("Mes a mes") }),
        h("ol", { class: "meses" }, a.by_month.map((n, i) => h("li", { title: `${MESES[i]}: ${plural(n, "libro", "libros")}` },
          h("span", { class: "meses__columna" }, Array.from({ length: n }, () => h("span", { class: "miga" }))),
          h("span", { class: "meses__barra", vars: { "--alto": `${(n / maximo) * 100}%` } }),
          h("span", { class: "meses__letra", text: MESES[i][0].toUpperCase() }),
        ))),
      ),
      a.favourites.length ? h("section", { class: "bloque" },
        h("h3", { text: t("Tus favoritos") }),
        h("div", { class: "anio__favoritos" }, a.favourites.map((libro) => h("button", { type: "button", class: "anio__libro", data: { libro: libro.id } },
          portada(libro), h("b", { text: libro.title }), h("span", { text: nota(libro.rating) })))),
      ) : null,
      a.longest ? h("section", { class: "bloque anio__extremos" },
        extremo(t("El más largo"), a.longest),
        a.shortest && a.shortest.id !== a.longest.id ? extremo(t("El más corto"), a.shortest) : null,
      ) : null,
      a.top_moods.length ? h("section", { class: "bloque" },
        h("h3", { text: t("Lo que más sentiste") }),
        h("div", { class: "chips" }, a.top_moods.map((m) => h("span", { class: "chip chip--estatico" }, m.name, h("b", { text: m.n })))),
      ) : null,
      a.top_genres.length ? h("section", { class: "bloque" },
        h("h3", { text: t("Tus géneros") }),
        h("div", { class: "chips" }, a.top_genres.map((g) => h("span", { class: "chip chip--estatico" }, g.name, h("b", { text: g.n })))),
      ) : null,
      a.quotes ? h("p", { class: "anio__citas" }, `${t("Y guardaste {citas} en tu diario.", { citas: plural(a.quotes, "cita", "citas") })} `, h("a", { class: "enlace", href: "/diario#citas", text: t("Verlas") })) : null,
    ),
  );
}

function extremo(titulo, libro) {
  return h("button", { type: "button", class: "anio__extremo", data: { libro: libro.id } },
    portada(libro),
    h("span", {}, h("span", { class: "anio__extremo-antes", text: titulo }), h("b", { text: libro.title }), h("span", { text: plural(libro.pages, "página", "páginas") })),
  );
}


// ---------------------------------------------------------------------------
// Colecciones
// ---------------------------------------------------------------------------
function pintarColecciones() {
  const lista = $("#colecciones-lista");
  if (!estado.colecciones.length) {
    lista.replaceChildren(h("li", { class: "colecciones__vacio", text: t("Agrupa libros a tu manera: «Para el verano», «Para regalar», «Japón»… Desde la ficha de cada libro los metes en la que quieras.") }));
    return;
  }
  lista.replaceChildren(...estado.colecciones.map((c) => h("li", {},
    h("button", { type: "button", class: "coleccion", on: { click: () => abrirColeccion(c.id) } },
      h("span", { class: "coleccion__portadas", "aria-hidden": "true" },
        ...(c.covers.length ? c.covers.map((libro) => portada(libro)) : [h("span", { class: "coleccion__hueco" })])),
      h("span", {}, h("b", { text: c.name }), h("span", { class: "coleccion__cuantos", text: plural(c.total, "libro", "libros") })),
    ),
  )));
}

async function nuevaColeccion() {
  const nombre = await pedirTexto({ titulo: t("Nueva colección"), etiqueta: t("Nombre"), boton: t("Crear"), max: 60, ayuda: t("Por ejemplo: «Para el verano» o «Me los regaló Marta».") });
  if (!nombre) return;
  try {
    await colecciones.crear(nombre);
    avisar(t("Colección «{nombre}» creada. Mete libros desde su ficha.", { nombre }));
    estado.colecciones = await colecciones.listar();
    pintarColecciones();
  } catch (error) { tratarError(error); }
}

async function abrirColeccion(id) {
  const cuerpo = h("div", { class: "panel__cuerpo coleccion-panel" }, h("div", { class: "esqueleto ficha-cargando" }));
  const panel = h("dialog", { tabindex: "-1", class: "panel panel--claro", "aria-label": t("Colección") },
    h("button", { type: "button", class: "panel__cerrar", "aria-label": t("Cerrar"), on: { click: () => panel.close() } }, icono("cerrar")),
    cuerpo,
  );
  panel.addEventListener("click", (ev) => { if (ev.target === panel) panel.close(); });
  panel.addEventListener("click", (ev) => { if (ev.target.closest("[data-libro]")) panel.close(); }, true);
  panel.addEventListener("close", () => panel.remove());
  document.body.append(panel);
  panel.showModal();
  panel.focus();   // el foco al panel, no a la ×

  let c;
  try { c = await colecciones.ver(id); } catch (error) { cuerpo.replaceChildren(vacio(error.message)); return; }
  cuerpo.replaceChildren(
    h("p", { class: "antetitulo", text: t("Colección") }),
    h("h2", { class: "coleccion-panel__titulo", text: c.name }),
    h("p", { class: "coleccion-panel__cuantos", text: plural(c.books.length, "libro", "libros") }),
    h("div", { class: "perfil__botones" },
      h("button", { type: "button", class: "boton boton--suave", text: t("Cambiar nombre"), on: { click: async () => {
        const nombre = await pedirTexto({ titulo: t("Cambiar nombre"), etiqueta: t("Nombre"), valor: c.name, max: 60 });
        if (!nombre) return;
        try { await colecciones.renombrar(id, nombre); panel.close(); cargar(); } catch (error) { tratarError(error); }
      } } }),
      h("button", { type: "button", class: "boton boton--neutro", text: t("Borrar colección"), on: { click: async () => {
        if (!await confirmar({ titulo: t("¿Borrar «{nombre}»?", { nombre: c.name }), texto: t("Los libros siguen en tu biblioteca; solo se borra la colección."), si: t("Borrar"), peligro: true })) return;
        try { await colecciones.borrar(id); panel.close(); cargar(); } catch (error) { tratarError(error); }
      } } }),
    ),
    ...(c.books.length
      ? trocear(c.books, esMovil() ? 3 : 4).map((trozo) => balda(trozo))
      : [vacio(t("Esta colección está vacía. Abre la ficha de un libro y márcala en «Tus colecciones»."))]),
    c.books.length ? h("p", { class: "campo__ayuda", text: t("Para sacar un libro, ábrelo y desmárcala en «Tus colecciones».") }) : null,
  );
}
