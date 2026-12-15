// ============================================================================
// Readcrumbs · selector de idioma del pie
// ----------------------------------------------------------------------------
// Las páginas que se ven sin cuenta (portada, entrar, privacidad, 404)
// llevan en el pie un desplegable "Español / English". Si has entrado, el
// idioma se cambia en Ajustes, pero si lo cambias aquí también vale: lo
// guardamos en tu cuenta para que no vuelva al anterior al recargar.
//
// En el HTML basta con poner <select id="pie-idioma"></select>; este
// archivo lo rellena y lo pone a funcionar.
// ============================================================================

import { cuenta } from "./api.js";
import { IDIOMAS, cambiarIdioma, idioma, t } from "./i18n.js";
import { h } from "./ui.js";

export function montarSelectorIdioma(selector = document.getElementById("pie-idioma")) {
  if (!selector) return;
  selector.setAttribute("aria-label", t("Idioma"));
  selector.replaceChildren(...IDIOMAS.map((opcion) => h("option", { value: opcion.codigo, text: opcion.nombre })));
  selector.value = idioma;
  selector.addEventListener("change", async () => {
    selector.disabled = true;
    // Si no hay sesión, el servidor dice 401 y no pasa nada: basta con el navegador.
    try { await cuenta.cambiar({ language: selector.value }); } catch { /* sin cuenta */ }
    cambiarIdioma(selector.value);
  });
}

montarSelectorIdioma();
