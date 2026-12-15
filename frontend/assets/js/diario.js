// ============================================================================
// Readcrumbs · Tu diario
// ----------------------------------------------------------------------------
// Todo sale de GET /api/journal?month=AAAA-MM, que ya viene agrupado por
// días. Cada día puede tener:
//   reading  → páginas que leíste ese día (con tus notas de ese libro)
//   finished → un libro que terminaste
//   started  → un libro que empezaste
//   quote    → una cita que guardaste
//   note     → una nota (de un libro o suelta)
// Al lado: el calendario del mes hecho de migas y las cifras del mes.
// ============================================================================

import { diario, libros } from "./api.js";
import { anotar, confirmar } from "./dialogos.js";
import { iniciar } from "./marco.js";
import { enIngles, t } from "./i18n.js";
import {
  $, DIAS, DIAS_CORTOS, MESES, avisar, capitalizar, h, icono, leerFecha, migas, numero, plural, portada, tratarError, vacio,
} from "./ui.js";

const estado = { mes: null, hoy: null, misLibros: [] };

arrancar();

async function arrancar() {
  const yo = await iniciar({ pagina: "diario" });
  if (!yo) return;

  $("#mes-antes").addEventListener("click", () => moverMes(-1));
  $("#mes-despues").addEventListener("click", () => moverMes(1));
  $("#escribir").addEventListener("click", () => {
    // Para elegir de qué libro es la nota: primero los que estás leyendo.
    const orden = { leyendo: 0, quiero_leer: 1, leido: 2, abandonado: 3 };
    const opciones = [...estado.misLibros].sort((a, b) => orden[a.status] - orden[b.status]);
    anotar({ opciones });
  });
  document.addEventListener("readcrumbs:cambio", () => { cargar(); pintarCitas(); });

  try { estado.misLibros = await libros.listar(); } catch { /* sin libros: notas sueltas */ }
  await cargar();
  await pintarCitas();
  if (location.hash === "#citas") $("#citas").scrollIntoView();
}

function moverMes(paso) {
  const [anio, mes] = estado.mes.split("-").map(Number);
  const fecha = new Date(anio, mes - 1 + paso, 1);
  estado.mes = `${fecha.getFullYear()}-${String(fecha.getMonth() + 1).padStart(2, "0")}`;
  cargar();
}

async function cargar() {
  let datos;
  try {
    datos = await diario.mes(estado.mes);
  } catch (error) {
    $("#dias").replaceChildren(vacio(error.message));
    return;
  }
  estado.mes = datos.month;
  estado.hoy = datos.today;
  const [anio, mes] = datos.month.split("-").map(Number);
  $("#mes").textContent = (enIngles ? `${capitalizar(MESES[mes - 1])} ${anio}` : `${capitalizar(MESES[mes - 1])} de ${anio}`);
  // No se puede ir a meses que aún no han llegado.
  $("#mes-despues").disabled = datos.month >= datos.today.slice(0, 7);

  pintarDias(datos.days);
  pintarCalendario(datos);
  pintarCifras(datos.stats, mes);
}


// ---------------------------------------------------------------------------
// Los días
// ---------------------------------------------------------------------------
function pintarDias(dias) {
  const lista = $("#dias");
  lista.removeAttribute("aria-busy");
  if (!dias.length) {
    lista.replaceChildren(h("li", {}, vacio(t("Este mes aún no hay nada apuntado. Cuando actualices la página de un libro, escribas una nota o guardes una cita, aparecerá aquí."))));
    return;
  }
  lista.replaceChildren(...dias.map(({ day, items }) => {
    const fecha = leerFecha(day);
    return h("li", { class: "dia" },
      h("p", { class: "dia__fecha" }, h("b", { text: fecha.getDate() }), h("span", { text: nombreDelDia(day) })),
      h("div", { class: "dia__cosas" }, items.map(pintarCosa)),
    );
  }));
}

function nombreDelDia(dia) {
  const dias = Math.round((leerFecha(estado.hoy) - leerFecha(dia)) / 86400000);
  if (dias === 0) return t("Hoy");
  if (dias === 1) return t("Ayer");
  return capitalizar(DIAS[leerFecha(dia).getDay()]);
}

function pintarCosa(cosa) {
  if (cosa.type === "reading") return tarjetaLibro(cosa.book, cosa.book.title, [
    t("Leíste {paginas}", { paginas: plural(cosa.pages, "página", "páginas") }),
    cosa.from_page !== null && cosa.to_page ? t("de la {desde} a la {hasta}", { desde: cosa.from_page, hasta: cosa.to_page }) : null,
    cosa.minutes ? `${cosa.minutes} min` : null,
  ], cosa.notes.map((n) => nota(n)), "lectura");

  if (cosa.type === "finished") {
    const vez = cosa.reading_number > 1 ? t("Lectura n.º {n}", { n: cosa.reading_number }) : null;
    return tarjetaLibro(cosa.book, t("Terminaste {titulo}", { titulo: cosa.book.title }), [
      vez,
      cosa.days ? t("en {dias}", { dias: plural(cosa.days, "día", "días") }) : null,
      cosa.rating ? h("span", { class: "dia__nota" }, `${t("tu nota")} `, migas(cosa.rating, { tamano: "10px" })) : null,
    ], cosa.review ? [h("p", { class: "dia__texto", text: cosa.review })] : [], "terminado");
  }

  if (cosa.type === "started") return tarjetaLibro(cosa.book, t("Empezaste {titulo}", { titulo: cosa.book.title }), [cosa.book.authors], [], "empezado");

  if (cosa.type === "quote") {
    return h("figure", { class: "cita" },
      h("blockquote", { text: `«${cosa.body}»` }),
      h("figcaption", {},
        [cosa.book?.title, cosa.page ? `p. ${cosa.page}` : null].filter(Boolean).join(" · ") || t("Cita suelta"),
        borrar(cosa.id, t("esta cita"))),
    );
  }

  // Nota: de un libro o suelta.
  return h("article", { class: "tarjeta dia__suelta" },
    h("p", { class: "dia__sobre" }, icono("lapiz"), cosa.book ? t("Nota sobre {titulo}", { titulo: cosa.book.title }) : t("Nota"), borrar(cosa.id, t("esta nota"))),
    h("p", { class: "dia__texto", text: cosa.body }),
  );
}

function tarjetaLibro(libro, titulo, datos, debajo = [], clase = "") {
  const linea = datos.filter(Boolean);
  return h("article", { class: `tarjeta dia__libro${clase ? ` dia__libro--${clase}` : ""}` },
    h("button", { type: "button", class: "dia__portada", data: { libro: libro.id }, "aria-label": t("Ficha de {titulo}", { titulo: libro.title }) }, portada(libro)),
    h("div", { class: "dia__textos" },
      h("h3", {}, h("button", { type: "button", data: { libro: libro.id }, text: titulo })),
      linea.length ? h("p", { class: "dia__datos" }, ...linea.flatMap((d, i) => (i ? [" · ", d] : [d]))) : null,
      ...debajo,
    ),
  );
}

function nota(n) {
  return h("p", { class: "dia__texto" }, n.body, n.page ? h("span", { class: "dia__pagina", text: ` (p. ${n.page})` }) : null, borrar(n.id, "esta nota"));
}

// Botón pequeño para borrar una nota o una cita.
function borrar(id, que) {
  return h("button", { type: "button", class: "dia__borrar", "aria-label": t("Borrar {que}", { que }), title: t("Borrar {que}", { que }), on: { click: async () => {
    if (!await confirmar({ titulo: t("¿Borrar {que}?", { que }), texto: t("No se puede deshacer."), si: t("Borrar"), peligro: true })) return;
    try {
      await diario.borrar(id);
      avisar(t("Borrado."));
      cargar();
      pintarCitas();
    } catch (error) { tratarError(error); }
  } } }, icono("cerrar"));
}


// ---------------------------------------------------------------------------
// Calendario de migas y cifras del mes
// ---------------------------------------------------------------------------
function pintarCalendario({ calendar, today, month, stats }) {
  const leidos = new Set(calendar.read_days);
  const esEsteMes = today.startsWith(month);
  const hoy = esEsteMes ? Number(today.slice(8, 10)) : null;
  const celdas = DIAS_CORTOS.map((letra) => h("span", { class: "calendario__letra", text: letra }));
  // Huecos antes del día 1 (si el mes empieza en miércoles, dos huecos).
  for (let i = 0; i < calendar.first_weekday; i++) celdas.push(h("span"));
  for (let d = 1; d <= calendar.days_in_month; d++) {
    const futuro = hoy !== null && d > hoy;
    let clase = "miga";
    if (d === hoy) clase += leidos.has(d) ? " calendario__hoy" : " miga--vacia";
    else if (leidos.has(d)) clase += " calendario__leido";
    else clase += futuro ? " miga--vacia calendario__futuro" : " miga--vacia";
    // El día de hoy va dentro de un aro punteado.
    celdas.push(h("span", { class: `calendario__dia${d === hoy ? " calendario__dia--hoy" : ""}`, title: `${d}${leidos.has(d) ? `: ${t("leíste")}` : ""}` }, h("span", { class: clase })));
  }
  $("#calendario").replaceChildren(...celdas);
  $("#calendario").setAttribute("aria-label", t("Leíste {dias} este mes", { dias: plural(leidos.size, "día", "días") }));
  $("#calendario").setAttribute("role", "img");
  const hasta = hoy ?? calendar.days_in_month;
  $("#calendario-dias").replaceChildren(h("b", { text: leidos.size }), ` ${t("de {dias}", { dias: plural(hasta, "día", "días") })}`);
  $("#calendario-racha").replaceChildren(`${t("Racha:")} `, h("b", { text: plural(stats.streak, "día", "días") }));
}

function pintarCifras(cifras, mes) {
  const horas = Math.round(cifras.minutes / 60);
  const dato = (valor, texto) => h("li", {}, h("b", { text: valor }), h("span", { text: texto }));
  $("#cifras-mes").replaceChildren(
    dato(numero(cifras.pages), t("páginas en {mes}", { mes: MESES[mes - 1] })),
    dato(horas ? `${horas} h` : `${cifras.minutes} min`, t("de lectura")),
    dato(numero(cifras.finished), cifras.finished === 1 ? t("libro terminado") : t("libros terminados")),
    h("li", {}, h("a", { href: "#citas", class: "datos__enlace" }, h("b", { text: numero(cifras.quotes_total) }), h("span", { text: cifras.quotes_total === 1 ? t("cita guardada") : t("citas guardadas") }))),
  );
}


// ---------------------------------------------------------------------------
// Todas tus citas
// ---------------------------------------------------------------------------
async function pintarCitas() {
  let citas;
  try { citas = await diario.citas(); } catch { return; }
  $("#citas").hidden = citas.length === 0;
  $("#citas-lista").replaceChildren(...citas.map((c) => h("li", {},
    h("figure", { class: "cita" },
      h("blockquote", { text: `«${c.body}»` }),
      h("figcaption", {},
        c.book ? h("button", { type: "button", data: { libro: c.book.id }, text: c.book.title }) : t("Cita suelta"),
        c.page ? ` · p. ${c.page}` : "",
        borrar(c.id, t("esta cita")),
      ),
    ),
  )));
}
