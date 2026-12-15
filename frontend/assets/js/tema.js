// ============================================================================
// Readcrumbs · modo claro u oscuro, e idioma
// ----------------------------------------------------------------------------
// Este archivo es pequeño a propósito y se carga en el <head> SIN "defer"
// ni "module": así se ejecuta antes de pintar la página y no se ve un
// destello del tema (o del idioma) equivocado al abrirla.
//
// Tema: si elegiste uno en Ajustes, está guardado en localStorage (un
// pequeño almacén del navegador) y lo ponemos en <html>. Si no, manda el
// del sistema (ver color-scheme en base.css).
//
// Idioma: el que elegiste en Ajustes (o en el pie de la portada); si
// nunca has elegido, el de tu navegador. Se apunta en <html lang="...">
// y luego i18n.js traduce la página. Mientras tanto la escondemos con
// data-traduciendo (ver base.css), y por si algo fallara, la enseñamos
// igualmente a los dos segundos.
// ============================================================================
(function () {
  var raiz = document.documentElement;
  try {
    var tema = localStorage.getItem("readcrumbs-tema");
    if (tema === "claro" || tema === "oscuro") raiz.dataset.tema = tema;
  } catch (e) {
    // Si el navegador no deja usar localStorage (modo privado estricto), da igual.
  }

  var idioma = null;
  try { idioma = localStorage.getItem("readcrumbs-idioma"); } catch (e) { /* igual */ }
  if (!idioma) {
    var cookie = document.cookie.match(/(?:^|;\s*)readcrumbs_idioma=(es|en)/);
    if (cookie) idioma = cookie[1];
  }
  if (idioma !== "es" && idioma !== "en") {
    idioma = (navigator.language || "es").toLowerCase().indexOf("en") === 0 ? "en" : "es";
  }
  raiz.lang = idioma;
  if (idioma === "en") {
    raiz.setAttribute("data-traduciendo", "");
    setTimeout(function () { raiz.removeAttribute("data-traduciendo"); }, 2000);
  }
})();
