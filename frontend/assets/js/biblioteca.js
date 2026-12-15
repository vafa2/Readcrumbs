// ============================================================================
// Readcrumbs · tu biblioteca
// ----------------------------------------------------------------------------
// Cómo está organizado este archivo:
//   1. Estado: los datos que tiene la página en memoria.
//   2. Arranque: comprobar la sesión y cargar los libros.
//   3. Pintar la lista (filtrar, ordenar y crear las filas).
//   4. Diálogo "Añadir libro" (con búsqueda en Open Library).
//   5. Diálogo "Ficha" (ver, editar y quitar un libro).
//   6. Cuenta: menú, salir y borrar.
//   7. Utilidades pequeñas (fechas, textos, colores...).
//
// Regla de seguridad que se sigue en todo el archivo: los datos que escribe
// la persona (títulos, reseñas...) se meten en la página SIEMPRE con
// textContent, nunca con innerHTML. textContent trata todo como texto, así
// que un título como "<script>..." se ve tal cual y no se ejecuta (XSS).
// ============================================================================

import { cuenta, libros, ErrorApi } from "./api.js";

const $ = (selector, dentro = document) => dentro.querySelector(selector);
const $$ = (selector, dentro = document) => [...dentro.querySelectorAll(selector)];


// 1. Estado ---------------------------------------------------------------------

const estado = {
  entradas: [],        // todos los libros de la persona, tal como los da la API
  estante: "todos",    // pestaña activa: todos | quiero_leer | leyendo | leido
  texto: "",           // lo escrito en el buscador
  etiqueta: "",        // etiqueta elegida en el filtro
  orden: "recientes",
};

const NOMBRES_ESTADO = { quiero_leer: "Quiero leer", leyendo: "Leyendo", leido: "Leído" };


// 2. Arranque ---------------------------------------------------------------------

async function arrancar() {
  // Estante guardado en la dirección: /biblioteca?estante=leido
  const pedido = new URLSearchParams(location.search).get("estante");
  if (pedido && pedido in NOMBRES_ESTADO) estado.estante = pedido;

  pintarEsqueleto();
  try {
    const persona = await cuenta.yo();
    $("#nombre-persona").textContent = persona.display_name || persona.username;
    estado.entradas = await libros.listar();
  } catch (error) {
    return tratarError(error);
  }
  $("#lista").setAttribute("aria-busy", "false");
  pintarTodo();
}

// Si la sesión ha caducado (401) se vuelve a la página de entrar.
function tratarError(error, dondeAvisar) {
  if (error instanceof ErrorApi && error.estado === 401) {
    location.replace("/entrar");
    return;
  }
  if (dondeAvisar) dondeAvisar.textContent = error.message;
  else avisar(error.message);
}


// 3. Pintar la lista ---------------------------------------------------------------

function pintarTodo() {
  pintarResumen();
  pintarEstantes();
  pintarFiltroEtiquetas();
  pintarLista();
}

// Frase de resumen bajo el título, calculada con los propios libros.
function pintarResumen() {
  const anio = new Date().getFullYear();
  const cuenta = contarPorEstado();
  const leidosEsteAnio = estado.entradas.filter(
    (e) => e.status === "leido" && e.finished_at && e.finished_at.startsWith(String(anio))
  );
  const paginas = leidosEsteAnio.reduce((suma, e) => suma + (e.pages || 0), 0);

  if (!estado.entradas.length) {
    $("#resumen").textContent = "Un cuaderno en blanco. Empieza por el libro que tengas más cerca.";
    return;
  }
  const frases = [];
  if (leidosEsteAnio.length) {
    let frase = `en ${anio} has terminado ${plural(leidosEsteAnio.length, "libro", "libros")}`;
    if (paginas) frase += ` (${paginas.toLocaleString("es-ES")} páginas)`;
    frases.push(frase);
  }
  if (cuenta.leyendo === 1) frases.push("tienes uno entre manos");
  if (cuenta.leyendo > 1) frases.push(`tienes ${cuenta.leyendo} entre manos`);
  if (cuenta.quiero_leer === 1) frases.push("te espera uno más");
  if (cuenta.quiero_leer > 1) frases.push(`te esperan ${cuenta.quiero_leer}`);
  if (!frases.length) frases.push(`tienes ${plural(estado.entradas.length, "libro", "libros")} en tu cuaderno`);

  const texto = unirFrases(frases);
  $("#resumen").textContent = texto.charAt(0).toUpperCase() + texto.slice(1) + ".";
}

function contarPorEstado() {
  const cuenta = { todos: estado.entradas.length, quiero_leer: 0, leyendo: 0, leido: 0 };
  for (const e of estado.entradas) cuenta[e.status] += 1;
  return cuenta;
}

function pintarEstantes() {
  const cuenta = contarPorEstado();
  for (const hueco of $$("[data-cuenta]")) hueco.textContent = cuenta[hueco.dataset.cuenta];
  for (const pestana of $$(".estante")) {
    const activa = pestana.dataset.estado === estado.estante;
    pestana.setAttribute("aria-selected", String(activa));
    pestana.tabIndex = activa ? 0 : -1;
    if (activa) $("#lista").setAttribute("aria-labelledby", pestana.id);
  }
}

function pintarFiltroEtiquetas() {
  const etiquetas = new Set();
  for (const e of estado.entradas) for (const t of separar(e.tags)) etiquetas.add(t);
  const select = $("#filtro-etiqueta");
  const ordenadas = [...etiquetas].sort((a, b) => a.localeCompare(b, "es"));
  if (!ordenadas.includes(estado.etiqueta)) estado.etiqueta = "";

  select.replaceChildren(new Option("Todas", ""));
  for (const t of ordenadas) select.append(new Option(t, t));
  select.value = estado.etiqueta;
  // Si no hay etiquetas, el filtro sobra.
  select.closest(".herramientas__orden").hidden = ordenadas.length === 0;
}

function entradasVisibles() {
  const buscado = normalizar(estado.texto);
  let lista = estado.entradas.filter((e) => {
    if (estado.estante !== "todos" && e.status !== estado.estante) return false;
    if (estado.etiqueta && !separar(e.tags).includes(estado.etiqueta)) return false;
    if (buscado && !normalizar(`${e.title} ${e.authors || ""} ${e.tags || ""}`).includes(buscado)) return false;
    return true;
  });

  const porTexto = (campo) => (a, b) => (a[campo] || "").localeCompare(b[campo] || "", "es", { sensitivity: "base" });
  const ordenes = {
    recientes: (a, b) => (b.added_at || "").localeCompare(a.added_at || ""),
    titulo: porTexto("title"),
    autor: porTexto("authors"),
    nota: (a, b) => (b.rating || 0) - (a.rating || 0) || porTexto("title")(a, b),
    terminados: (a, b) => (b.finished_at || "").localeCompare(a.finished_at || ""),
  };
  lista = [...lista].sort(ordenes[estado.orden]);
  return lista;
}

function pintarLista() {
  const visibles = entradasVisibles();
  const contenedor = $("#libros");
  contenedor.replaceChildren(...visibles.map(crearFila));

  const vacio = $("#vacio");
  vacio.hidden = visibles.length > 0;
  if (!visibles.length) pintarVacio();

  $("#lista-estado").textContent = `${plural(visibles.length, "libro", "libros")} en este estante.`;
}

// Crea la fila de un libro a partir de la <template> del HTML.
function crearFila(entrada) {
  const fila = $("#plantilla-libro").content.firstElementChild.cloneNode(true);
  fila.dataset.estado = entrada.status;
  fila.dataset.id = entrada.book_id;

  $(".libro__portada", fila).append(crearPortada(entrada));
  const abrir = $(".libro__abrir", fila);
  abrir.textContent = entrada.title;
  abrir.addEventListener("click", () => abrirFicha(entrada.book_id));

  $(".libro__autor", fila).textContent = [entrada.authors, entrada.published_year].filter(Boolean).join(" · ");

  const etiquetas = $(".libro__etiquetas", fila);
  for (const t of separar(entrada.tags)) {
    const span = document.createElement("span");
    span.className = "etiqueta";
    span.textContent = t;
    etiquetas.append(span);
  }

  $(".libro__fase", fila).textContent = NOMBRES_ESTADO[entrada.status];
  $(".libro__fecha", fila).textContent = textoFecha(entrada);
  pintarNotas($(".notas", fila), entrada.rating);
  $(".libro__resena", fila).textContent = entrada.review || "";
  return fila;
}

function pintarNotas(contenedor, nota) {
  contenedor.replaceChildren();
  if (!nota) {
    contenedor.removeAttribute("aria-label");
    return;
  }
  contenedor.setAttribute("aria-label", `Nota: ${nota} de 5`);
  for (let i = 1; i <= 5; i++) {
    const marca = document.createElement("span");
    marca.className = "notas__marca" + (i <= nota ? " es-llena" : "");
    contenedor.append(marca);
  }
}

const TEXTOS_VACIO = {
  todos: ["Tu cuaderno está en blanco.", "Añade el primer libro: el que tienes en la mesilla, por ejemplo."],
  leyendo: ["No estás leyendo nada ahora mismo.", "Cuando empieces uno, márcalo como «Leyendo» y aparecerá aquí."],
  quiero_leer: ["No tienes nada pendiente.", "Eso no le pasa a casi nadie. Apunta aquí lo que te recomienden."],
  leido: ["Aún no has cerrado ningún libro aquí.", "Cuando termines uno, aparecerá en este estante con tu nota."],
};

function pintarVacio() {
  const filtrando = estado.texto || estado.etiqueta;
  const [titulo, texto] = filtrando
    ? ["Nada coincide con tu búsqueda.", "Prueba con otra palabra o quita el filtro de etiqueta."]
    : TEXTOS_VACIO[estado.estante];
  $("#vacio-titulo").textContent = titulo;
  $("#vacio-texto").textContent = texto;

  const vacio = $("#vacio");
  $(".boton", vacio)?.remove();
  if (!filtrando && estado.estante !== "leyendo") {
    const boton = document.createElement("button");
    boton.type = "button";
    boton.className = "boton boton--hueco";
    boton.textContent = "Añadir un libro";
    boton.addEventListener("click", abrirAnadir);
    vacio.append(boton);
  }
}

// Filas grises mientras llegan los datos.
function pintarEsqueleto() {
  const filas = [72, 54, 64].map((ancho) => {
    const li = document.createElement("li");
    li.className = "libro libro--cargando";
    li.setAttribute("aria-hidden", "true");
    const portada = document.createElement("div");
    portada.className = "libro__portada";
    const datos = document.createElement("div");
    datos.className = "libro__datos";
    for (const w of [ancho, ancho / 2]) {
      const barra = document.createElement("span");
      barra.className = "barra";
      barra.style.setProperty("--w", `${w}%`);
      datos.append(barra);
    }
    li.append(portada, datos);
    return li;
  });
  $("#libros").replaceChildren(...filas);
}

// Portada: la imagen de Open Library si existe; si no (o si falla al
// cargar), una "portada de tela" con el título y un color propio.
function crearPortada(entrada) {
  if (entrada.cover_url && entrada.cover_url.startsWith("https://")) {
    const img = document.createElement("img");
    img.src = entrada.cover_url;
    img.alt = "";
    img.loading = "lazy";
    img.decoding = "async";
    img.addEventListener("error", () => img.replaceWith(crearTela(entrada.title)), { once: true });
    return img;
  }
  return crearTela(entrada.title);
}

const TELAS = ["#4d6472", "#5a7149", "#9a5a26", "#86682f", "#2f4a46", "#6a5560", "#6b5641", "#22302b"];

function crearTela(titulo) {
  const tela = document.createElement("div");
  tela.className = "portada-tela";
  // El color sale de una "huella" numérica del título: el mismo título
  // siempre da el mismo color.
  let huella = 0;
  for (const letra of titulo) huella = (huella * 31 + letra.codePointAt(0)) >>> 0;
  tela.style.setProperty("--tela", TELAS[huella % TELAS.length]);
  const texto = document.createElement("span");
  texto.textContent = titulo;
  tela.append(texto);
  return tela;
}


// Eventos de la lista -----------------------------------------------------------------

function cambiarEstante(nuevo, { enfocar = false } = {}) {
  estado.estante = nuevo;
  const url = new URL(location.href);
  if (nuevo === "todos") url.searchParams.delete("estante");
  else url.searchParams.set("estante", nuevo);
  history.replaceState(null, "", url);
  pintarEstantes();
  pintarLista();
  if (enfocar) $(`.estante[data-estado="${nuevo}"]`).focus();
}

const pestanas = $$(".estante");
for (const pestana of pestanas) {
  pestana.addEventListener("click", () => cambiarEstante(pestana.dataset.estado));
  pestana.addEventListener("keydown", (evento) => {
    if (evento.key !== "ArrowRight" && evento.key !== "ArrowLeft") return;
    const paso = evento.key === "ArrowRight" ? 1 : -1;
    const siguiente = pestanas[(pestanas.indexOf(pestana) + paso + pestanas.length) % pestanas.length];
    cambiarEstante(siguiente.dataset.estado, { enfocar: true });
  });
}

// Buscar mientras se escribe, esperando 150 ms a que se deje de teclear.
let esperaBusqueda;
$("#buscar").addEventListener("input", (evento) => {
  clearTimeout(esperaBusqueda);
  esperaBusqueda = setTimeout(() => {
    estado.texto = evento.target.value;
    pintarLista();
  }, 150);
});
$("#filtro-etiqueta").addEventListener("change", (evento) => {
  estado.etiqueta = evento.target.value;
  pintarLista();
});
$("#orden").addEventListener("change", (evento) => {
  estado.orden = evento.target.value;
  pintarLista();
});


// Diálogos: comportamiento común ---------------------------------------------------------

for (const dialogo of $$("dialog")) {
  // Botones con data-cerrar cierran su diálogo.
  for (const boton of $$("[data-cerrar]", dialogo)) boton.addEventListener("click", () => dialogo.close());
  // Clic en el fondo oscuro (fuera de la caja) también cierra.
  dialogo.addEventListener("click", (evento) => {
    if (evento.target === dialogo) dialogo.close();
  });
}


// 4. Añadir libro ----------------------------------------------------------------------------

const dialogoAnadir = $("#dialogo-anadir");
const formAnadir = $("#form-anadir");
let datosOpenLibrary = {};   // isbn y portada del resultado elegido

function abrirAnadir() {
  formAnadir.reset();
  mostrarPasoBusqueda();
  $("#busqueda-texto").value = "";
  $("#busqueda-resultados").replaceChildren();
  $("#busqueda-estado").textContent = "Los datos vienen de Open Library, un catálogo abierto.";
  // Si se está viendo un estante concreto, el libro nuevo va a ese estante.
  if (estado.estante !== "todos") formAnadir.elements.status.value = estado.estante;
  dialogoAnadir.showModal();
  $("#busqueda-texto").focus();
}
$("#boton-anadir").addEventListener("click", abrirAnadir);

function mostrarPasoBusqueda() {
  $("#busqueda").hidden = false;
  formAnadir.hidden = true;
}

function mostrarPasoFormulario(datos = {}) {
  datosOpenLibrary = { isbn: datos.isbn || null, cover_url: datos.cover_url || null };
  const e = formAnadir.elements;
  e.title.value = datos.title || "";
  e.authors.value = (datos.authors || []).join(", ");
  e.published_year.value = datos.published_year || "";
  e.pages.value = datos.pages || "";
  for (const campo of $$(".entrada", formAnadir)) marcarCampo(campo, "");
  $(".aviso", formAnadir).textContent = "";

  const vista = $("#anadir-portada");
  vista.replaceChildren(crearPortada({ title: datos.title || "Sin título", cover_url: datos.cover_url }));

  $("#busqueda").hidden = true;
  formAnadir.hidden = false;
  (datos.title ? $('input[name="status"]:checked', formAnadir) : e.title).focus();
}

// Actualiza la portada de muestra mientras se escribe el título a mano.
formAnadir.elements.title.addEventListener("input", (evento) => {
  if (datosOpenLibrary.cover_url) return;
  $("#anadir-portada").replaceChildren(crearTela(evento.target.value || "Sin título"));
});

$("#boton-a-mano").addEventListener("click", () => {
  mostrarPasoFormulario({ title: $("#busqueda-texto").value.trim() });
  formAnadir.elements.title.focus();
});
$("#boton-volver-busqueda").addEventListener("click", () => {
  mostrarPasoBusqueda();
  $("#busqueda-texto").focus();
});

// Búsqueda en Open Library ------------------------------------------------------------------
// Open Library es un catálogo público y gratuito. La petición la hace el
// navegador directamente (no pasa por nuestro servidor). AbortController
// cancela la búsqueda anterior si se sigue escribiendo.

let esperaOpenLibrary;
let busquedaEnCurso;

$("#busqueda-texto").addEventListener("input", (evento) => {
  clearTimeout(esperaOpenLibrary);
  const texto = evento.target.value.trim();
  if (texto.length < 3) {
    $("#busqueda-resultados").replaceChildren();
    $("#busqueda-estado").textContent = "Escribe al menos tres letras.";
    return;
  }
  esperaOpenLibrary = setTimeout(() => buscarEnOpenLibrary(texto), 350);
});
// Enter en el buscador no debe enviar nada.
$("#busqueda-texto").addEventListener("keydown", (evento) => {
  if (evento.key === "Enter") evento.preventDefault();
  if (evento.key === "ArrowDown") $(".resultado")?.focus();
});

async function buscarEnOpenLibrary(texto) {
  busquedaEnCurso?.abort();
  busquedaEnCurso = new AbortController();
  const estadoBusqueda = $("#busqueda-estado");
  estadoBusqueda.textContent = "Buscando…";

  const url = new URL("https://openlibrary.org/search.json");
  url.searchParams.set("q", texto);
  url.searchParams.set("limit", "8");
  url.searchParams.set("lang", "es");
  url.searchParams.set("fields", "key,title,author_name,first_publish_year,number_of_pages_median,cover_i,isbn");

  try {
    const respuesta = await fetch(url, { signal: busquedaEnCurso.signal });
    if (!respuesta.ok) throw new Error();
    const datos = await respuesta.json();
    pintarResultados(datos.docs || []);
  } catch (error) {
    if (error.name === "AbortError") return;
    estadoBusqueda.textContent = "Open Library no responde ahora mismo. Puedes escribir el libro a mano.";
  }
}

function pintarResultados(docs) {
  const lista = $("#busqueda-resultados");
  $("#busqueda-estado").textContent = docs.length
    ? `${plural(docs.length, "resultado", "resultados")}. Elige uno para añadirlo.`
    : "No aparece nada. Prueba con otras palabras o escríbelo a mano.";

  lista.replaceChildren(...docs.map((doc) => {
    const libro = {
      title: doc.title || "",
      authors: (doc.author_name || []).slice(0, 3),
      published_year: doc.first_publish_year || null,
      pages: doc.number_of_pages_median || null,
      isbn: (doc.isbn || [])[0] || null,
      cover_url: doc.cover_i ? `https://covers.openlibrary.org/b/id/${encodeURIComponent(doc.cover_i)}-M.jpg` : null,
    };
    const li = document.createElement("li");
    const boton = document.createElement("button");
    boton.type = "button";
    boton.className = "resultado";

    const portada = document.createElement("span");
    portada.className = "libro__portada";
    portada.append(crearPortada(libro));

    const textos = document.createElement("span");
    const titulo = document.createElement("span");
    titulo.className = "resultado__titulo";
    titulo.textContent = libro.title;
    const autor = document.createElement("span");
    autor.className = "resultado__autor";
    autor.textContent = [libro.authors.join(", "), libro.published_year].filter(Boolean).join(" · ");
    textos.append(titulo, autor);

    boton.append(portada, textos);
    boton.addEventListener("click", () => mostrarPasoFormulario(libro));
    // Flechas arriba/abajo para moverse por los resultados.
    boton.addEventListener("keydown", (evento) => {
      if (evento.key === "ArrowDown") li.nextElementSibling?.querySelector("button")?.focus();
      if (evento.key === "ArrowUp") (li.previousElementSibling?.querySelector("button") || $("#busqueda-texto")).focus();
    });
    li.append(boton);
    return li;
  }));
}

formAnadir.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const e = formAnadir.elements;
  const aviso = $(".aviso", formAnadir);
  aviso.textContent = "";

  // Comprobaciones antes de enviar.
  const autores = separar(e.authors.value);
  let primeroMal = null;
  const comprobar = (campo, mal, mensaje) => {
    marcarCampo(campo, mal ? mensaje : "");
    if (mal && !primeroMal) primeroMal = campo;
  };
  comprobar(e.title, !e.title.value.trim(), "Escribe el título.");
  comprobar(e.authors, autores.length === 0, "Escribe al menos un autor.");
  comprobar(e.published_year, e.published_year.value && !/^\d{1,4}$/.test(e.published_year.value), "Solo números, por ejemplo 1967.");
  comprobar(e.pages, e.pages.value && !/^[1-9]\d{0,4}$/.test(e.pages.value), "Solo números.");
  if (primeroMal) return primeroMal.focus();

  const datos = {
    title: e.title.value.trim(),
    authors: autores,
    tags: separar(e.tags.value),
    status: e.status.value,
  };
  if (e.published_year.value) datos.published_year = Number(e.published_year.value);
  if (e.pages.value) datos.pages = Number(e.pages.value);
  if (datosOpenLibrary.isbn) datos.isbn = datosOpenLibrary.isbn.slice(0, 20);
  if (datosOpenLibrary.cover_url) datos.cover_url = datosOpenLibrary.cover_url;

  const boton = $('[type="submit"]', formAnadir);
  boton.disabled = true;
  try {
    const nueva = await libros.crear(datos);
    estado.entradas.unshift(nueva);
    dialogoAnadir.close();
    if (estado.estante !== "todos" && estado.estante !== nueva.status) cambiarEstante(nueva.status);
    pintarTodo();
    avisar(`«${nueva.title}» está en tu biblioteca.`);
    resaltar(nueva.book_id);
  } catch (error) {
    tratarError(error, aviso);
  } finally {
    boton.disabled = false;
  }
});


// 5. Ficha del libro ------------------------------------------------------------------------

const dialogoFicha = $("#dialogo-ficha");
const formFicha = $("#form-ficha");
let fichaAbierta = null;   // la entrada que se está editando

function abrirFicha(id) {
  const entrada = estado.entradas.find((e) => e.book_id === id);
  if (!entrada) return;
  fichaAbierta = entrada;
  const e = formFicha.elements;

  $("#ficha-anadido").textContent = `En tu biblioteca desde ${fechaLarga(entrada.added_at)}`;
  $("#ficha-portada").replaceChildren(crearPortada(entrada));
  $("#ficha-titulo").textContent = entrada.title;
  $("#ficha-autor").textContent = entrada.authors || "";
  $("#ficha-detalles").textContent = [
    entrada.published_year,
    entrada.pages && `${entrada.pages.toLocaleString("es-ES")} páginas`,
  ].filter(Boolean).join(" · ");

  e.status.value = entrada.status;
  e.rating.value = entrada.rating ? String(entrada.rating) : "";
  e.started_at.value = entrada.started_at || "";
  e.finished_at.value = entrada.finished_at || "";
  e.tags.value = separar(entrada.tags).join(", ");
  e.review.value = entrada.review || "";
  marcarCampo(e.finished_at, "");
  $(".aviso", formFicha).textContent = "";
  $("#quitar-confirmar").hidden = true;
  $("#boton-quitar").hidden = false;
  pintarSelectorNota();

  dialogoFicha.showModal();
}

// Selector de nota: pinta las pestañas hasta la nota elegida, o hasta la
// que está bajo el ratón para previsualizar.
const TEXTOS_NOTA = ["", "No es para mí", "Tiene algo", "Bien", "Muy bueno", "Imprescindible"];
const marcasNota = $$('.selector-nota label:not(.selector-nota__sin)');

function pintarSelectorNota(previa) {
  const elegida = Number(formFicha.elements.rating.value || 0);
  const mostrada = previa ?? elegida;
  marcasNota.forEach((marca, i) => {
    marca.classList.toggle("es-llena", i < mostrada);
    marca.classList.toggle("es-elegida", i + 1 === elegida);
  });
  $("#nota-texto").textContent = TEXTOS_NOTA[mostrada];
}
for (const [i, marca] of marcasNota.entries()) {
  marca.addEventListener("mouseenter", () => pintarSelectorNota(i + 1));
  marca.addEventListener("mouseleave", () => pintarSelectorNota());
}
$$('input[name="rating"]', formFicha).forEach((radio) => radio.addEventListener("change", () => pintarSelectorNota()));

// Al marcar "Leído", si no hay fecha de fin, se propone hoy.
$$('input[name="status"]', formFicha).forEach((radio) => radio.addEventListener("change", () => {
  const e = formFicha.elements;
  const hoy = hoyISO();
  if (e.status.value !== "quiero_leer" && !e.started_at.value) e.started_at.value = hoy;
  if (e.status.value === "leido" && !e.finished_at.value) e.finished_at.value = hoy;
}));

formFicha.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const e = formFicha.elements;
  const aviso = $(".aviso", formFicha);
  aviso.textContent = "";

  if (e.started_at.value && e.finished_at.value && e.finished_at.value < e.started_at.value) {
    marcarCampo(e.finished_at, "No puede ser anterior a la fecha de inicio.");
    return e.finished_at.focus();
  }
  marcarCampo(e.finished_at, "");

  // Solo se envía lo que ha cambiado.
  const antes = fichaAbierta;
  const cambios = {};
  if (e.status.value !== antes.status) cambios.status = e.status.value;
  const nota = e.rating.value ? Number(e.rating.value) : null;
  if (nota !== antes.rating) cambios.rating = nota;
  if ((e.started_at.value || null) !== antes.started_at) cambios.started_at = e.started_at.value || null;
  if ((e.finished_at.value || null) !== antes.finished_at) cambios.finished_at = e.finished_at.value || null;
  const etiquetas = separar(e.tags.value);
  if (etiquetas.join(",") !== separar(antes.tags).join(",")) cambios.tags = etiquetas;
  const resena = e.review.value.trim();
  const resenaCambia = resena !== (antes.review || "");

  const boton = $('[type="submit"]', formFicha);
  boton.disabled = true;
  try {
    let actual = antes;
    if (Object.keys(cambios).length) actual = await libros.cambiar(antes.book_id, cambios);
    if (resenaCambia) actual = await libros.guardarResena(antes.book_id, resena);
    reemplazarEntrada(actual);
    dialogoFicha.close();
    pintarTodo();
    if (actual !== antes) avisar("Guardado.");
    resaltar(actual.book_id);
  } catch (error) {
    tratarError(error, aviso);
  } finally {
    boton.disabled = false;
  }
});

function reemplazarEntrada(nueva) {
  const i = estado.entradas.findIndex((e) => e.book_id === nueva.book_id);
  if (i >= 0) estado.entradas[i] = nueva;
}

// Quitar: primero se pide confirmación dentro de la propia ficha.
$("#boton-quitar").addEventListener("click", () => {
  $("#boton-quitar").hidden = true;
  $("#quitar-confirmar").hidden = false;
  $("#boton-quitar-no").focus();
});
$("#boton-quitar-no").addEventListener("click", () => {
  $("#quitar-confirmar").hidden = true;
  $("#boton-quitar").hidden = false;
  $("#boton-quitar").focus();
});
$("#boton-quitar-si").addEventListener("click", async () => {
  const quitado = fichaAbierta;
  try {
    await libros.borrar(quitado.book_id);
    estado.entradas = estado.entradas.filter((e) => e.book_id !== quitado.book_id);
    dialogoFicha.close();
    pintarTodo();
    avisar(`«${quitado.title}» ya no está en tu biblioteca.`);
  } catch (error) {
    tratarError(error, $(".aviso", formFicha));
  }
});

// Tras guardar, la fila del libro recibe el foco para no perder el sitio.
function resaltar(id) {
  const fila = $(`.libro[data-id="${CSS.escape(String(id))}"]`);
  if (!fila) return;
  fila.scrollIntoView({ block: "nearest", behavior: "smooth" });
  $(".libro__abrir", fila).focus({ preventScroll: true });
}


// 6. Cuenta -----------------------------------------------------------------------------------

const botonMenu = $("#menu-cuenta-boton");
const listaMenu = $("#menu-cuenta-lista");

function abrirMenu(abrir) {
  botonMenu.setAttribute("aria-expanded", String(abrir));
  listaMenu.hidden = !abrir;
}
botonMenu.addEventListener("click", () => abrirMenu(listaMenu.hidden));
document.addEventListener("click", (evento) => {
  if (!evento.target.closest(".menu-cuenta")) abrirMenu(false);
});
document.addEventListener("keydown", (evento) => {
  if (evento.key === "Escape" && !listaMenu.hidden) {
    abrirMenu(false);
    botonMenu.focus();
  }
});

$("#boton-salir").addEventListener("click", async () => {
  try {
    await cuenta.salir();
  } finally {
    location.assign("/");
  }
});

const dialogoBorrar = $("#dialogo-borrar");
const formBorrar = $("#form-borrar");
$("#boton-borrar-cuenta").addEventListener("click", () => {
  abrirMenu(false);
  formBorrar.reset();
  $("#boton-borrar-si").disabled = true;
  marcarCampo($("#borrar-clave"), "");
  $(".aviso", formBorrar).textContent = "";
  dialogoBorrar.showModal();
  $("#borrar-clave").focus();
});
// El botón solo se activa cuando hay algo escrito en la contraseña.
$("#borrar-clave").addEventListener("input", (evento) => {
  $("#boton-borrar-si").disabled = evento.target.value === "";
});
formBorrar.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const campo = $("#borrar-clave");
  if (!campo.value) return;
  $("#boton-borrar-si").disabled = true;
  try {
    await cuenta.borrar(campo.value);
    location.assign("/");
  } catch (error) {
    // 403 = la contraseña no coincide (la sesión sigue abierta).
    if (error.estado === 403) {
      marcarCampo(campo, "La contraseña no es correcta.");
      campo.select();
    } else {
      tratarError(error, $(".aviso", formBorrar));
    }
    $("#boton-borrar-si").disabled = false;
  }
});


// 7. Utilidades ---------------------------------------------------------------------------------

// "a, b , ,c" -> ["a", "b", "c"]
function separar(texto) {
  return (texto || "").split(",").map((t) => t.trim()).filter(Boolean);
}

// Quita tildes y mayúsculas para buscar: "García" encuentra "garcia".
function normalizar(texto) {
  return texto.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase().trim();
}

// plural(1, "libro", "libros") -> "1 libro"; plural(3, ...) -> "3 libros"
function plural(n, uno, varios) {
  return `${n.toLocaleString("es-ES")} ${n === 1 ? uno : varios}`;
}

// ["a", "b", "c"] -> "a, b y c"
function unirFrases(frases) {
  if (frases.length <= 1) return frases.join("");
  return `${frases.slice(0, -1).join(", ")} y ${frases.at(-1)}`;
}

function marcarCampo(campo, mensaje) {
  const caja = document.getElementById(`${campo.id}-error`);
  campo.setAttribute("aria-invalid", mensaje ? "true" : "false");
  if (caja) caja.textContent = mensaje || "";
}

// Las fechas llegan como "2026-03-14". Se leen como fecha local (no UTC)
// para que no salga el día anterior por la diferencia horaria.
function leerFecha(iso) {
  const [a, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(a, m - 1, d);
}
function hoyISO() {
  const hoy = new Date();
  return `${hoy.getFullYear()}-${String(hoy.getMonth() + 1).padStart(2, "0")}-${String(hoy.getDate()).padStart(2, "0")}`;
}

const formatoLargo = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "long", year: "numeric" });
const formatoMes = new Intl.DateTimeFormat("es-ES", { month: "long", year: "numeric" });
const formatoCorto = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "long" });

function fechaLarga(iso) {
  return iso ? `el ${formatoLargo.format(leerFecha(iso))}` : "";
}

// Texto bajo el estado de cada fila, según en qué estante está.
function textoFecha(e) {
  if (e.status === "leyendo" && e.started_at) {
    const inicio = leerFecha(e.started_at);
    const mismoAnio = inicio.getFullYear() === new Date().getFullYear();
    const cuando = mismoAnio ? formatoCorto.format(inicio) : formatoLargo.format(inicio);
    if (e.started_at === hoyISO()) return "Empezado hoy";
    return `Desde el ${cuando}`;
  }
  if (e.status === "leido" && e.finished_at) return `En ${formatoMes.format(leerFecha(e.finished_at))}`;
  if (e.status === "quiero_leer" && e.added_at) return `Apuntado el ${formatoCorto.format(leerFecha(e.added_at))}`;
  return "";
}

// Aviso flotante que desaparece solo.
let esperaAviso;
function avisar(texto) {
  const nota = $("#nota-flotante");
  nota.textContent = texto;
  nota.classList.add("es-visible");
  clearTimeout(esperaAviso);
  esperaAviso = setTimeout(() => nota.classList.remove("es-visible"), 3200);
}


arrancar();
