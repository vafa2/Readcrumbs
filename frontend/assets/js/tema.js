// ============================================================================
// Readcrumbs · modo claro u oscuro
// ----------------------------------------------------------------------------
// Este archivo es pequeño a propósito y se carga en el <head> SIN "defer"
// ni "module": así se ejecuta antes de pintar la página y no se ve un
// destello del tema equivocado al abrirla.
//
// Si elegiste un tema en el menú de tu cuenta, está guardado en
// localStorage (un pequeño almacén del navegador) y lo ponemos en <html>.
// Si no, manda el del sistema (ver color-scheme en base.css).
// ============================================================================
(function () {
  try {
    var tema = localStorage.getItem("readcrumbs-tema");
    if (tema === "claro" || tema === "oscuro") document.documentElement.dataset.tema = tema;
  } catch (e) {
    // Si el navegador no deja usar localStorage (modo privado estricto), da igual.
  }
})();
