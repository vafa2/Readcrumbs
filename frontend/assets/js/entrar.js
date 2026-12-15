// ============================================================================
// Readcrumbs · página de entrar / crear cuenta
// ============================================================================

import { cuenta, ErrorApi } from "./api.js";
import { t } from "./i18n.js";

// Después de entrar vamos a donde estabas (/entrar?volver=/amigos) o, si
// no venías de ningún sitio, a tu biblioteca. Solo aceptamos rutas de esta
// misma web (que empiecen por "/" pero no por "//"), para que nadie pueda
// usar este enlace para mandarte a otra página.
const volver = new URLSearchParams(location.search).get("volver") || "";
const DESTINO = /^\/(?!\/)/.test(volver) ? volver : "/biblioteca";

// Si ya hay sesión abierta, no tiene sentido enseñar el formulario.
cuenta.yo().then(() => location.replace(DESTINO)).catch(() => {});


// Pestañas ---------------------------------------------------------------------
// Se siguen las pautas de accesibilidad para pestañas (WAI-ARIA): solo la
// pestaña activa se alcanza con Tab, y las flechas izquierda/derecha cambian
// entre ellas.

const pestanas = [...document.querySelectorAll('[role="tab"]')];

function activarPestana(pestana, { enfocar = false } = {}) {
  for (const otra of pestanas) {
    const activa = otra === pestana;
    otra.setAttribute("aria-selected", String(activa));
    otra.tabIndex = activa ? 0 : -1;
    document.getElementById(otra.getAttribute("aria-controls")).hidden = !activa;
  }
  if (enfocar) pestana.focus();
  // Guardamos la pestaña en la dirección (#crear) para poder enlazarla.
  history.replaceState(null, "", location.pathname + location.search + (pestana.id === "tab-crear" ? "#crear" : ""));
  document.title = pestana.id === "tab-crear" ? t("Crear cuenta · Readcrumbs") : t("Entrar · Readcrumbs");
}

for (const pestana of pestanas) {
  pestana.addEventListener("click", () => activarPestana(pestana));
  pestana.addEventListener("keydown", (evento) => {
    if (evento.key !== "ArrowRight" && evento.key !== "ArrowLeft") return;
    const paso = evento.key === "ArrowRight" ? 1 : -1;
    const siguiente = pestanas[(pestanas.indexOf(pestana) + paso + pestanas.length) % pestanas.length];
    activarPestana(siguiente, { enfocar: true });
  });
}

// Dentro de la app de escritorio las cuentas se crean en la web (ver más
// abajo), así que ahí no se abre la pestaña "Crear cuenta".
const EN_ESCRITORIO = navigator.userAgent.includes("ReadcrumbsEscritorio/");

if (location.hash === "#crear" && !EN_ESCRITORIO) activarPestana(document.getElementById("tab-crear"));


// Botón "Mostrar" contraseña ------------------------------------------------------

for (const boton of document.querySelectorAll(".clave__ver")) {
  const campo = document.getElementById(boton.getAttribute("aria-controls"));
  boton.addEventListener("click", () => {
    const mostrar = campo.type === "password";
    campo.type = mostrar ? "text" : "password";
    boton.textContent = mostrar ? t("Ocultar") : t("Mostrar");
    boton.setAttribute("aria-pressed", String(mostrar));
  });
}


// Utilidades de formulario ---------------------------------------------------------

// Muestra (o borra) el error de un campo concreto.
function marcarCampo(campo, mensaje) {
  const caja = document.getElementById(`${campo.id}-error`);
  campo.setAttribute("aria-invalid", mensaje ? "true" : "false");
  if (caja) caja.textContent = mensaje || "";
}

function limpiar(formulario) {
  for (const campo of formulario.querySelectorAll(".entrada")) marcarCampo(campo, "");
  formulario.querySelector(".aviso").textContent = "";
}

// Comprueba los campos con las reglas del propio HTML (required, minlength,
// pattern, type="email") y escribe mensajes en español.
function validar(formulario) {
  let primeroMal = null;
  for (const campo of formulario.querySelectorAll(".entrada")) {
    campo.value = campo.type === "password" ? campo.value : campo.value.trim();
    const v = campo.validity;
    let mensaje = "";
    if (v.valueMissing) mensaje = t("Este campo es obligatorio.");
    else if (v.typeMismatch) mensaje = t("Escribe un email válido, por ejemplo nombre@correo.com.");
    else if (v.tooShort) mensaje = t("Tiene que tener al menos {n} caracteres.", { n: campo.minLength });
    else if (v.patternMismatch) mensaje = t("Solo letras sin tilde, números, punto o guion bajo (de 3 a 30).");
    marcarCampo(campo, mensaje);
    if (mensaje && !primeroMal) primeroMal = campo;
  }
  if (primeroMal) primeroMal.focus();
  return !primeroMal;
}

// Pone el botón en modo "cargando" mientras se espera al servidor.
function ocupado(formulario, si, texto) {
  const boton = formulario.querySelector('[type="submit"]');
  if (!boton.dataset.texto) boton.dataset.texto = boton.textContent;
  boton.disabled = si;
  boton.setAttribute("aria-busy", String(si));
  boton.textContent = si ? texto : boton.dataset.texto;
}

// Enseña un error que viene del servidor: por campo si se puede, si no general.
function mostrarError(formulario, error) {
  const aviso = formulario.querySelector(".aviso");
  if (error instanceof ErrorApi && Object.keys(error.campos).length) {
    for (const [nombre, mensaje] of Object.entries(error.campos)) {
      const campo = formulario.elements[nombre];
      if (campo) marcarCampo(campo, mensaje);
    }
  }
  aviso.textContent = error.message || t("No se ha podido completar la acción.");
}


// Entrar ---------------------------------------------------------------------------

const formEntrar = document.getElementById("form-entrar");
formEntrar.addEventListener("submit", async (evento) => {
  evento.preventDefault();               // evita que el navegador recargue la página
  limpiar(formEntrar);
  if (!validar(formEntrar)) return;

  ocupado(formEntrar, true, t("Entrando…"));
  try {
    await cuenta.entrar(formEntrar.elements.email.value, formEntrar.elements.password.value);
    location.assign(DESTINO);
  } catch (error) {
    if (error.estado === 401) error.message = t("El email, el usuario o la contraseña no coinciden.");
    mostrarError(formEntrar, error);
    ocupado(formEntrar, false);
    formEntrar.elements.password.select();
  }
});


// Crear cuenta ---------------------------------------------------------------------

const formCrear = document.getElementById("form-crear");
formCrear.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  limpiar(formCrear);
  if (!validar(formCrear)) return;

  const e = formCrear.elements;
  const datos = {
    username: e.username.value,
    email: e.email.value,
    password: e.password.value,
  };
  if (e.display_name.value) datos.display_name = e.display_name.value;

  ocupado(formCrear, true, t("Creando tu cuaderno…"));
  try {
    await cuenta.crear(datos);
    // El servidor deja la sesión abierta al registrarse; si no lo hiciera,
    // entramos nosotros con los mismos datos.
    await cuenta.yo().catch(() => cuenta.entrar(datos.email, datos.password));
    location.assign(DESTINO);
  } catch (error) {
    mostrarError(formCrear, error);
    ocupado(formCrear, false);
  }
});


// App de escritorio ---------------------------------------------------------------
// La app de Windows añade "ReadcrumbsEscritorio/1.0.0" a la identificación del
// navegador (el User-Agent). Ahí solo se entra: en vez de las pestañas,
// un enlace a "Crear cuenta" que la app abre en el navegador normal
// (target="_blank"). Después, se vuelve a la app y se entra con esos datos.

if (EN_ESCRITORIO) {
  document.querySelector(".pestanas").hidden = true;

  const nota = document.createElement("p");
  nota.className = "formulario__legal";
  const enlace = document.createElement("a");
  enlace.className = "enlace";
  enlace.href = "/entrar#crear";
  enlace.target = "_blank";
  enlace.rel = "noopener";
  enlace.textContent = t("Créala en la web");
  nota.append(t("¿Aún no tienes cuenta?") + " ", enlace, " " + t("y vuelve aquí para entrar."));
  formEntrar.append(nota);
}
