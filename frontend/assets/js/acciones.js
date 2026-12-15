// ============================================================================
// Readcrumbs · piezas que usan varias pantallas
// ----------------------------------------------------------------------------
// Guardar un libro del catálogo en tu biblioteca con un clic, el libro en
// fila (portada + título + autor) y cuánto se tarda en leer un libro.
// ============================================================================

import { libros } from "./api.js";
import { anunciarCambio, avisar, h, migaEstado, nota, portada, tratarError } from "./ui.js";
import { t } from "./i18n.js";

const NOMBRE_ESTADO = { quiero_leer: t("Quiero leer"), leyendo: t("Leyendo"), leido: t("Leídos"), abandonado: t("Abandonados") };

// Guarda en tu biblioteca un libro que ya está en el catálogo de Readcrumbs
// (por ejemplo, uno del ranking). Devuelve tu entrada nueva o null si falla.
export async function guardarLibro(libro, estado = "quiero_leer") {
  try {
    const entrada = await libros.crear({
      title: libro.title,
      authors: (libro.authors || t("Desconocido")).split(", "),
      pages: libro.pages || null,
      published_year: libro.published_year || null,
      cover_url: libro.cover_url || null,
      ol_key: libro.ol_key || null,
      genre: libro.genre || null,
      status: estado,
    });
    avisar(t("«{titulo}» está en «{estante}».", { titulo: libro.title, estante: NOMBRE_ESTADO[estado] }));
    anunciarCambio("libro", { entrada });
    return entrada;
  } catch (error) {
    tratarError(error);
    return null;
  }
}

// Botón "+ Quiero leer" que se desactiva mientras guarda y luego dice
// "En tu biblioteca". `tengo` indica si ya lo tienes.
export function botonQuieroLeer(libro, { clase = "boton", tengo = false, sinCuenta = false } = {}) {
  if (sinCuenta) return h("a", { class: clase, href: "/entrar#crear", text: t("+ Quiero leer") });
  if (tengo) return h("button", { type: "button", class: `${clase} boton--suave`, data: { libro: libro.id }, text: t("En tu biblioteca") });
  const boton = h("button", { type: "button", class: clase, text: t("+ Quiero leer"), on: { click: async () => {
    boton.disabled = true;
    const entrada = await guardarLibro(libro);
    if (entrada) {
      boton.textContent = t("En tu biblioteca");
      boton.classList.add("boton--suave");
      boton.dataset.libro = libro.id;     // a partir de ahora abre la ficha
    }
    boton.disabled = false;
  } } });
  return boton;
}

// Un libro en una fila de portadas. `extra` es la línea de color de abajo
// ("Melancólico", "96 p. · una tarde"...). Al pulsarlo se abre su ficha.
// `cargar` se pasa a portada(): "eager" si las portadas ya están precargadas.
export function libroEnFila(libro, extra, { color, cargar } = {}) {
  return h("button", { type: "button", class: "libro-fila", data: { libro: libro.id } },
    portada(libro, { cargar }),
    h("span", { class: "libro-fila__titulo", text: libro.title }),
    h("span", { class: "libro-fila__autor", text: (libro.authors || "").split(",")[0] }),
    extra ? h("span", { class: `libro-fila__extra${color ? ` libro-fila__extra--${color}` : ""}`, text: extra }) : null,
  );
}

// Una balda con libros encima. `entradas` son libros de una biblioteca
// (los de GET /api/books o los del perfil de un amigo). Cada libro lleva
// arriba a la derecha una miga del color de su estado.
export function balda(entradas, { vacia = t("Aquí no hay libros todavía."), conEstado = true } = {}) {
  const libros = h("div", { class: "balda__libros" });
  if (!entradas.length) libros.append(h("p", { class: "balda__vacia", text: vacia }));
  for (const entrada of entradas) libros.append(libroEnBalda(entrada, { conEstado }));
  return h("div", { class: "balda" }, h("span", { class: "muro", "aria-hidden": "true" }), libros);
}

export function libroEnBalda(entrada, { conEstado = true } = {}) {
  const etiqueta = entrada.title + (entrada.rating ? `, ${t("{nota} de 5", { nota: nota(entrada.rating) })}` : "");
  return h("button", { type: "button", class: "libro-balda", data: { libro: entrada.book_id ?? entrada.id }, "aria-label": etiqueta, title: entrada.title },
    portada(entrada),
    conEstado ? migaEstado(entrada.status) : null,
  );
}

// Cuánto se tarda en leerlo, contando unas 40 páginas por hora y una hora
// al día: "una tarde", "2 días"...
export function tiempoLectura(paginas) {
  if (!paginas) return "";
  if (paginas <= 110) return t("una tarde");
  const dias = Math.ceil(paginas / 60);
  return dias === 1 ? t("un día") : t("{n} días", { n: dias });
}

export function horasDeLectura(paginas) {
  if (!paginas) return "";
  return t("~{n} h de lectura", { n: Math.max(1, Math.round(paginas / 40)) });
}
