// ============================================================================
// Readcrumbs · idiomas (español e inglés)
// ----------------------------------------------------------------------------
// Cómo funciona:
//   - Todo el texto de la app está escrito en español, como siempre.
//   - Cuando un texto se enseña a la persona, pasa por t("texto"):
//       t("Quiero leer")  →  "Quiero leer" en español, "Want to read" en inglés.
//   - Las traducciones están en EN (en en.js), con el texto en español como
//     clave. Si a alguna le falta, se ve en español: nunca sale un hueco.
//   - Los textos con huecos llevan {nombre}:
//       t("Hola, {nombre}", { nombre: "Vane" })
//   - En los .html, los elementos con el atributo data-t se traducen solos
//     al cargar la página (ver traducirPagina). data-t-attr="placeholder"
//     traduce también esos atributos.
//
// ¿Qué idioma toca? Lo decide tema.js antes de pintar la página (lo guarda
// en <html lang="...">): primero el que elegiste en Ajustes, si no el de
// tu navegador. Aquí solo lo leemos.
// ============================================================================

import { EN } from "./en.js";

export const IDIOMAS = [
  { codigo: "es", nombre: "Español", otro: "Spanish" },
  { codigo: "en", nombre: "English", otro: "inglés" },
];

export const idioma = document.documentElement.lang === "en" ? "en" : "es";
export const enIngles = idioma === "en";

// Para los formatos de números y fechas del navegador (Intl).
export const LOCALE = enIngles ? "en-GB" : "es-ES";

export function t(texto, valores) {
  let resultado = texto;
  if (enIngles) {
    // Se busca sin los espacios de los lados (" y " → "y") y luego se
    // devuelven, para que "Racha: " siga teniendo su espacio al final.
    const limpio = texto.trim();
    const traducido = EN[texto] ?? EN[limpio];
    if (traducido !== undefined) resultado = texto.replace(limpio, traducido);
  }
  if (valores) {
    for (const [clave, valor] of Object.entries(valores)) {
      resultado = resultado.replaceAll(`{${clave}}`, String(valor));
    }
  }
  return resultado;
}

// Guarda el idioma elegido y recarga la página para pintarla de nuevo.
// Se guarda en dos sitios:
//   - localStorage, que es lo que lee tema.js al abrir cada página;
//   - una cookie, que es lo que mira el servidor cuando una petición no
//     lleva la cabecera X-Idioma (por ejemplo, al descargar tus datos).
export function guardarIdioma(codigo) {
  try { localStorage.setItem("readcrumbs-idioma", codigo); } catch { /* modo privado */ }
  document.cookie = `readcrumbs_idioma=${codigo}; path=/; max-age=31536000; samesite=lax`;
}

export function cambiarIdioma(codigo) {
  guardarIdioma(codigo);
  location.reload();
}

// Traduce lo que viene escrito en el HTML. Solo cambia los trozos de texto
// "sueltos" de cada elemento con data-t: si dentro hay un enlace, el enlace
// se queda (y se traduce aparte si también lleva data-t).
export function traducirPagina(raiz = document) {
  if (enIngles) {
    for (const el of raiz.querySelectorAll("[data-t]")) {
      for (const nodo of el.childNodes) {
        if (nodo.nodeType !== Node.TEXT_NODE) continue;
        const texto = nodo.textContent.replace(/\s+/g, " ").trim();
        if (!texto) continue;
        const inicio = /^\s/.test(nodo.textContent) ? " " : "";
        const fin = /\s$/.test(nodo.textContent) ? " " : "";
        nodo.textContent = inicio + t(texto) + fin;
      }
    }
    for (const el of raiz.querySelectorAll("[data-t-attr]")) {
      for (const atributo of el.dataset.tAttr.split(",")) {
        const valor = el.getAttribute(atributo.trim());
        if (valor) el.setAttribute(atributo.trim(), t(valor.replace(/\s+/g, " ").trim()));
      }
    }
    if (raiz === document) {
      document.title = t(document.title);
      const descripcion = document.querySelector('meta[name="description"]');
      if (descripcion) descripcion.content = t(descripcion.content.replace(/\s+/g, " ").trim());
    }
  }
  // tema.js esconde la página mientras se traduce (para que no se vea un
  // destello en español). Ya está: la enseñamos.
  document.documentElement.removeAttribute("data-traduciendo");
}

// Al importar este archivo, la página ya está cargada (los módulos esperan
// al HTML), así que la traducimos ya.
traducirPagina();
