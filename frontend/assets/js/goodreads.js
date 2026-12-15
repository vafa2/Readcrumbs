// ============================================================================
// Readcrumbs · leer el fichero que exporta Goodreads
// ----------------------------------------------------------------------------
// Goodreads te deja descargar tu biblioteca en un fichero .csv: una hoja de
// cálculo en texto, con una fila por libro y las columnas separadas por
// comas. La primera fila son los nombres de las columnas:
//
//   Book Id,Title,Author,Additional Authors,ISBN,ISBN13,My Rating,...
//
// Aquí lo leemos en TU navegador y enviamos al servidor solo lo que nos
// interesa, en grupos de 100 libros (ver backend/app/routes/imports.py).
// ============================================================================

import { importar } from "./api.js";

const POR_GRUPO = 100;

// Lee el fichero y devuelve la lista de libros (o lanza un Error si el
// fichero no es el de Goodreads).
export async function leerFichero(fichero) {
  if (fichero.size > 20_000_000) throw new Error("tamaño");
  const texto = await fichero.text();
  const filas = leerCsv(texto.replace(/^﻿/, ""));   // ﻿: marca invisible al principio de algunos ficheros
  const cabecera = filas.shift() || [];
  const col = Object.fromEntries(cabecera.map((nombre, i) => [nombre.trim(), i]));
  if (!("Title" in col) || !("Author" in col) || !("Exclusive Shelf" in col)) throw new Error("formato");

  const dato = (fila, nombre) => (col[nombre] === undefined ? "" : (fila[col[nombre]] || "").trim());
  return filas
    .filter((fila) => dato(fila, "Title") && dato(fila, "Author"))
    .map((fila) => ({
      title: dato(fila, "Title").slice(0, 500),
      authors: [dato(fila, "Author"), ...dato(fila, "Additional Authors").split(",")]
        .map((a) => a.trim()).filter(Boolean).slice(0, 10).map((a) => a.slice(0, 200)),
      // Goodreads escribe el ISBN así: ="9788498381498" (para que Excel no lo
      // convierta en número). Nos quedamos solo con las cifras.
      isbn: limpiarIsbn(dato(fila, "ISBN13")) || limpiarIsbn(dato(fila, "ISBN")),
      rating: entero(dato(fila, "My Rating"), 0, 5),
      pages: entero(dato(fila, "Number of Pages"), 1, 99_999),
      published_year: entero(dato(fila, "Original Publication Year"), 0, 2100) ?? entero(dato(fila, "Year Published"), 0, 2100),
      date_read: fecha(dato(fila, "Date Read")),
      date_added: fecha(dato(fila, "Date Added")),
      shelf: dato(fila, "Exclusive Shelf").slice(0, 100) || "to-read",
      shelves: dato(fila, "Bookshelves").split(",").map((s) => s.trim()).filter(Boolean).slice(0, 50).map((s) => s.slice(0, 100)),
      review: dato(fila, "My Review").slice(0, 30_000) || null,
      spoiler: dato(fila, "Spoiler").toLowerCase() === "true",
    }));
}

// Envía los libros al servidor por grupos. alAvanzar(hechos, total) se
// llama después de cada grupo, para mover la barra de progreso.
export async function enviar(lista, alAvanzar) {
  const total = { added: 0, already: 0 };
  for (let i = 0; i < lista.length; i += POR_GRUPO) {
    const respuesta = await importar.goodreads(lista.slice(i, i + POR_GRUPO));
    total.added += respuesta.added;
    total.already += respuesta.already;
    alAvanzar(Math.min(i + POR_GRUPO, lista.length), lista.length);
  }
  return total;
}


// ---------------------------------------------------------------------------
// Un lector de CSV pequeño
// ---------------------------------------------------------------------------
// No basta con partir por comas y saltos de línea: un campo puede ir entre
// comillas y llevar dentro comas, saltos de línea (las reseñas) o comillas
// escritas dos veces ("" = una comilla). Así que vamos letra a letra.
function leerCsv(texto) {
  const filas = [];
  let fila = [];
  let campo = "";
  let entreComillas = false;
  for (let i = 0; i < texto.length; i++) {
    const c = texto[i];
    if (entreComillas) {
      if (c === '"' && texto[i + 1] === '"') { campo += '"'; i++; }
      else if (c === '"') entreComillas = false;
      else campo += c;
    } else if (c === '"') {
      entreComillas = true;
    } else if (c === ",") {
      fila.push(campo); campo = "";
    } else if (c === "\n" || c === "\r") {
      if (c === "\r" && texto[i + 1] === "\n") i++;   // Windows termina las líneas con \r\n
      fila.push(campo); campo = "";
      filas.push(fila); fila = [];
    } else {
      campo += c;
    }
  }
  if (campo || fila.length) { fila.push(campo); filas.push(fila); }
  return filas;
}

function limpiarIsbn(texto) {
  const isbn = texto.replace(/[^0-9Xx]/g, "");
  return isbn.length === 10 || isbn.length === 13 ? isbn : null;
}

function entero(texto, minimo, maximo) {
  const n = Number.parseInt(texto, 10);
  return Number.isInteger(n) && n >= minimo && n <= maximo ? n : null;
}

// Goodreads escribe las fechas como 2024/05/14. El servidor las quiere como 2024-05-14.
function fecha(texto) {
  const partes = texto.match(/^(\d{4})[/-](\d{1,2})[/-](\d{1,2})$/);
  if (!partes) return null;
  return `${partes[1]}-${partes[2].padStart(2, "0")}-${partes[3].padStart(2, "0")}`;
}
