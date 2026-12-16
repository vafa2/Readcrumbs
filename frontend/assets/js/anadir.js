// ============================================================================
// Readcrumbs · "Añadir libro" (el botón + y el buscador)
// ----------------------------------------------------------------------------
// Una hoja que sube desde abajo en el móvil (en el ordenador, una ventana
// centrada) con:
//   - un buscador que pregunta a Open Library mientras escribes;
//   - el botón de escanear el código de barras, que en la web solo avisa
//     de que esa función es de la app del móvil;
//   - en cada resultado, "+ Quiero leer" para añadirlo de un toque, o la
//     flechita para elegir otro estante (Leyendo, Leído);
//   - si no aparece, un formulario para escribirlo a mano.
// ============================================================================

import { catalogo, libros } from "./api.js";
import { crearDialogo, ocupado } from "./dialogos.js";
import { abrirFicha } from "./ficha.js";
import { buscar, porIsbn } from "./openlibrary.js";
import { ESTADOS, anunciarCambio, avisar, h, icono, migaEstado, portada, tratarError } from "./ui.js";
import { t } from "./i18n.js";

let hoja = null;
let miBiblioteca = null;     // tus libros, para marcar "Ya en tu biblioteca"
let busquedaEnCurso = null;  // para cancelar la búsqueda anterior si escribes más

// Si cambia algo en tu biblioteca, la volvemos a pedir la próxima vez.
document.addEventListener("readcrumbs:cambio", () => { miBiblioteca = null; });

export async function abrirAnadir({ texto = "", titulo = t("Buscar libro") } = {}) {
  if (hoja) hoja.close();
  const campo = h("input", { class: "busca__entrada", id: "busca-libro", type: "search", value: texto, autocomplete: "off",
    enterkeyhint: "search", placeholder: t("Título, autor o ISBN"), "aria-describedby": "busca-estado" });
  const estado = h("p", { class: "hoja__estado", id: "busca-estado", role: "status", text: t("Busca en el catálogo de Open Library.") });
  const resultados = h("ul", { class: "resultados", "aria-label": t("Resultados") });
  const pie = h("div", { class: "hoja__pie", hidden: true });
  const aviso = h("div", { class: "aviso-app", id: "aviso-app", hidden: true });

  hoja = h("dialog", { class: "hoja", "aria-labelledby": "hoja-titulo" },
    h("div", { class: "hoja__asa", "aria-hidden": "true" }),
    h("div", { class: "hoja__cab" },
      h("h2", { id: "hoja-titulo", text: titulo }),
      h("button", { type: "button", class: "cerrar", "aria-label": t("Cerrar"), on: { click: () => hoja.close() } }, icono("cerrar")),
    ),
    h("form", { class: "busca", role: "search", on: { submit: (ev) => { ev.preventDefault(); lanzarBusqueda(campo.value, true); } } },
      h("label", { class: "busca__campo", for: "busca-libro" }, icono("buscar"), h("span", { class: "solo-lector", text: t("Buscar un libro") }), campo),
      h("button", { type: "button", class: "busca__escanear", "aria-label": t("Escanear el código de barras"),
        "aria-controls": "aviso-app", "aria-expanded": "false", on: { click: (ev) => avisoApp(aviso, ev.currentTarget, campo) } }, icono("escanear")),
    ),
    aviso,
    h("div", { class: "hoja__lista" }, estado, resultados,
      h("p", { class: "hoja__manual" }, t("¿No aparece?") + " ", h("button", { type: "button", class: "enlace", text: t("Escríbelo a mano"), on: { click: () => formularioManual(campo.value) } })),
    ),
    pie,
  );
  hoja.addEventListener("click", (evento) => { if (evento.target === hoja) hoja.close(); });
  hoja.addEventListener("close", () => { hoja?.remove(); hoja = null; });
  document.body.append(hoja);
  hoja.showModal();
  campo.focus();

  let espera;
  campo.addEventListener("input", () => {
    // "Debounce": esperamos a que dejes de escribir 350 ms antes de buscar,
    // para no lanzar una búsqueda por cada letra.
    clearTimeout(espera);
    espera = setTimeout(() => lanzarBusqueda(campo.value), 350);
  });

  if (!miBiblioteca) libros.listar().then((lista) => { miBiblioteca = lista; }).catch(() => {});
  if (texto) lanzarBusqueda(texto, true);

  async function lanzarBusqueda(texto, yaMismo = false) {
    texto = texto.trim();
    if (texto.length < 2) {
      resultados.replaceChildren();
      estado.textContent = t("Busca en el catálogo de Open Library.");
      return;
    }
    busquedaEnCurso?.abort();
    busquedaEnCurso = new AbortController();
    estado.textContent = t("Buscando…");
    pie.hidden = true;
    try {
      // Si es un número de 10 o 13 cifras, es un ISBN.
      const limpio = texto.replace(/[-\s]/g, "");
      const lista = /^(97[89])?\d{9}[\dX]$/i.test(limpio)
        ? await porIsbn(limpio, busquedaEnCurso.signal)
        : await buscar(texto, busquedaEnCurso.signal);
      if (!miBiblioteca) miBiblioteca = await libros.listar().catch(() => []);
      pintarResultados(lista);
    } catch (error) {
      if (error.name === "AbortError") return;
      estado.textContent = t("Open Library no responde ahora mismo. Puedes escribir el libro a mano.");
    }
    if (yaMismo) campo.blur();   // en el móvil, cierra el teclado para ver los resultados
  }

  function pintarResultados(lista) {
    estado.textContent = lista.length ? t("Resultados") : t("No aparece nada. Prueba con otras palabras o escríbelo a mano.");
    resultados.replaceChildren(...lista.map((libro) => {
      const mio = buscarEnMiBiblioteca(libro);
      const fila = h("li", { class: "res" },
        portada({ ...libro, authors: libro.authors.join(", ") }),
        h("div", { class: "res__textos" },
          h("b", { text: libro.title }),
          h("small", { text: [libro.authors.join(", "), libro.published_year].filter(Boolean).join(" · ") }),
          mio && h("span", { class: "res__ya" }, migaEstado(mio.status, "9px"), `${t("En tu biblioteca")} · ${ESTADOS[mio.status].nombre}`),
        ),
        mio
          ? h("button", { type: "button", class: "res__ver", text: t("Ver"), on: { click: () => { hoja.close(); abrirFicha(mio.book_id); } } })
          : h("div", { class: "res__anadir" },
              h("button", { type: "button", class: "res__mas", on: { click: (ev) => anadir(ev.currentTarget, libro, "quiero_leer") } }, t("+ Quiero leer")),
              h("button", { type: "button", class: "res__elegir", "aria-label": t("Elegir estante para «{titulo}»", { titulo: libro.title }), on: { click: () => elegirEstante(libro) } }, icono("abajo")),
            ),
      );
      return fila;
    }));
  }

  function elegirEstante(libro) {
    pie.hidden = false;
    pie.replaceChildren(
      h("p", { text: t("Añadir «{titulo}» como", { titulo: libro.title }) }),
      h("div", { class: "estados" }, Object.entries(ESTADOS).filter(([clave]) => clave !== "abandonado").map(([clave, info]) =>
        h("button", { type: "button", on: { click: (ev) => anadir(ev.currentTarget, libro, clave) } }, migaEstado(clave, "10px"), info.nombre))),
    );
    pie.querySelector("button").focus();
  }

  async function anadir(boton, libro, estadoLibro) {
    try {
      const entrada = await ocupado(boton, () => libros.crear({
        ...libro,
        // En nuestro catálogo, "title" es el título en español y "title_en" el inglés (ver openlibrary.js).
        title: libro.title_es || libro.title,
        authors: libro.authors.length ? libro.authors : [t("Desconocido")],
        status: estadoLibro,
      }));
      miBiblioteca = [...(miBiblioteca || []), entrada];
      anunciarCambio("libro", { entrada });
      avisar(estadoLibro === "leido"
        ? t("«{titulo}» está en tus leídos.", { titulo: entrada.title })
        : t("«{titulo}» está en «{estante}».", { titulo: entrada.title, estante: ESTADOS[estadoLibro].nombre }));
      pie.hidden = true;
      lanzarBusqueda(campo.value);
    } catch (error) {
      if (error.estado === 409) avisar(t("Ese libro ya está en tu biblioteca."));
      else tratarError(error);
    }
  }
}

function buscarEnMiBiblioteca(libro) {
  if (!miBiblioteca) return null;
  const normal = (texto) => (texto || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]/g, "");
  return miBiblioteca.find((m) =>
    (libro.ol_key && m.ol_key === libro.ol_key)
    || (libro.isbn && m.isbn === libro.isbn)
    || (normal(m.title) === normal(libro.title) && normal((m.authors || "").split(",")[0]) === normal(libro.authors[0])));
}


// ---------------------------------------------------------------------------
// Escanear el código de barras: solo en la app del móvil
// ---------------------------------------------------------------------------
// En la web, el botón de escanear no enciende la cámara: enseña un aviso
// de que esa función es de la app del móvil y recuerda que el ISBN (las
// 13 cifras de debajo del código de barras) se puede escribir en el
// buscador. Pulsarlo otra vez esconde el aviso.
//
// La app del móvil todavía no existe. Cuando la haya, basta con poner su
// enlace aquí y el botón "Descargar la app" se activa solo.
const ENLACE_APP_MOVIL = null;

function avisoApp(caja, boton, campo) {
  const mostrar = caja.hidden;
  caja.hidden = !mostrar;
  boton.setAttribute("aria-expanded", String(mostrar));
  if (!mostrar) return;

  const descargar = ENLACE_APP_MOVIL
    ? h("a", { class: "boton boton--pequeno", href: ENLACE_APP_MOVIL, rel: "noopener" }, icono("descargar"), t("Descargar la app"))
    : h("button", { type: "button", class: "boton boton--pequeno", disabled: true }, icono("descargar"), t("Descargar la app"));

  caja.replaceChildren(
    h("span", { class: "aviso-app__icono", "aria-hidden": "true" }, icono("escanear")),
    h("div", { class: "aviso-app__textos" },
      h("b", { text: t("Escanear es cosa de la app del móvil") }),
      h("p", { text: t("Con ella apuntas al código de barras y el libro aparece solo. Desde aquí, escribe el ISBN en el buscador: son las 13 cifras de debajo del código.") }),
      h("div", { class: "aviso-app__acciones" },
        descargar,
        !ENLACE_APP_MOVIL && h("span", { class: "aviso-app__pronto", text: t("Muy pronto") }),
        h("button", { type: "button", class: "enlace", text: t("Escribir el ISBN"), on: { click: () => {
          caja.hidden = true;
          boton.setAttribute("aria-expanded", "false");
          campo.focus();
        } } }),
      ),
    ),
  );
}


// ---------------------------------------------------------------------------
// Escribirlo a mano
// ---------------------------------------------------------------------------
async function formularioManual(tituloInicial = "") {
  const generos = await catalogo.generos().catch(() => []);
  let estadoElegido = "quiero_leer";
  const campo = (id, etiqueta, atributos = {}) => h("div", { class: "campo" }, h("label", { for: id, text: etiqueta }), h("input", { class: "entrada", id, ...atributos }));
  const segmentos = h("div", { class: "segmentos", role: "group", "aria-label": t("Estante") });
  for (const [clave, info] of Object.entries(ESTADOS)) {
    if (clave === "abandonado") continue;
    segmentos.append(h("button", { type: "button", "aria-pressed": String(clave === estadoElegido), data: { estado: clave },
      on: { click: (ev) => {
        estadoElegido = clave;
        for (const b of segmentos.children) b.setAttribute("aria-pressed", String(b === ev.currentTarget));
      } } }, migaEstado(clave, "9px"), info.nombre));
  }
  const aviso = h("p", { class: "aviso", role: "alert" });
  const boton = h("button", { class: "boton", type: "submit", text: t("Añadir") });
  const formulario = h("form", { class: "dialogo__caja-interior", novalidate: true },
    campo("manual-titulo", t("Título"), { value: tituloInicial, required: true, maxlength: 300 }),
    campo("manual-autores", t("Autor o autores"), { required: true, placeholder: t("Separados por comas"), maxlength: 400 }),
    h("div", { class: "dos-campos" },
      campo("manual-paginas", t("Páginas"), { type: "number", inputmode: "numeric", min: 1 }),
      campo("manual-anio", t("Año"), { type: "number", inputmode: "numeric", min: 0, max: 2100 }),
    ),
    h("div", { class: "campo" }, h("label", { for: "manual-genero", text: t("Género") }),
      h("select", { class: "entrada", id: "manual-genero" }, h("option", { value: "", text: t("Sin género") }), generos.map((g) => h("option", { value: g.slug, text: g.name })))),
    segmentos, aviso, h("div", { class: "dialogo__acciones" }, boton),
  );
  const dialogo = crearDialogo({ titulo: t("Escribirlo a mano"), cuerpo: [formulario] });
  const valor = (id) => formulario.querySelector(`#${id}`).value.trim();
  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    const autores = valor("manual-autores").split(",").map((a) => a.trim()).filter(Boolean);
    if (!valor("manual-titulo")) { aviso.textContent = t("Escribe el título."); return; }
    if (!autores.length) { aviso.textContent = t("Escribe al menos un autor."); return; }
    const datos = { title: valor("manual-titulo"), authors: autores, status: estadoElegido, genre: valor("manual-genero") || null };
    if (valor("manual-paginas")) datos.pages = Number(valor("manual-paginas"));
    if (valor("manual-anio")) datos.published_year = Number(valor("manual-anio"));
    try {
      const entrada = await ocupado(boton, () => libros.crear(datos));
      anunciarCambio("libro", { entrada });
      dialogo.close();
      hoja?.close();
      avisar(t("«{titulo}» está en tu biblioteca.", { titulo: entrada.title }));
    } catch (error) {
      aviso.textContent = error.message;
    }
  });
}
