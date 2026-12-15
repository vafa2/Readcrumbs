// ============================================================================
// Readcrumbs · Para ti
// ----------------------------------------------------------------------------
// Todo sale de GET /api/for-you (el servidor calcula la afinidad y los
// motivos; aquí solo lo pintamos):
//   · la apuesta del día, con su % de afinidad y por qué;
//   · "¿Qué te apetece hoy?": eliges un ánimo y salen tres libros;
//   · lo que te recomiendan tus amigos y lo que podéis leer juntos;
//   · libros cortos para cerrar el reto del año;
//   · más de autores que te gustan (completado con Open Library).
// ============================================================================

import { amigos, catalogo, paraTi } from "./api.js";
import { botonQuieroLeer, guardarLibro, horasDeLectura, libroEnFila, tiempoLectura } from "./acciones.js";
import { abrirAnadir } from "./anadir.js";
import { abrirFicha } from "./ficha.js";
import { iniciar } from "./marco.js";
import { porAutor } from "./openlibrary.js";
import { $, $$, avatar, avisar, conNegritas, h, icono, plural, portada, tratarError, vacio } from "./ui.js";

// Los ánimos que se pueden elegir arriba a la derecha. "corto" no es un
// ánimo de verdad: el servidor lo entiende como "libros de pocas páginas".
const ANIMOS = [
  ["ligero", "Algo ligero"],
  ["pensar", "Que me deje pensando"],
  ["engancha", "Engancharme"],
  ["divertido", "Reírme"],
  ["corto", "Corto"],
  ["llorar", "Llorar un poco"],
  ["reconfortante", "Algo que abrace"],
];

let yo = null;
let generos = new Map();   // slug → nombre ("novela" → "Novela")

arrancar();

async function arrancar() {
  yo = await iniciar({ pagina: "parati" });
  if (!yo) return;
  $("#saludo").textContent = `Elegido para ti, ${yo.display_name} · se actualiza cada día`;
  try {
    generos = new Map((await catalogo.generos()).map((g) => [g.slug, g.name]));
  } catch { /* sin nombres de género no pasa nada */ }
  await pintarTodo();
  // Si guardas o quitas un libro desde la ficha o el +, recalculamos.
  document.addEventListener("readcrumbs:cambio", () => pintarTodo());
}

async function pintarTodo() {
  let datos;
  try {
    datos = await paraTi.todo();
  } catch (error) {
    $("#apuesta").replaceChildren(vacio(error.message));
    return;
  }
  pintarApuesta(datos.pick);
  pintarAnimos(datos.my_moods);
  pintarAmigos(datos.recommendations, datos.together);
  pintarReto(datos.challenge);
  pintarAutores(datos.by_author, datos.favourite_authors);
  const mas = datos.more.filter((m) => !datos.by_author.some((a) => a.book.id === m.book.id));
  pintarFila("#mas", "#mas-lista", mas.map((m) => libroEnFila(m.book, `${m.affinity} % de afinidad`, { color: "musgo" })));
}


// ---------------------------------------------------------------------------
// La apuesta de hoy
// ---------------------------------------------------------------------------
function pintarApuesta(apuesta) {
  const caja = $("#apuesta");
  caja.removeAttribute("aria-busy");
  if (!apuesta) {
    caja.classList.add("apuesta--vacia");
    caja.replaceChildren(vacio(
      "Todavía no sabemos qué te gusta. **Ponle nota a unos cuantos libros que hayas leído** y aquí aparecerá tu próxima lectura, con el porqué.",
      h("button", { type: "button", class: "boton", text: "Añadir libros que he leído", on: { click: () => abrirAnadir() } }),
    ));
    return;
  }
  const libro = apuesta.book;
  const meta = [generos.get(libro.genre), libro.pages ? plural(libro.pages, "página", "páginas") : null, horasDeLectura(libro.pages)].filter(Boolean).join(" · ");
  const colores = ["corteza", "pizarra", "musgo"];

  caja.classList.remove("apuesta--vacia");
  caja.replaceChildren(
    h("button", { type: "button", class: "apuesta__portada", data: { libro: libro.id }, "aria-label": `Ficha de ${libro.title}` }, portada(libro)),
    h("div", { class: "apuesta__datos" },
      h("p", { class: "apuesta__antes", text: "Nuestra apuesta de hoy" }),
      h("h2", { class: "apuesta__titulo" }, h("button", { type: "button", data: { libro: libro.id }, text: libro.title })),
      h("p", { class: "apuesta__autor", text: libro.authors }),
      meta && h("p", { class: "apuesta__meta", text: meta }),
      h("p", { class: "afinidad" },
        h("b", { text: `${apuesta.affinity} %` }),
        h("span", { text: "de afinidad con lo que te gusta" }),
      ),
      apuesta.reasons.length ? h("ul", { class: "motivos" }, apuesta.reasons.map((motivo, i) =>
        h("li", { class: `motivos__${colores[i % 3]}` }, ...conNegritas(motivo)))) : null,
      h("div", { class: "apuesta__botones" },
        botonQuieroLeer(libro),
        h("button", { type: "button", class: "boton boton--suave", text: "Ya lo he leído", on: { click: async (ev) => {
          ev.currentTarget.disabled = true;
          // Lo guardamos como leído y abrimos la ficha para que le pongas nota.
          const entrada = await guardarLibro(libro, "leido");
          if (entrada) abrirFicha(libro.id);
        } } }),
        h("button", { type: "button", class: "boton boton--suave", text: "No me interesa", on: { click: async (ev) => {
          ev.currentTarget.disabled = true;
          try {
            await paraTi.noMeInteresa(libro.id);
            avisar("Vale, no te lo volveremos a proponer.");
            pintarTodo();
          } catch (error) { tratarError(error); }
        } } }),
      ),
    ),
  );
}


// ---------------------------------------------------------------------------
// ¿Qué te apetece hoy?
// ---------------------------------------------------------------------------
let animoPintado = false;
function pintarAnimos(misAnimos) {
  if (animoPintado) return cargarAnimo($("#animo-chips [aria-pressed=true]")?.dataset.animo || "pensar");
  animoPintado = true;
  // Empezamos con el ánimo que más pones a los libros que te gustan.
  const inicial = misAnimos.find((m) => ANIMOS.some(([slug]) => slug === m)) || "pensar";
  $("#animo-chips").replaceChildren(...ANIMOS.map(([slug, nombre]) => h("button", {
    type: "button", class: "chip", "aria-pressed": String(slug === inicial), data: { animo: slug }, text: nombre,
    on: { click: (ev) => {
      for (const chip of $$("#animo-chips .chip")) chip.setAttribute("aria-pressed", String(chip === ev.currentTarget));
      cargarAnimo(slug);
    } },
  })));
  cargarAnimo(inicial);
}

async function cargarAnimo(slug) {
  const lista = $("#animo-libros");
  lista.setAttribute("aria-busy", "true");
  try {
    const libros = (await paraTi.animo(slug)).slice(0, 3);
    lista.replaceChildren(...(libros.length ? libros.map(({ book, affinity }) => h("li", {},
      h("button", { type: "button", class: "animo-libro", data: { libro: book.id } },
        portada(book),
        h("span", {},
          h("b", { class: "animo-libro__titulo", text: book.title }),
          h("span", { class: "animo-libro__meta", text: [(book.authors || "").split(",")[0], book.pages ? `${book.pages} p.` : null, `${affinity} %`].filter(Boolean).join(" · ") }),
        ),
      ),
    )) : [h("li", { class: "segun-animo__nada", text: "Aún no hay libros con esta etiqueta que no tengas ya. Prueba con otra." })]));
  } catch (error) {
    tratarError(error);
  } finally {
    lista.removeAttribute("aria-busy");
  }
}


// ---------------------------------------------------------------------------
// Te lo recomiendan tus amigos (y libros para leer juntos)
// ---------------------------------------------------------------------------
function pintarAmigos(recomendaciones, juntos) {
  const tarjetas = [
    ...recomendaciones.map((r) => tarjetaAmigo(r.book, r.user, {
      quien: `${r.user.display_name} te lo recomienda`,
      texto: r.message ? `«${r.message}»` : null,
      // La × quita la recomendación de esta lista.
      quitar: async (tarjeta) => {
        try {
          await amigos.descartarRecomendacion(r.id);
          tarjeta.remove();
        } catch (error) { tratarError(error); }
      },
    })),
    ...juntos.map((j) => tarjetaAmigo(j.book, j.user, {
      quien: `${j.user.display_name} también lo quiere leer`,
      texto: "Lo tenéis los dos en «Quiero leer».",
      // "Leerlo juntos" empieza una racha con ese amigo y ese libro.
      accion: h("button", { type: "button", class: "boton boton--pequeno", text: "Leerlo juntos", on: { click: async (ev) => {
        const boton = ev.currentTarget;
        boton.disabled = true;
        try {
          await amigos.empezarRacha(j.user.id, j.book.id);
          boton.textContent = "Racha empezada";
          avisar(`Racha empezada con ${j.user.display_name}. Cada día que leáis los dos, una miga más.`);
        } catch (error) {
          boton.disabled = false;
          tratarError(error);
        }
      } } }),
    })),
  ];
  pintarFila("#de-amigos", "#de-amigos-lista", tarjetas);
}

function tarjetaAmigo(libro, persona, { quien, texto, accion, quitar }) {
  const tarjeta = h("article", { class: "tarjeta de-amigo" },
    h("button", { type: "button", class: "de-amigo__portada", data: { libro: libro.id }, "aria-label": `Ficha de ${libro.title}` }, portada(libro)),
    h("div", { class: "de-amigo__textos" },
      h("p", { class: "de-amigo__quien" }, avatar(persona, "24px"), quien),
      h("h3", {}, h("button", { type: "button", data: { libro: libro.id }, text: libro.title })),
      texto && h("p", { class: "de-amigo__texto", text: texto }),
      accion,
    ),
  );
  if (quitar) {
    tarjeta.append(h("button", { type: "button", class: "de-amigo__quitar", "aria-label": "Quitar esta recomendación",
      on: { click: () => quitar(tarjeta) } }, icono("cerrar")));
  }
  return tarjeta;
}


// ---------------------------------------------------------------------------
// Para cerrar tu reto
// ---------------------------------------------------------------------------
function pintarReto(reto) {
  if (!reto.goal || !reto.missing) return pintarFila("#reto", "#reto-lista", []);
  const anio = new Date().getFullYear();
  $("#reto-titulo").textContent = `Para cerrar tu reto ${anio}`;
  $("#reto-faltan").textContent = `Te ${reto.missing === 1 ? "falta" : "faltan"} ${plural(reto.missing, "libro", "libros")} en ${plural(reto.days_left, "día", "días")}`;
  const libros = [
    ...reto.mine.map(({ book }) => libroEnFila(book, `${book.pages} p. · ya lo tienes`, { color: "musgo" })),
    ...reto.suggested.map(({ book }) => libroEnFila(book, `${book.pages} p. · ${tiempoLectura(book.pages)}`, { color: "musgo" })),
  ];
  pintarFila("#reto", "#reto-lista", libros.slice(0, 10));
}


// ---------------------------------------------------------------------------
// Más de autores que te gustan
// ---------------------------------------------------------------------------
// Primero los libros del catálogo de Readcrumbs; si son pocos, buscamos
// más en Open Library. Esos aún no están en Readcrumbs, así que al
// pulsarlos se abre "Añadir libro" con la búsqueda hecha.
async function pintarAutores(deAutores, favoritos) {
  const piezas = deAutores.map(({ book }) => libroEnFila(book, `De ${(book.authors || "").split(",")[0]}`));
  pintarFila("#autores", "#autores-lista", piezas);
  if (piezas.length >= 6 || !favoritos.length) return;

  const vistos = new Set(deAutores.map(({ book }) => book.title.toLowerCase()));
  try {
    const resultados = await Promise.all(favoritos.slice(0, 3).map((autor) => porAutor(autor).catch(() => [])));
    for (const libro of resultados.flatMap((r) => r.slice(0, 4))) {
      if (piezas.length >= 10 || vistos.has(libro.title.toLowerCase())) continue;
      vistos.add(libro.title.toLowerCase());
      piezas.push(h("button", { type: "button", class: "libro-fila", on: { click: () => abrirAnadir({ texto: `${libro.title} ${libro.authors[0] || ""}`.trim() }) } },
        portada({ ...libro, authors: libro.authors.join(", ") }),
        h("span", { class: "libro-fila__titulo", text: libro.title }),
        h("span", { class: "libro-fila__autor", text: libro.authors[0] || "" }),
        h("span", { class: "libro-fila__extra", text: "Nuevo en Readcrumbs" }),
      ));
    }
    pintarFila("#autores", "#autores-lista", piezas);
  } catch { /* Open Library no responde: nos quedamos con lo que hay */ }
}


// Enseña una sección si tiene algo dentro (y la esconde si no).
function pintarFila(seccion, lista, piezas) {
  $(lista).replaceChildren(...piezas);
  $(seccion).hidden = piezas.length === 0;
}
