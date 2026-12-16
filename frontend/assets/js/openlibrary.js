// ============================================================================
// Readcrumbs · búsquedas en Open Library
// ----------------------------------------------------------------------------
// Open Library (openlibrary.org) es un catálogo abierto y gratuito de
// libros. Lo consulta TU navegador directamente (no nuestro servidor): por
// eso la Content-Security-Policy permite conectar con openlibrary.org.
// Las portadas, en cambio, las sirve nuestro servidor desde /portadas/
// (las guarda la primera vez que alguien las ve: ver backend/app/covers.py).
//
// Todas las funciones devuelven libros con la misma forma que usa nuestra
// API: { title, authors, published_year, pages, isbn, cover_url, ol_key, genre }.
// ============================================================================

import { catalogo } from "./api.js";
import { idioma } from "./i18n.js";

// "editions..." nos da la mejor edición de cada obra en el idioma que
// pidamos (lang=es o lang=en): de ahí sacamos el título en ese idioma.
const CAMPOS = "key,title,author_name,first_publish_year,number_of_pages_median,cover_i,isbn,subject,"
  + "editions,editions.title,editions.language,editions.cover_i";

async function pedirDocs(parametros, signal) {
  const url = new URL("https://openlibrary.org/search.json");
  for (const [clave, valor] of Object.entries(parametros)) url.searchParams.set(clave, valor);
  url.searchParams.set("fields", CAMPOS);
  const respuesta = await fetch(url, { signal });
  if (!respuesta.ok) throw new Error("Open Library no responde");
  const datos = await respuesta.json();
  return datos.docs || [];
}

// Hacemos la misma búsqueda en español y en inglés, a la vez: Open Library
// guarda cada libro como una "obra" con ediciones en muchos idiomas, y así
// sabemos su título en los dos (igual que hace el servidor en Inicio y
// Para ti, ver clean_works en backend/app/openlibrary.py). Si un libro no
// tiene edición ni en español ni en inglés, no sale: su título estaría en
// francés, en alemán... Tampoco salen los estuches de varios libros.
async function buscarDocs(parametros, signal) {
  const [es, en] = await Promise.all([
    pedirDocs({ ...parametros, lang: "es" }, signal),
    pedirDocs({ ...parametros, lang: "en" }, signal).catch(() => null),
  ]);
  const enIngles = new Map((en || []).map((d) => [d.key, d]));
  const vistos = new Set();
  const libros = [];
  for (const doc of es) {
    if (!doc.title || esEstuche(doc.title)) continue;
    const espanol = tituloDeEdicion(doc, "spa");
    const ingles = tituloDeEdicion(enIngles.get(doc.key), "eng", doc.title);
    // Sin la búsqueda en inglés (si ha fallado) no lo sabemos: usamos el de la obra.
    const tituloEn = ingles.titulo || (en ? null : doc.title);
    const tituloEs = espanol.titulo || tituloEn;
    if (!tituloEs) continue;
    const titulo = idioma === "en" ? (tituloEn || tituloEs) : tituloEs;
    if (esEstuche(titulo)) continue;
    // El mismo libro dos veces (dos fichas de la misma obra): solo el primero.
    const autor = normal((doc.author_name || [])[0] || "");
    const claves = [tituloEs, tituloEn].filter(Boolean).map((x) => normal(x.split(":")[0]) + "|" + autor);
    if (claves.some((c) => vistos.has(c))) continue;
    claves.forEach((c) => vistos.add(c));
    const portada = (idioma === "en" ? ingles.portada || espanol.portada : espanol.portada || ingles.portada) || doc.cover_i;
    libros.push(aLibro({ ...doc, cover_i: portada }, titulo, tituloEs, tituloEn));
  }
  return libros;
}

// Buscar por título, autor o ambas cosas.
export const buscar = (texto, signal) => buscarDocs({ q: texto, limit: "10" }, signal);

// Buscar por ISBN (el número del código de barras).
export const porIsbn = (isbn, signal) => buscarDocs({ isbn, limit: "3" }, signal);

// Las obras mejor valoradas de un autor.
export const porAutor = (nombre, signal) => buscarDocs({ author: nombre, sort: "rating", limit: "12" }, signal);

// El título de la edición de una obra en ese idioma ("spa" o "eng"), con
// su portada, si Open Library la tiene y parece el mismo libro (no una
// guía, de largo parecido y con los mismos números). Si la edición es de
// ese idioma pero su título no pasa la prueba, el de la obra.
const NO_ES_EL_LIBRO = /\b(gu[ií]a|resumen|an[aá]lisis|cuaderno|summary|workbook|study)\b/i;

function tituloDeEdicion(doc, lengua) {
  const edicion = doc?.editions?.docs?.[0];
  if (!edicion || !(edicion.language || []).includes(lengua)) return { titulo: null, portada: null };
  const titulo = (edicion.title || "").trim();
  const numeros = (x) => (x.match(/\d+/g) || []).join(",");
  const proporcion = titulo.length / doc.title.length;
  if (titulo && !NO_ES_EL_LIBRO.test(titulo) && proporcion >= 0.5 && proporcion <= 2 && numeros(titulo) === numeros(doc.title)) {
    return { titulo, portada: edicion.cover_i || null };
  }
  return { titulo: doc.title, portada: null };
}

// Estuches y packs: "Libro 1 / Libro 2", "Box Set", "Trilogy", "Books 1-3"...
// La misma lista que is_bundle en backend/app/openlibrary.py.
const ESTUCHE = new RegExp(
  "\\s/\\s"
  + "|\\b(box(ed)?[ -]?sets?|boxset|slipcase|gift set|set of \\d+|trilog(y|ía|ia)|tetralog(y|ía|ia)"
  + "|saga completa|obra completa|complete (series|saga|set|collection)|collection|colecci[oó]n"
  + "|omnibus|estuche|bundle)\\b"
  + "|\\b(books?|libros?|vol(ume)?s?\\.?|tomos?|novels?|novelas?) ?#?\\d+ ?(-|–|&|y|and|to|a) ?#?\\d+\\b"
  + "|\\b\\d+ ?[-–] ?\\d+\\)|\\b1 ?[-–] ?[2-9]\\b"
  + "|\\b\\d+[- ]in[- ](1|one)\\b|\\b\\d+ (books|libros|novels|novelas)\\b"
  + "|\\(series\\)",
  "i",
);
export const esEstuche = (titulo) => ESTUCHE.test(titulo || "");

// Sin tildes, sin mayúsculas y sin signos: "Kafka en la orilla" = "kafka en la orilla".
const normal = (texto) => texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

// La sinopsis de una obra (si Open Library la tiene). Unas veces llega
// como texto y otras como { value: "texto" }.
export async function descripcion(olKey, signal) {
  if (!/^\/works\/OL\d+W$/.test(olKey || "")) return null;
  const respuesta = await fetch(`https://openlibrary.org${olKey}.json`, { signal });
  if (!respuesta.ok) return null;
  const datos = await respuesta.json();
  const texto = typeof datos.description === "string" ? datos.description : datos.description?.value;
  return texto ? texto.split(/\r?\n\r?\n|\(\[source\]/)[0].trim() : null;
}

// La sinopsis de un libro en el idioma de la web: { texto, fuente } o null.
// - En español, primero la de su edición en español en Google Books (la
//   busca y la guarda nuestro servidor) y, si no hay, la de Open Library.
// - En inglés, al revés: Open Library casi siempre la tiene en inglés.
export async function sinopsisDe(libro, signal) {
  const deGoogle = async () => {
    if (!libro.id) return null;
    try {
      const { text } = await catalogo.sinopsis(libro.id);
      return text ? { texto: text, fuente: "Google Books" } : null;
    } catch { return null; }
  };
  const deOpenLibrary = async () => {
    try {
      const texto = await descripcion(libro.ol_key, signal);
      return texto ? { texto, fuente: "Open Library" } : null;
    } catch { return null; }
  };
  if (idioma === "es") return (await deGoogle()) || deOpenLibrary();
  return (await deOpenLibrary()) || deGoogle();
}

// Lo que dicen de una obra los lectores de Open Library: nota media,
// cuántas notas y cuánta gente la está leyendo. null si no lo sabemos.
export async function enOpenLibrary(olKey, signal) {
  if (!/^\/works\/OL\d+W$/.test(olKey || "")) return null;
  const url = new URL("https://openlibrary.org/search.json");
  url.searchParams.set("q", `key:"${olKey}"`);
  url.searchParams.set("fields", "ratings_average,ratings_count,currently_reading_count");
  const respuesta = await fetch(url, { signal });
  if (!respuesta.ok) return null;
  const doc = (await respuesta.json()).docs?.[0];
  if (!doc?.ratings_count) return null;
  return { nota: doc.ratings_average, notas: doc.ratings_count, leyendo: doc.currently_reading_count || 0 };
}

function aLibro(doc, titulo, tituloEs, tituloEn) {
  return {
    title: titulo,             // el que se ve, en el idioma de la app
    title_es: tituloEs,        // en español (o en inglés, si no hay)
    title_en: tituloEn,        // en inglés (null si no hay)
    authors: (doc.author_name || []).slice(0, 3),
    published_year: doc.first_publish_year || null,
    pages: doc.number_of_pages_median || null,
    isbn: elegirIsbn(doc.isbn || []),
    cover_url: Number.isInteger(doc.cover_i) && doc.cover_i > 0 ? `/portadas/${doc.cover_i}-M.jpg` : null,
    ol_key: /^\/works\/OL\d+W$/.test(doc.key || "") ? doc.key : null,
    genre: generoDesdeTemas(doc.subject || []),
  };
}

// Preferimos un ISBN-13 (el del código de barras) y que no pase de 20 caracteres.
function elegirIsbn(lista) {
  return (lista.find((i) => i.length === 13) || lista[0] || "").slice(0, 20) || null;
}

// Open Library guarda "temas" en inglés ("Fantasy fiction", "Detective and
// mystery stories"...). Buscamos palabras clave para adivinar uno de
// nuestros géneros. El orden importa: lo más concreto primero. Si no
// encaja ninguno, se queda sin género y lo puedes poner en la ficha.
const PISTAS = [
  ["comic", /graphic novel|comic|manga/],
  ["poesia", /poetry|poems|poesía/],
  ["terror", /horror|ghost stories/],
  ["fantasia", /fantasy|magic|dragons/],
  ["ciencia-ficcion", /science fiction|dystopia|space/],
  ["misterio", /mystery|detective|thriller|crime|suspense/],
  ["romantica", /romance|love stories/],
  ["historica", /historical fiction|history, fiction/],
  ["juvenil", /juvenile|young adult|children/],
  ["biografias", /biography|autobiography|memoir/],
  ["divulgacion", /popular works|science|psychology|economics/],
  ["ensayo", /essays|philosophy|criticism/],
  ["clasicos", /classic/],
  ["novela", /fiction|novel|novela/],
];

export function generoDesdeTemas(temas) {
  const texto = temas.slice(0, 40).join(" | ").toLowerCase();
  for (const [genero, patron] of PISTAS) if (patron.test(texto)) return genero;
  return null;
}
