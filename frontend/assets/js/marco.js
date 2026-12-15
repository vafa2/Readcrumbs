// ============================================================================
// Readcrumbs · el "marco" de la app
// ----------------------------------------------------------------------------
// Lo que rodea a cada pantalla y es igual en todas:
//   - la cabecera: logo, la cápsula con las secciones (Inicio, Para ti,
//     Amigos, Biblioteca, Diario), Buscar, el botón + y tu menú;
//   - en el móvil, la barra flotante de abajo;
//   - comprobar si hay sesión (y mandarte a /entrar si la página lo pide).
//
// Cada página llama a iniciar({ pagina: "amigos" }) al empezar y recibe la
// persona que ha entrado (o null en Inicio si no hay sesión).
// Las secciones están en una sola lista (SECCIONES): si algún día se añade
// una, basta con tocarla aquí.
// ============================================================================

import { ErrorApi, cuenta } from "./api.js";
import { abrirAnadir } from "./anadir.js";
import { borrarCuenta } from "./dialogos.js";
import { abrirFicha, configurarFicha } from "./ficha.js";
import { $, avatar, h, icono, tratarError } from "./ui.js";

const SECCIONES = [
  { id: "inicio", nombre: "Inicio", href: "/", icono: "inicio", movil: true },
  { id: "parati", nombre: "Para ti", href: "/para-ti", icono: "parati", movil: true },
  { id: "amigos", nombre: "Amigos", href: "/amigos", icono: "amigos", movil: true },
  { id: "biblioteca", nombre: "Biblioteca", href: "/biblioteca", icono: "biblioteca", movil: true },
  { id: "diario", nombre: "Diario", href: "/diario", icono: "diario", movil: false },  // en el móvil vive dentro de Biblioteca
];

export async function iniciar({ pagina, privada = true }) {
  let yo = null;
  try {
    yo = await cuenta.yo();
  } catch (error) {
    if (!(error instanceof ErrorApi && error.estado === 401)) tratarError(error);
  }
  if (!yo && privada) {
    location.replace(`/entrar?volver=${encodeURIComponent(location.pathname + location.search)}`);
    return new Promise(() => {});   // una promesa que nunca acaba: la página no sigue pintando
  }

  configurarFicha(yo);
  pintarCabecera(pagina, yo);
  if (yo) pintarBarraMovil(pagina);

  // Si has viajado (otra zona horaria), se lo decimos al servidor en silencio.
  if (yo && yo.time_zone !== cuenta.zona) cuenta.cambiar({ time_zone: cuenta.zona }).catch(() => {});

  // ?libro=12 en la dirección abre esa ficha (por ejemplo, al recargar).
  const libro = new URLSearchParams(location.search).get("libro");
  if (libro && /^\d+$/.test(libro)) abrirFicha(Number(libro));

  // Clic en cualquier elemento con data-libro="12" → abre su ficha.
  document.addEventListener("click", (evento) => {
    const objetivo = evento.target.closest("[data-libro]");
    if (objetivo && !evento.target.closest("[data-no-ficha]")) {
      evento.preventDefault();
      abrirFicha(Number(objetivo.dataset.libro));
    }
  });
  return yo;
}


// ---------------------------------------------------------------------------
// Cabecera
// ---------------------------------------------------------------------------
function pintarCabecera(pagina, yo) {
  const fila = $(".cab__fila");
  if (!fila) return;
  const activa = pagina;

  if (yo) {
    fila.append(h("nav", { class: "nav", "aria-label": "Secciones" },
      SECCIONES.map((s) => h("a", { href: s.href, text: s.nombre, "aria-current": s.id === activa ? "page" : null }))));
  } else {
    fila.append(h("span"));   // hueco central (la rejilla tiene tres columnas)
  }

  const derecha = h("div", { class: "cab__derecha" });
  if (yo) {
    derecha.append(
      // En ventanas estrechas el texto "Buscar" se esconde y queda la lupa;
      // aria-label hace que el lector de pantalla lo siga diciendo.
      h("button", { type: "button", class: "cab__buscar", "aria-label": "Buscar un libro", title: "Buscar un libro", on: { click: () => abrirAnadir({ titulo: "Buscar un libro" }) } },
        icono("buscar"), h("span", { class: "cab__buscar-texto", text: "Buscar" })),
      h("button", { type: "button", class: "cab__mas", "aria-label": "Añadir libro", title: "Añadir libro", on: { click: () => abrirAnadir() } }, icono("mas")),
      h("button", { type: "button", class: "cab__cuenta", "aria-label": `Tu cuenta: ${yo.display_name}`, popovertarget: "menu-cuenta" }, avatar(yo)),
      menuCuenta(yo),
    );
  } else {
    derecha.append(h("div", { class: "cab__acceso" },
      h("a", { href: "/entrar", text: "Entrar" }),
      h("a", { class: "boton boton--pequeno", href: "/entrar#crear", text: "Crear cuenta" })));
  }
  fila.append(derecha);
}

// El menú que se abre al pulsar tu avatar. Usa el atributo `popover` de
// HTML: el navegador lo abre y lo cierra solo (también con Esc o al
// pulsar fuera), sin una línea de JavaScript para eso.
function menuCuenta(yo) {
  const temas = h("div", { class: "temas", role: "group", "aria-label": "Tema" });
  const actual = localStorage.getItem("readcrumbs-tema") || "auto";
  for (const [valor, nombre] of [["auto", "Automático"], ["claro", "Claro"], ["oscuro", "Oscuro"]]) {
    temas.append(h("button", { type: "button", "aria-pressed": String(valor === actual), text: nombre, on: { click: (ev) => {
      if (valor === "auto") {
        localStorage.removeItem("readcrumbs-tema");
        delete document.documentElement.dataset.tema;
      } else {
        localStorage.setItem("readcrumbs-tema", valor);
        document.documentElement.dataset.tema = valor;
      }
      for (const b of temas.children) b.setAttribute("aria-pressed", String(b === ev.currentTarget));
    } } }));
  }
  return h("div", { id: "menu-cuenta", class: "menu-cuenta", popover: "auto" },
    h("div", { class: "menu-cuenta__quien" }, avatar(yo, "42px"), h("div", {}, h("b", { text: yo.display_name }), h("span", { text: `@${yo.username}` }))),
    temas,
    h("a", { href: "/diario#citas" }, icono("comillas"), "Tus citas"),
    h("a", { href: "/api/auth/export", download: "" }, icono("descargar"), "Descargar mis datos"),
    h("a", { href: "/descargar" }, icono("libro"), "App para Windows"),
    h("a", { href: "/privacidad" }, icono("lapiz"), "Privacidad"),
    h("hr"),
    h("button", { type: "button", class: "opcion", on: { click: async () => {
      await cuenta.salir().catch(() => {});
      location.assign("/");
    } } }, icono("salir"), "Salir"),
    h("button", { type: "button", class: "opcion peligro", text: "Borrar mi cuenta", on: { click: () => {
      $("#menu-cuenta").hidePopover();
      borrarCuenta();
    } } }),
  );
}


// ---------------------------------------------------------------------------
// Barra de abajo (móvil)
// ---------------------------------------------------------------------------
function pintarBarraMovil(pagina) {
  const activa = pagina === "diario" ? "biblioteca" : pagina;
  const pestana = (s) => h("a", { href: s.href, "aria-current": s.id === activa ? "page" : null },
    icono(s.icono), h("span", { class: "barra-m__texto", text: s.nombre }));
  const visibles = SECCIONES.filter((s) => s.movil);
  document.body.append(h("nav", { class: "barra-m", "aria-label": "Secciones" },
    pestana(visibles[0]), pestana(visibles[1]),
    h("button", { type: "button", class: "barra-m__mas", "aria-label": "Añadir libro", on: { click: () => abrirAnadir() } }, icono("mas")),
    pestana(visibles[2]), pestana(visibles[3]),
  ));
}
