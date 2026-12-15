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

const CAMPOS = "key,title,author_name,first_publish_year,number_of_pages_median,cover_i,isbn,subject";

async function buscarDocs(parametros, signal) {
  const url = new URL("https://openlibrary.org/search.json");
  for (const [clave, valor] of Object.entries(parametros)) url.searchParams.set(clave, valor);
  url.searchParams.set("fields", CAMPOS);
  const respuesta = await fetch(url, { signal });
  if (!respuesta.ok) throw new Error("Open Library no responde");
  const datos = await respuesta.json();
  return (datos.docs || []).filter((d) => d.title).map(aLibro);
}

// Buscar por título, autor o ambas cosas.
export const buscar = (texto, signal) => buscarDocs({ q: texto, limit: "10", lang: idioma }, signal);

// Buscar por ISBN (el número del código de barras).
export const porIsbn = (isbn, signal) => buscarDocs({ isbn, limit: "3" }, signal);

// Las obras mejor valoradas de un autor.
export const porAutor = (nombre, signal) => buscarDocs({ author: nombre, sort: "rating", limit: "12", lang: idioma }, signal);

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

function aLibro(doc) {
  return {
    title: doc.title,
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
