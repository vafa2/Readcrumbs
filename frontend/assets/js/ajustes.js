// ============================================================================
// Readcrumbs · Ajustes
// ----------------------------------------------------------------------------
// Cinco secciones:
//   - Cuenta: nombre, nombre de usuario (mira si está libre mientras
//     escribes) y contraseña (pide la actual).
//   - Privacidad: quién ve tu biblioteca y dos interruptores. Se guardan
//     solos, nada más tocarlos.
//   - Idioma: español o inglés. Se guarda en tu cuenta y la página se
//     vuelve a pintar en el idioma nuevo.
//   - Apariencia: automático, claro u oscuro (se guarda en este navegador).
//   - Tus datos: descargarlos o borrar la cuenta.
// ============================================================================

import { cuenta, ErrorApi } from "./api.js";
import { borrarCuenta, ocupado } from "./dialogos.js";
import { IDIOMAS, cambiarIdioma, idioma, t } from "./i18n.js";
import { iniciar } from "./marco.js";
import { $, $$, avatar, avisar, icono, tratarError } from "./ui.js";

let yo = null;

arrancar();

async function arrancar() {
  yo = await iniciar({ pagina: "ajustes" });
  pintarIndice();
  pintarCuenta();
  prepararPerfil();
  prepararContrasena();
  prepararPrivacidad();
  prepararIdioma();
  prepararTema();
  $("#borrar-cuenta").addEventListener("click", borrarCuenta);
}


// ---------------------------------------------------------------------------
// Índice de la izquierda
// ---------------------------------------------------------------------------
// Pone el icono a cada enlace y marca (aria-current) la sección que tienes
// delante. IntersectionObserver avisa cuando una sección entra o sale de
// la pantalla, sin tener que escuchar cada movimiento del scroll.
function pintarIndice() {
  const enlaces = $$("#indice a");
  for (const enlace of enlaces) enlace.prepend(icono(enlace.dataset.icono));

  const marcar = (id) => {
    for (const enlace of enlaces) enlace.setAttribute("aria-current", String(enlace.hash === `#${id}`));
  };
  marcar(location.hash.slice(1) || "cuenta");

  const visibles = new Set();
  const observador = new IntersectionObserver((cambios) => {
    for (const cambio of cambios) {
      if (cambio.isIntersecting) visibles.add(cambio.target.id);
      else visibles.delete(cambio.target.id);
    }
    // La primera de arriba que se vea.
    const primera = $$(".ajuste").find((seccion) => visibles.has(seccion.id));
    if (primera) marcar(primera.id);
  }, { rootMargin: "-20% 0px -55% 0px" });
  for (const seccion of $$(".ajuste")) observador.observe(seccion);
}


// ---------------------------------------------------------------------------
// Cuenta: nombre y nombre de usuario
// ---------------------------------------------------------------------------
function pintarCuenta() {
  $("#mi-avatar").replaceChildren(avatar(yo, "64px"));
  $("#mi-nombre").textContent = yo.display_name;
  $("#mi-correo").textContent = t("Tu email: {correo}", { correo: yo.email });
  $("#nombre").value = yo.display_name;
  $("#usuario").value = yo.username;
}

function prepararPerfil() {
  const formulario = $("#form-perfil");
  const nombre = $("#nombre");
  const usuario = $("#usuario");
  const estado = $("#usuario-estado");
  const deshacer = $("#perfil-deshacer");
  let espera;
  let pregunta = 0;   // para ignorar respuestas viejas si escribes rápido

  // "Deshacer" solo aparece si has cambiado algo.
  const haCambiado = () => nombre.value.trim() !== yo.display_name || usuario.value.trim().toLowerCase() !== yo.username;
  const repasar = () => { deshacer.hidden = !haCambiado(); };

  nombre.addEventListener("input", repasar);
  usuario.addEventListener("input", () => {
    repasar();
    limpiarError("usuario");
    clearTimeout(espera);
    const valor = usuario.value.trim().toLowerCase();
    if (valor === yo.username) { ponerEstado(""); return; }
    if (!/^[a-z0-9_.]{3,30}$/.test(valor)) {
      ponerEstado(valor.length < 3 ? "" : "cogido", valor.length < 3 ? "" : t("No vale"));
      return;
    }
    ponerEstado("mirando", t("Mirando…"));
    // Esperamos a que dejes de teclear 350 ms antes de preguntar al servidor.
    espera = setTimeout(async () => {
      const esta = ++pregunta;
      try {
        const { available } = await cuenta.usuarioLibre(valor);
        if (esta !== pregunta) return;
        ponerEstado(available ? "libre" : "cogido", available ? t("✓ Libre") : t("Cogido"));
      } catch {
        if (esta === pregunta) ponerEstado("");
      }
    }, 350);
  });

  function ponerEstado(clave, texto = "") {
    estado.dataset.estado = clave;
    estado.textContent = texto;
  }

  deshacer.addEventListener("click", () => {
    pintarCuenta();
    ponerEstado("");
    limpiarError("nombre");
    limpiarError("usuario");
    $("#perfil-aviso").textContent = "";
    repasar();
  });

  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    $("#perfil-aviso").textContent = "";
    limpiarError("nombre");
    limpiarError("usuario");
    if (!nombre.value.trim()) return marcarError("nombre", t("Escribe cómo quieres que te vean."));
    if (!haCambiado()) { avisar(t("No hay nada que guardar.")); return; }
    try {
      yo = await ocupado($("#perfil-guardar"), () => cuenta.cambiar({
        display_name: nombre.value.trim(),
        username: usuario.value.trim().toLowerCase(),
      }));
      pintarCuenta();
      ponerEstado("");
      repasar();
      // La cabecera también enseña tu nombre e inicial: la avisamos.
      document.dispatchEvent(new CustomEvent("readcrumbs:yo", { detail: yo }));
      avisar(t("Cambios guardados."));
    } catch (error) {
      mostrarErrores(error, "perfil-aviso", { display_name: "nombre", username: "usuario" });
    }
  });
}


// ---------------------------------------------------------------------------
// Cuenta: contraseña
// ---------------------------------------------------------------------------
function prepararContrasena() {
  const formulario = $("#form-clave");
  const actual = $("#clave-actual");
  const nueva = $("#clave-nueva");
  const repite = $("#clave-repite");

  // El botón "Mostrar" de la contraseña actual.
  const ver = $("#form-clave .clave__ver");
  ver.addEventListener("click", () => {
    const mostrar = actual.type === "password";
    actual.type = mostrar ? "text" : "password";
    ver.textContent = mostrar ? t("Ocultar") : t("Mostrar");
    ver.setAttribute("aria-pressed", String(mostrar));
  });

  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    $("#clave-aviso").textContent = "";
    for (const id of ["clave-actual", "clave-nueva", "clave-repite"]) limpiarError(id);

    // Primero lo que se puede comprobar aquí mismo, sin preguntar al servidor.
    let bien = true;
    if (!actual.value) { marcarError("clave-actual", t("Escribe tu contraseña actual.")); bien = false; }
    if (nueva.value.length < 8) { marcarError("clave-nueva", t("Tiene que tener al menos {n} caracteres.", { n: 8 })); bien = false; }
    else if (nueva.value !== repite.value) { marcarError("clave-repite", t("No coincide con la nueva.")); bien = false; }
    if (!bien) return;

    try {
      await ocupado($("#clave-guardar"), () => cuenta.cambiarContrasena(actual.value, nueva.value));
      formulario.reset();
      avisar(t("Contraseña cambiada. Hemos cerrado tu sesión en los demás dispositivos."));
    } catch (error) {
      if (error instanceof ErrorApi && error.estado === 403) {
        marcarError("clave-actual", error.message);
        actual.focus();
      } else {
        mostrarErrores(error, "clave-aviso", { current_password: "clave-actual", new_password: "clave-nueva" });
      }
    }
  });
}


// ---------------------------------------------------------------------------
// Privacidad
// ---------------------------------------------------------------------------
const AYUDA_VISIBILIDAD = {
  amigos: "Tus amigos ven tus estantes, tus notas y tus reseñas. Nadie más.",
  yo: "Solo tú ves tus estantes. Tus amigos siguen viendo tu nombre y vuestras rachas.",
};

function prepararPrivacidad() {
  const grupo = $("#visibilidad");
  const pintar = () => {
    for (const boton of $$("button", grupo)) boton.setAttribute("aria-pressed", String(boton.dataset.valor === yo.library_visibility));
    $("#visibilidad-ayuda").textContent = t(AYUDA_VISIBILIDAD[yo.library_visibility] || AYUDA_VISIBILIDAD.amigos);
  };
  pintar();
  for (const boton of $$("button", grupo)) {
    boton.addEventListener("click", () => {
      if (boton.dataset.valor === yo.library_visibility) return;
      guardarAlMomento({ library_visibility: boton.dataset.valor }, pintar);
    });
  }

  // Los dos interruptores: cada uno es un campo de la cuenta.
  for (const [id, campo] of [["#ver-leyendo", "show_reading"], ["#encontrable", "discoverable"]]) {
    const interruptor = $(id);
    interruptor.checked = Boolean(yo[campo]);
    interruptor.addEventListener("change", () => {
      guardarAlMomento({ [campo]: interruptor.checked }, () => { interruptor.checked = Boolean(yo[campo]); }, interruptor);
    });
  }
}

// Guarda un cambio nada más hacerlo. Si falla, `pintar` deja todo como
// estaba (con los datos de `yo`, que solo cambian si el servidor dice que sí).
async function guardarAlMomento(cambio, pintar, control) {
  if (control) control.disabled = true;
  try {
    yo = await cuenta.cambiar(cambio);
    avisar(t("Guardado."));
  } catch (error) {
    tratarError(error);
  } finally {
    if (control) control.disabled = false;
    pintar();
  }
}


// ---------------------------------------------------------------------------
// Idioma
// ---------------------------------------------------------------------------
function prepararIdioma() {
  const selector = $("#selector-idioma");
  for (const opcion of IDIOMAS) {
    // "English · inglés": el nombre en su idioma y, al lado, en el tuyo.
    const texto = opcion.codigo === idioma ? opcion.nombre : `${opcion.nombre} · ${opcion.otro}`;
    selector.add(new Option(texto, opcion.codigo, false, opcion.codigo === idioma));
  }
  selector.addEventListener("change", async () => {
    selector.disabled = true;
    try {
      await cuenta.cambiar({ language: selector.value });
      cambiarIdioma(selector.value);   // guarda y recarga la página
    } catch (error) {
      selector.disabled = false;
      selector.value = idioma;
      tratarError(error);
    }
  });
}


// ---------------------------------------------------------------------------
// Apariencia
// ---------------------------------------------------------------------------
// Se guarda en este navegador (localStorage), como antes en el menú. tema.js
// la lee al abrir cada página.
function prepararTema() {
  const grupo = $("#temas");
  let actual = "auto";
  try { actual = localStorage.getItem("readcrumbs-tema") || "auto"; } catch { /* modo privado */ }
  const pintar = () => {
    for (const boton of $$("button", grupo)) boton.setAttribute("aria-pressed", String(boton.dataset.valor === actual));
  };
  pintar();
  for (const boton of $$("button", grupo)) {
    boton.addEventListener("click", () => {
      actual = boton.dataset.valor;
      try {
        if (actual === "auto") localStorage.removeItem("readcrumbs-tema");
        else localStorage.setItem("readcrumbs-tema", actual);
      } catch { /* modo privado: vale solo para esta visita */ }
      if (actual === "auto") delete document.documentElement.dataset.tema;
      else document.documentElement.dataset.tema = actual;
      pintar();
    });
  }
}


// ---------------------------------------------------------------------------
// Errores en los formularios
// ---------------------------------------------------------------------------
function marcarError(id, texto) {
  $(`#${id}`).setAttribute("aria-invalid", "true");
  $(`#${id}-error`).textContent = texto;
}

function limpiarError(id) {
  $(`#${id}`).removeAttribute("aria-invalid");
  $(`#${id}-error`).textContent = "";
}

// Un error del servidor: si dice qué campo está mal, lo marcamos ahí; si
// no, el mensaje va al aviso general del formulario.
function mostrarErrores(error, idAviso, campos) {
  if (error?.estado === 401) return tratarError(error);
  if (error instanceof ErrorApi && error.estado === 409) {
    marcarError("usuario", error.message);
    return;
  }
  let marcado = false;
  for (const [campo, mensaje] of Object.entries(error?.campos || {})) {
    if (campos[campo]) { marcarError(campos[campo], mensaje); marcado = true; }
  }
  if (!marcado) $(`#${idAviso}`).textContent = error?.message || t("Algo ha fallado. Inténtalo otra vez.");
}
