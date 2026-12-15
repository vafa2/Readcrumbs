// ============================================================================
// Readcrumbs · el "marco" de la app
// ----------------------------------------------------------------------------
// Lo que rodea a cada pantalla y es igual en todas:
//   - la cabecera: logo, la cápsula con las secciones (Inicio, Para ti,
//     Amigos, Biblioteca, Diario), "Buscar libro" y tu menú;
//   - en el móvil, la barra flotante de abajo, con el + para buscar libro;
//   - comprobar si hay sesión (y mandarte a /entrar si la página lo pide).
//
// Cada página llama a iniciar({ pagina: "amigos" }) al empezar y recibe la
// persona que ha entrado (o null en Inicio si no hay sesión).
// Las secciones están en una sola lista (SECCIONES): si algún día se añade
// una, basta con tocarla aquí.
// ============================================================================

import { ErrorApi, cuenta } from "./api.js";
import { abrirAnadir } from "./anadir.js";
import { abrirFicha, configurarFicha } from "./ficha.js";
import { guardarIdioma, idioma, t } from "./i18n.js";
import { $, avatar, h, icono, tratarError } from "./ui.js";

const SECCIONES = [
  { id: "inicio", nombre: t("Inicio"), href: "/", icono: "inicio", movil: true },
  { id: "parati", nombre: t("Para ti"), href: "/para-ti", icono: "parati", movil: true },
  { id: "amigos", nombre: t("Amigos"), href: "/amigos", icono: "amigos", movil: true },
  { id: "biblioteca", nombre: t("Biblioteca"), href: "/biblioteca", icono: "biblioteca", movil: true },
  { id: "diario", nombre: t("Diario"), href: "/diario", icono: "diario", movil: false },  // en el móvil vive dentro de Biblioteca
];

export async function iniciar({ pagina, privada = true }) {
  let yo = null;
  try {
    yo = await cuenta.yo();
  } catch (error) {
    if (!(error instanceof ErrorApi && error.estado === 401)) tratarError(error);
  }
  // El idioma de tu cuenta manda: si entras en otro navegador (que no sabe
  // qué elegiste), lo apuntamos y volvemos a pintar la página en tu idioma.
  if (yo && yo.language && yo.language !== idioma) {
    guardarIdioma(yo.language);
    location.reload();
    return new Promise(() => {});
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
    fila.append(h("nav", { class: "nav", "aria-label": t("Secciones") },
      SECCIONES.map((s) => h("a", { href: s.href, text: s.nombre, "aria-current": s.id === activa ? "page" : null }))));
  } else {
    fila.append(h("span"));   // hueco central (la rejilla tiene tres columnas)
  }

  const derecha = h("div", { class: "cab__derecha" });
  if (yo) {
    derecha.append(
      // En el ordenador, buscar y añadir son lo mismo: un solo botón,
      // "Buscar libro", que abre el buscador (desde cada resultado se
      // añade). En el móvil este botón no se ve: lo hace el + de abajo.
      // En ventanas estrechas el texto se esconde y queda la lupa;
      // aria-label hace que el lector de pantalla lo siga diciendo.
      h("button", { type: "button", class: "cab__buscar", "aria-label": t("Buscar libro"), title: t("Buscar libro"), on: { click: () => abrirAnadir() } },
        icono("buscar"), h("span", { class: "cab__buscar-texto", text: t("Buscar libro") })),
      h("button", { type: "button", class: "cab__cuenta", "aria-label": t("Tu cuenta: {nombre}", { nombre: yo.display_name }), popovertarget: "menu-cuenta" }, avatar(yo)),
      menuCuenta(yo),
    );
    // Si cambias tu nombre en Ajustes, la cabecera se pone al día sin recargar.
    document.addEventListener("readcrumbs:yo", (evento) => {
      const nuevo = evento.detail;
      const boton = $(".cab__cuenta", derecha);
      boton.replaceChildren(avatar(nuevo));
      boton.setAttribute("aria-label", t("Tu cuenta: {nombre}", { nombre: nuevo.display_name }));
      $("#menu-cuenta").replaceWith(menuCuenta(nuevo));
    });
  } else {
    derecha.append(h("div", { class: "cab__acceso" },
      h("a", { href: "/entrar", text: t("Entrar") }),
      h("a", { class: "boton boton--pequeno", href: "/entrar#crear", text: t("Crear cuenta") })));
  }
  fila.append(derecha);
}

// El menú que se abre al pulsar tu avatar. Usa el atributo `popover` de
// HTML: el navegador lo abre y lo cierra solo (también con Esc o al
// pulsar fuera), sin una línea de JavaScript para eso.
// Lo que antes estaba aquí (tema, privacidad, descargar tus datos, borrar
// la cuenta) vive ahora en Ajustes.
function menuCuenta(yo) {
  return h("div", { id: "menu-cuenta", class: "menu-cuenta", popover: "auto" },
    h("div", { class: "menu-cuenta__quien" }, avatar(yo, "42px"), h("div", {}, h("b", { text: yo.display_name }), h("span", { text: `@${yo.username}` }))),
    h("a", { href: "/ajustes" }, icono("ajustes"), t("Ajustes")),
    h("a", { href: "/diario#citas" }, icono("comillas"), t("Tus citas")),
    h("a", { href: "/descargar" }, icono("ordenador"), t("App para Windows")),
    h("hr"),
    h("button", { type: "button", class: "opcion", on: { click: async () => {
      await cuenta.salir().catch(() => {});
      // En la web, a la portada; en la app de Windows, directamente a entrar.
      location.assign(navigator.userAgent.includes("ReadcrumbsEscritorio") ? "/entrar" : "/");
    } } }, icono("salir"), t("Salir")),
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
  // El + del móvil abre el buscador de libros (buscar a personas está
  // solo en la pestaña Amigos).
  document.body.append(h("nav", { class: "barra-m", "aria-label": t("Secciones") },
    pestana(visibles[0]), pestana(visibles[1]),
    h("button", { type: "button", class: "barra-m__mas", "aria-label": t("Buscar libro"), on: { click: () => abrirAnadir() } }, icono("mas")),
    pestana(visibles[2]), pestana(visibles[3]),
  ));
}
