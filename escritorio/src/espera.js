// ============================================================================
// Shiori escritorio · pantalla de espera
// ----------------------------------------------------------------------------
// Cambia el texto según lo que cuente main.js mientras comprueba el
// servidor. window.shiori lo crea preload.js.
// ============================================================================

const TEXTOS = {
  "abriendo": {
    mensaje: "Abriendo tu cuaderno…",
    detalle: "",
  },
  "despertando": {
    mensaje: "Despertando el servidor…",
    detalle: "Si nadie ha entrado en un rato, el servidor gratuito se duerme y tarda hasta un minuto en arrancar.",
  },
  "sin-conexion": {
    mensaje: "Sin conexión",
    detalle: "Shiori necesita internet para abrir tu biblioteca. Comprueba la conexión y vuelve a intentarlo.",
    reintentar: true,
  },
  "no-responde": {
    mensaje: "El servidor no responde",
    detalle: "Puede que esté en mantenimiento. Prueba otra vez dentro de unos minutos.",
    reintentar: true,
  },
};

const mensaje = document.getElementById("mensaje");
const detalle = document.getElementById("detalle");
const boton = document.getElementById("reintentar");

function pintar(estado) {
  const texto = TEXTOS[estado] || TEXTOS.abriendo;
  mensaje.textContent = texto.mensaje;
  detalle.textContent = texto.detalle;
  boton.hidden = !texto.reintentar;
  // La cinta se mueve mientras se espera y se queda quieta si hay un problema.
  document.body.classList.toggle("en-pausa", Boolean(texto.reintentar));
}

boton.addEventListener("click", () => {
  pintar("abriendo");
  window.shiori.reintentar();
});

// Primer estado: viene en la dirección (espera.html?estado=...).
pintar(new URLSearchParams(location.search).get("estado"));
// Los siguientes llegan desde main.js.
window.shiori.alCambiarEstado(pintar);
