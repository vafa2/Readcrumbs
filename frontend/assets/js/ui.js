// ============================================================================
// Readcrumbs · piezas de interfaz que usan todas las páginas
// ----------------------------------------------------------------------------
// Aquí están las funciones que "fabrican" elementos de la página: una
// portada, unas migas de nota, un avatar... y unos cuantos formateadores
// (números, fechas) en el idioma de la app (ver i18n.js).
//
// Regla de seguridad de todo el proyecto: el texto que viene del servidor
// (títulos, reseñas, nombres) se mete SIEMPRE con textContent, nunca con
// innerHTML. Así, si alguien escribe "<script>" en una reseña, se ve como
// texto y no se ejecuta.
// ============================================================================

import { LOCALE, enIngles, t } from "./i18n.js";

export const $ = (selector, dentro = document) => dentro.querySelector(selector);
export const $$ = (selector, dentro = document) => [...dentro.querySelectorAll(selector)];

// h("a", { class: "boton", href: "/" }, "Hola") crea <a class="boton" href="/">Hola</a>.
// Opciones especiales:
//   on:   { click: funcion }           → addEventListener
//   vars: { "--t": "10px" }            → variables CSS (style.setProperty)
//   data: { id: 3 }                    → data-id="3"
// Los hijos pueden ser elementos, textos, números o listas (se aplanan).
// Los null/undefined/false se ignoran: así se puede escribir `cond && h(...)`.
export function h(etiqueta, opciones = {}, ...hijos) {
  const el = document.createElement(etiqueta);
  for (const [clave, valor] of Object.entries(opciones || {})) {
    if (valor === undefined || valor === null || valor === false) continue;
    if (clave === "on") for (const [evento, fn] of Object.entries(valor)) el.addEventListener(evento, fn);
    else if (clave === "vars") for (const [variable, v] of Object.entries(valor)) el.style.setProperty(variable, v);
    else if (clave === "data") for (const [k, v] of Object.entries(valor)) el.dataset[k] = v;
    else if (clave === "class") el.className = valor;
    else if (clave === "text") el.textContent = valor;
    else if (valor === true) el.setAttribute(clave, "");
    else el.setAttribute(clave, valor);
  }
  meter(el, hijos);
  return el;
}

function meter(el, hijos) {
  for (const hijo of hijos.flat(Infinity)) {
    if (hijo === null || hijo === undefined || hijo === false) continue;
    el.append(hijo instanceof Node ? hijo : String(hijo));
  }
}

// Un SVG de icono a partir de su "path" (los dibujos de los iconos están en ICONOS).
const SVG = "http://www.w3.org/2000/svg";
export function icono(nombre, clase = "icono") {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", clase);
  for (const d of ICONOS[nombre] || []) {
    const path = document.createElementNS(SVG, "path");
    path.setAttribute("d", d);
    svg.append(path);
  }
  return svg;
}

// Iconos de trazo (estilo línea, 24×24). Cada uno es una lista de trazos.
const ICONOS = {
  inicio: ["M4 10.5 12 4l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1z"],
  parati: ["M12 3.5l1.9 4.6 4.6 1.9-4.6 1.9L12 16.5l-1.9-4.6L5.5 10l4.6-1.9z", "M18.5 15.5l.8 1.9 1.9.8-1.9.8-.8 1.9-.8-1.9-1.9-.8 1.9-.8z"],
  amigos: ["M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z", "M2.5 20c.6-3.6 3.2-5.5 6.5-5.5s5.9 1.9 6.5 5.5", "M16 4.4a3.3 3.3 0 0 1 0 6.3", "M18.4 14.7c1.7.8 2.8 2.5 3.1 5.3"],
  biblioteca: ["M4.5 4h3v16h-3z", "M9.5 4h3v16h-3z", "M14.6 5.2l2.9-.8 3.9 14.8-2.9.8z"],
  diario: ["M6 3.5h11a1.5 1.5 0 0 1 1.5 1.5v14.5H7a1.5 1.5 0 0 1-1.5-1.5V4A.5.5 0 0 1 6 3.5z", "M5.5 18a1.5 1.5 0 0 1 1.5-1.5h11.5", "M9.5 8h5"],
  mas: ["M12 5v14", "M5 12h14"],
  buscar: ["M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13z", "M15.5 15.5 20 20"],
  escanear: ["M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8", "M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8", "M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16", "M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16", "M8 8v8", "M11 8v8", "M14 8v8", "M17 8v8"],
  cerrar: ["M6 6l12 12", "M18 6 6 18"],
  atras: ["M15 5l-7 7 7 7"],
  abajo: ["M6 9l6 6 6-6"],
  corazon: ["M12 20s-7.5-4.6-7.5-10A4.3 4.3 0 0 1 12 7.6 4.3 4.3 0 0 1 19.5 10c0 5.4-7.5 10-7.5 10z"],
  lapiz: ["M4 20h4L19 9l-4-4L4 16z", "M13.5 6.5l4 4"],
  comillas: ["M7 7h4v4c0 3-1.5 5-4 6", "M14 7h4v4c0 3-1.5 5-4 6"],
  libro: ["M5 4.5h10a2 2 0 0 1 2 2V20H7a2 2 0 0 1-2-2z", "M17 6.5h2V20h-2"],
  puntos: ["M5 12h.01", "M12 12h.01", "M19 12h.01"],
  sol: ["M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z", "M12 2.5v2", "M12 19.5v2", "M4.2 4.2l1.4 1.4", "M18.4 18.4l1.4 1.4", "M2.5 12h2", "M19.5 12h2", "M4.2 19.8l1.4-1.4", "M18.4 5.6l1.4-1.4"],
  luna: ["M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"],
  salir: ["M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4", "M10 16l4-4-4-4", "M14 12H4"],
  descargar: ["M12 4v11", "M7.5 10.5 12 15l4.5-4.5", "M5 20h14"],
  ajustes: ["M4 7h9", "M17 7h3", "M4 17h3", "M11 17h9", "M15 9a2 2 0 1 0 0-4 2 2 0 0 0 0 4z", "M9 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4z"],
  ordenador: ["M4 5.5h16a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1z", "M9 20h6", "M12 16.5V20"],
  candado: ["M6.5 11h11a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-11a1 1 0 0 1-1-1v-7a1 1 0 0 1 1-1z", "M8.5 11V8a3.5 3.5 0 0 1 7 0v3"],
  globo: ["M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z", "M3 12h18", "M12 3c2.5 2.5 3.8 5.5 3.8 9s-1.3 6.5-3.8 9c-2.5-2.5-3.8-5.5-3.8-9S9.5 5.5 12 3z"],
  persona: ["M12 11.5a4 4 0 1 0 0-8 4 4 0 0 0 0 8z", "M4.5 20.5c1-3.8 3.9-6 7.5-6s6.5 2.2 7.5 6"],
  contraste: ["M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z", "M12 3v18a9 9 0 0 0 0-18z"],
  ojo: ["M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z", "M12 14.8a2.8 2.8 0 1 0 0-5.6 2.8 2.8 0 0 0 0 5.6z"],
};


// ---------------------------------------------------------------------------
// Formatos (español o inglés)
// ---------------------------------------------------------------------------
// useGrouping "always": que 5401 salga "5.401" (en español, por defecto, los
// números de 4 cifras no llevan punto). En inglés sale "5,401".
const formatoNumero = new Intl.NumberFormat(LOCALE, { useGrouping: "always" });
// ¿Se está viendo con el formato del móvil? Es la misma condición que el
// @media "solo móvil" de los CSS: táctil y estrecho, o cualquier ventana
// de 600 px o menos (ver el comentario del principio de app.css).
export const esMovil = () => matchMedia("(max-width: 600px), (pointer: coarse) and (max-width: 700px)").matches;

export const numero = (n) => formatoNumero.format(n ?? 0);

// 4.5 → "4,5"; 4 → "4,0" (las notas siempre con un decimal, como en las maquetas).
// En inglés el decimal va con punto: "4.5".
export const nota = (n) => (n === null || n === undefined ? "–" : enIngles ? Number(n).toFixed(1) : Number(n).toFixed(1).replace(".", ","));

// plural(3, "libro", "libros") → "3 libros" (o "3 books": se traducen los dos).
export const plural = (n, uno, varios) => `${numero(n)} ${n === 1 ? t(uno) : t(varios)}`;

// Las fechas llegan del servidor como texto "2026-12-15". new Date("2026-12-15")
// la interpretaría en UTC y a veces saldría el día anterior; por eso la
// partimos a mano y creamos la fecha en la hora local.
export function leerFecha(iso) {
  if (!iso) return null;
  const [a, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(a, m - 1, d);
}

export function hoyISO() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export const MESES = enIngles
  ? ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
  : ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
export const DIAS = enIngles
  ? ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
  : ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];
export const DIAS_CORTOS = enIngles ? ["M", "T", "W", "T", "F", "S", "S"] : ["L", "M", "X", "J", "V", "S", "D"];   // empezando en lunes

// "15 de diciembre de 2026" / "15 December 2026".
export const fechaLarga = (iso) => {
  const d = leerFecha(iso);
  if (!d) return "";
  return enIngles ? `${d.getDate()} ${MESES[d.getMonth()]} ${d.getFullYear()}` : `${d.getDate()} de ${MESES[d.getMonth()]} de ${d.getFullYear()}`;
};
// "15 de diciembre" / "15 December".
export const diaYMes = (d) => (enIngles ? `${d.getDate()} ${MESES[d.getMonth()]}` : `${d.getDate()} de ${MESES[d.getMonth()]}`);
export const mesYAnio = (iso) => {
  const d = leerFecha(iso);
  return d ? `${MESES[d.getMonth()][0].toUpperCase()}${MESES[d.getMonth()].slice(1)} ${d.getFullYear()}` : "";
};
export const capitalizar = (texto) => texto ? texto[0].toUpperCase() + texto.slice(1) : texto;

// "hace 5 min", "hace 3 h", "ayer", "hace 4 días", "12 de marzo".
export function hace(fechaHora) {
  const segundos = (Date.now() - new Date(fechaHora).getTime()) / 1000;
  if (segundos < 60) return t("ahora");
  if (segundos < 3600) return t("hace {n} min", { n: Math.floor(segundos / 60) });
  if (segundos < 86400) return t("hace {n} h", { n: Math.floor(segundos / 3600) });
  const dias = Math.floor(segundos / 86400);
  if (dias === 1) return t("ayer");
  if (dias < 7) return t("hace {n} días", { n: dias });
  return diaYMes(new Date(fechaHora));
}


// ---------------------------------------------------------------------------
// Estados de lectura
// ---------------------------------------------------------------------------
export const ESTADOS = {
  quiero_leer: { nombre: t("Quiero leer"), plural: t("Quiero leer"), clase: "quiero" },
  leyendo:     { nombre: t("Leyendo"), plural: t("Leyendo"), clase: "leyendo" },
  leido:       { nombre: t("Leído"), plural: t("Leídos"), clase: "leido" },
  abandonado:  { nombre: t("Abandonado"), plural: t("Abandonados"), clase: "abandonado" },
};

export function migaEstado(estado, tamano) {
  return h("span", { class: `miga miga--${ESTADOS[estado]?.clase || "quiero"}`, vars: tamano ? { "--t": tamano } : null, "aria-hidden": "true" });
}


// ---------------------------------------------------------------------------
// Migas de nota: 5 migas llenas, medias o vacías
// ---------------------------------------------------------------------------
export function migas(valor, { tamano, vacia } = {}) {
  const contenedor = h("span", {
    class: "migas",
    role: "img",
    "aria-label": valor ? t("{nota} de 5", { nota: nota(valor) }) : t("Sin nota"),
    vars: { ...(tamano ? { "--t": tamano } : {}), ...(vacia ? { "--v": vacia } : {}) },
  });
  for (let i = 1; i <= 5; i++) {
    let clase = "miga";
    if (!valor || valor < i - 0.5) clase += " miga--vacia";
    else if (valor < i) clase += " miga--media";
    contenedor.append(h("span", { class: clase }));
  }
  return contenedor;
}


// ---------------------------------------------------------------------------
// Portadas
// ---------------------------------------------------------------------------
// Colores para las portadas dibujadas: [fondo, texto, adorno]. Salen de las
// maquetas; los fondos claros llevan texto oscuro.
const PALETA_PORTADAS = [
  ["#6b5566", "#fff", "rgba(255,255,255,.28)"],
  ["#2e3b44", "#fff", "#d4955a"],
  ["#c27a3e", "#fff", "rgba(255,255,255,.3)"],
  ["#e3b25c", "#2b2b25", "rgba(150,80,30,.45)"],
  ["#3e5a47", "#fff", "rgba(255,255,255,.3)"],
  ["#e8b8a0", "#3a2a24", "rgba(120,70,50,.35)"],
  ["#4d6472", "#fff", "rgba(255,255,255,.3)"],
  ["#7b2d2d", "#fff", "rgba(255,255,255,.3)"],
  ["#b4472f", "#fff", "rgba(255,255,255,.28)"],
  ["#dfe6d8", "#2b3a30", "rgba(60,90,70,.35)"],
  ["#efe7d8", "#2b2b25", "rgba(170,110,60,.5)"],
  ["#c9d5df", "#22303a", "rgba(60,80,100,.35)"],
  ["#5a7149", "#fff", "rgba(255,255,255,.3)"],
  ["#a8845a", "#fff", "rgba(255,255,255,.3)"],
  ["#20302a", "#fff", "#d4955a"],
];
const ADORNOS = ["sol", "luna", "renglones", "marco", "franja", "anillo"];

// Un número a partir de un texto: siempre el mismo para el mismo texto.
export function hash(texto) {
  let n = 0;
  for (const letra of String(texto)) n = (n * 31 + letra.codePointAt(0)) >>> 0;
  return n;
}

// Devuelve <span class="portada">. `libro` necesita title y, si los hay,
// authors y cover_url. Si la imagen no carga, se dibuja la portada.
// Las imágenes vienen de nuestro servidor (/portadas/123-M.jpg), que las
// tiene guardadas: ver backend/app/covers.py.
// `cargar`: "lazy" (por defecto) espera a que la portada esté cerca de
// la pantalla para pedirla; "eager" la pide ya. Para listas que ya se
// han precargado (ver precargarPortadas) usamos "eager".
export function portada(libro, { clase = "", cargar = "lazy" } = {}) {
  const caja = h("span", { class: `portada ${clase}`.trim() });
  if (libro.cover_url) {
    const img = h("img", { src: libro.cover_url, alt: "", loading: cargar, decoding: "async" });
    img.addEventListener("error", () => dibujarPortada(caja, libro), { once: true });
    caja.classList.add("portada--imagen");
    caja.append(img);
  } else {
    dibujarPortada(caja, libro);
  }
  return caja;
}

// Descarga las portadas ANTES de pintar una lista, para que la lista
// salga entera de golpe, ya con sus portadas, en vez de ir rellenando
// huecos. img.decode() espera a que la imagen esté descargada y lista
// para pintarse; luego, el <img> que crea portada() con la misma
// dirección la saca de la memoria del navegador al instante.
// Espera como mucho `maxMs`: si una portada tarda más, la lista se pinta
// igual y esa portada aparece en cuanto llegue.
const precargadas = new Map();      // dirección → promesa (cada portada se precarga una vez)
export function precargarPortadas(direcciones, maxMs = 1500) {
  const promesas = [...new Set(direcciones.filter(Boolean))].map((src) => {
    if (!precargadas.has(src)) {
      const img = new Image();
      img.src = src;
      precargadas.set(src, img.decode().catch(() => {}));
    }
    return precargadas.get(src);
  });
  return Promise.race([Promise.all(promesas), new Promise((listo) => setTimeout(listo, maxMs))]);
}

function dibujarPortada(caja, libro) {
  const n = hash(libro.title || "");
  const [fondo, texto, adorno] = PALETA_PORTADAS[n % PALETA_PORTADAS.length];
  caja.replaceChildren(
    h("span", { class: `portada__adorno adorno--${ADORNOS[(n >> 4) % ADORNOS.length]}` }),
    h("span", { class: "portada__titulo", text: libro.title || "" }),
    h("span", { class: "portada__autor", text: (libro.authors || "").split(",")[0] }),
  );
  caja.style.setProperty("--p-fondo", fondo);
  caja.style.setProperty("--p-texto", texto);
  caja.style.setProperty("--p-adorno", adorno);
  caja.classList.remove("portada--imagen");
  caja.classList.add("portada--dibujada");
}


// ---------------------------------------------------------------------------
// Avatares
// ---------------------------------------------------------------------------
export function avatar(persona, tamano) {
  const nombre = persona?.display_name || persona?.username || "?";
  return h("span", {
    class: `avatar avatar--${(hash(persona?.username || nombre) % 7) + 1}`,
    vars: tamano ? { "--a": tamano } : null,
    "aria-hidden": "true",
    text: nombre.trim()[0]?.toUpperCase() || "?",
  });
}


// ---------------------------------------------------------------------------
// Texto con **negritas** (sin innerHTML)
// ---------------------------------------------------------------------------
// "Te gustaron **Kokoro** y **Nada**" → Te gustaron <b>Kokoro</b> y <b>Nada</b>.
// Partimos el texto por los ** y alternamos texto normal y <b>.
export function conNegritas(texto) {
  return String(texto).split("**").map((trozo, i) => (i % 2 ? h("b", { text: trozo }) : trozo));
}


// ---------------------------------------------------------------------------
// Avisos y estados vacíos
// ---------------------------------------------------------------------------
let temporizadorAviso;
export function avisar(texto) {
  let caja = $(".nota-flotante");
  if (!caja) {
    // role="status": los lectores de pantalla leen el aviso sin mover el foco.
    caja = h("div", { class: "nota-flotante", role: "status", "aria-live": "polite" });
    document.body.append(caja);
  }
  caja.textContent = texto;
  caja.classList.add("visible");
  clearTimeout(temporizadorAviso);
  temporizadorAviso = setTimeout(() => caja.classList.remove("visible"), 3200);
}

// Los botones van en su propia fila, separados del texto.
export function vacio(texto, ...extra) {
  const acciones = extra.filter(Boolean);
  return h("div", { class: "vacio" },
    h("p", {}, conNegritas(texto)),
    acciones.length ? h("div", { class: "vacio__acciones" }, acciones) : null,
  );
}

// Muestra un error de la API en un aviso; si es 401 (sesión caducada), a entrar.
export function tratarError(error) {
  if (error?.estado === 401) {
    location.assign(`/entrar?volver=${encodeURIComponent(location.pathname)}`);
    return;
  }
  console.error(error);
  avisar(error?.message || t("Algo ha fallado. Inténtalo otra vez."));
}

// Lanza un evento para que las demás partes de la página se enteren de
// que algo ha cambiado (un libro, el diario...) y se repinten.
export function anunciarCambio(tipo, detalle) {
  document.dispatchEvent(new CustomEvent("readcrumbs:cambio", { detail: { tipo, ...detalle } }));
}
