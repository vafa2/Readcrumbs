// ============================================================================
// Readcrumbs · Portada
// ----------------------------------------------------------------------------
// La misma página sirve para dos cosas (ver backend/app/routes/site.py):
//   - "/" sin sesión: la presentación de Readcrumbs para quien llega nuevo;
//   - "/sobre" con sesión: la misma presentación, con la cabecera de la app,
//     "Volver a tu biblioteca" y sin "Crear cuenta".
// Lo que hace este archivo:
//   1. Monta la cabecera (marco.js) y, sin sesión, añade los enlaces a las
//      secciones de la página.
//   2. Pone las capturas de la app en tu idioma y en modo claro u oscuro.
//   3. Llena la estantería con lo más leído esta semana (Open Library).
// ============================================================================

import { catalogo } from "./api.js";
import { balda } from "./acciones.js";
import { idioma, t } from "./i18n.js";
import { iniciar } from "./marco.js";
import { $, $$, h, precargarPortadas, vacio } from "./ui.js";

arrancar();

async function arrancar() {
  const yo = await iniciar({ pagina: "sobre", privada: false });
  document.body.classList.toggle("con-sesion", Boolean(yo));
  if (!yo) enlacesDeLaCabecera();
  else $("#po-navegador").href = "/";

  $("#po-url").textContent = `${location.host}/biblioteca`;
  ponerCapturas();
  // Si cambias el tema (claro/oscuro) del sistema con la página abierta,
  // las capturas cambian con él.
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", ponerCapturas);

  pintarEstante();
}

// Sin sesión, el hueco central de la cabecera lleva enlaces a esta misma página.
function enlacesDeLaCabecera() {
  const hueco = $(".cab__fila > span:empty");
  if (!hueco) return;
  hueco.replaceWith(h("nav", { class: "po-enlaces", "aria-label": t("Secciones de la portada") },
    h("a", { href: "#funciones", text: t("Funciones") }),
    h("a", { href: "#descargar", text: t("Descargar") }),
    h("a", { href: "#preguntas", text: t("Preguntas") }),
  ));
}

// ---------------------------------------------------------------------------
// Capturas
// ---------------------------------------------------------------------------
// Cada <img data-captura="movil-inicio"> se convierte en
// /assets/img/portada/movil-inicio-es-claro.webp (o -en-, o -oscuro).
// Así quien usa la app en inglés y en modo oscuro ve la app tal cual la
// tendrá, y no se descargan las imágenes que no tocan.
function temaOscuro() {
  const elegido = document.documentElement.dataset.tema;
  if (elegido) return elegido === "oscuro";
  return matchMedia("(prefers-color-scheme: dark)").matches;
}

function ponerCapturas() {
  const tema = temaOscuro() ? "oscuro" : "claro";
  for (const imagen of $$("img[data-captura]")) {
    imagen.src = `/assets/img/portada/${imagen.dataset.captura}-${idioma}-${tema}.webp`;
  }
}

// ---------------------------------------------------------------------------
// Lo más leído esta semana
// ---------------------------------------------------------------------------
// Una estantería como las de la app. Al pulsar un libro se abre su ficha
// (marco.js escucha los clics en [data-libro]); sin cuenta, la ficha
// invita a crearla para guardarlo.
async function pintarEstante() {
  const caja = $("#po-estante");
  try {
    const datos = await catalogo.loMasLeido("semana", 9);
    const libros = datos.items.map((item) => item.book);
    // Las portadas se descargan antes de pintar la balda, para que salga
    // entera de golpe (ver precargarPortadas en ui.js).
    await precargarPortadas(libros.map((libro) => libro.cover_url));
    caja.replaceChildren(libros.length
      ? balda(libros, { conEstado: false })
      : vacio(t("Ahora mismo no nos llegan libros de Open Library. Vuelve a probar en un rato.")));
  } catch {
    caja.replaceChildren(vacio(t("Ahora mismo no nos llegan libros de Open Library. Vuelve a probar en un rato.")));
  } finally {
    caja.removeAttribute("aria-busy");
  }
}
