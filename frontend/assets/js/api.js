// ============================================================================
// Readcrumbs · comunicación con el servidor
// ----------------------------------------------------------------------------
// Todas las peticiones a la API pasan por la función `pedir`. Así, cosas
// como el token CSRF o el tratamiento de errores están en un solo sitio.
//
// Recordatorio de cómo funciona la sesión:
//   - Al entrar, el servidor guarda una cookie de sesión marcada como
//     HttpOnly: el navegador la envía sola en cada petición, pero JavaScript
//     NO puede leerla. Si alguien consiguiera inyectar código en la página,
//     no podría robar la sesión.
//   - Además deja una cookie "csrf_token" que sí podemos leer. En cada
//     petición que cambia algo (POST, PUT, PATCH, DELETE) copiamos su valor
//     en la cabecera X-CSRF-Token. Otra web no puede leer nuestras cookies,
//     así que no puede fabricar esa cabecera: es la protección CSRF
//     ("double submit cookie").
// ============================================================================

import { enIngles, idioma, t } from "./i18n.js";

// Error con el código HTTP (401, 404...) y el mensaje que envía el servidor.
export class ErrorApi extends Error {
  constructor(estado, mensaje, campos = {}) {
    super(mensaje);
    this.estado = estado;
    this.campos = campos; // { nombreDelCampo: "mensaje" } en errores 422
  }
}

// Lee una cookie por su nombre. document.cookie es un texto del tipo
// "a=1; csrf_token=abc; b=2".
function leerCookie(nombre) {
  for (const trozo of document.cookie.split(";")) {
    const [clave, ...valor] = trozo.trim().split("=");
    if (clave === nombre) return decodeURIComponent(valor.join("="));
  }
  return null;
}

// Traduce los errores de validación de FastAPI (código 422) a un mensaje
// por campo. FastAPI los envía como una lista: [{loc: ["body", "email"], msg}].
function erroresDeValidacion(detalle) {
  const campos = {};
  for (const error of detalle) {
    const campo = Array.isArray(error.loc) ? error.loc[error.loc.length - 1] : "general";
    campos[campo] = enIngles ? (error.msg || "Invalid value.") : t("Valor no válido.");
  }
  return campos;
}

const METODOS_QUE_CAMBIAN = new Set(["POST", "PUT", "PATCH", "DELETE"]);

// Hace una petición y devuelve el JSON de la respuesta (o null si no hay).
export async function pedir(ruta, { metodo = "GET", datos } = {}) {
  // X-Idioma: el servidor escribe sus mensajes en tu idioma (ver backend/app/i18n.py).
  const cabeceras = { Accept: "application/json", "X-Idioma": idioma };
  const opciones = { method: metodo, headers: cabeceras, credentials: "same-origin" };

  if (datos !== undefined) {
    cabeceras["Content-Type"] = "application/json";
    opciones.body = JSON.stringify(datos);
  }
  if (METODOS_QUE_CAMBIAN.has(metodo)) {
    const token = leerCookie("csrf_token");
    if (token) cabeceras["X-CSRF-Token"] = token;
  }

  let respuesta;
  try {
    respuesta = await fetch(ruta, opciones);
  } catch {
    throw new ErrorApi(0, t("No hay conexión con Readcrumbs. Revisa tu internet e inténtalo de nuevo."));
  }

  // 204 = "todo bien, pero no hay contenido que devolver".
  if (respuesta.status === 204) return null;

  let cuerpo = null;
  const tipo = respuesta.headers.get("Content-Type") || "";
  if (tipo.includes("application/json")) {
    cuerpo = await respuesta.json().catch(() => null);
  }

  if (!respuesta.ok) {
    const detalle = cuerpo && cuerpo.detail;
    if (Array.isArray(detalle)) {
      const campos = erroresDeValidacion(detalle);
      throw new ErrorApi(respuesta.status, t("Revisa los campos marcados."), campos);
    }
    throw new ErrorApi(respuesta.status, typeof detalle === "string" ? detalle : mensajePorDefecto(respuesta.status));
  }
  if (enIngles) tituloEnIngles(cuerpo);
  return cuerpo;
}

// Con la app en inglés, cada libro que trae title_en (su título en una
// edición inglesa) lo enseña en vez del español. Recorremos la respuesta
// entera una vez, aquí, y así ninguna pantalla tiene que acordarse.
function tituloEnIngles(valor) {
  if (Array.isArray(valor)) {
    valor.forEach(tituloEnIngles);
  } else if (valor && typeof valor === "object") {
    if (typeof valor.title_en === "string" && valor.title_en) valor.title = valor.title_en;
    Object.values(valor).forEach(tituloEnIngles);
  }
}

function mensajePorDefecto(estado) {
  if (estado === 401) return t("Tu sesión ha caducado. Vuelve a entrar.");
  if (estado === 403) return t("No tienes permiso para hacer eso.");
  if (estado === 404) return t("No se ha encontrado.");
  if (estado === 429) return t("Demasiados intentos seguidos. Espera unos minutos.");
  if (estado >= 500) return t("Algo ha fallado en el servidor. Inténtalo dentro de un rato.");
  return t("No se ha podido completar la acción.");
}

// Atajos con nombre para cada operación de la API. --------------------------
// `e` codifica un trozo de la dirección (por si un nombre lleva espacios o
// símbolos) y `consulta` monta los parámetros "?period=semana&genre=...".

const e = encodeURIComponent;

function consulta(parametros) {
  const limpios = Object.entries(parametros).filter(([, valor]) => valor !== undefined && valor !== null && valor !== "");
  return limpios.length ? "?" + new URLSearchParams(limpios).toString() : "";
}

// La zona horaria del navegador ("Europe/Madrid"): el servidor la usa
// para saber qué día es "hoy" para ti (rachas, diario...).
const zona = Intl.DateTimeFormat().resolvedOptions().timeZone;

export const cuenta = {
  yo: () => pedir("/api/auth/me"),
  entrar: (email, password) => pedir("/api/auth/login", { metodo: "POST", datos: { email, password, time_zone: zona } }),
  crear: (datos) => pedir("/api/auth/signup", { metodo: "POST", datos: { ...datos, time_zone: zona } }),
  salir: () => pedir("/api/auth/logout", { metodo: "POST" }),
  cambiar: (datos) => pedir("/api/auth/me", { metodo: "PATCH", datos }),
  usuarioLibre: (usuario) => pedir("/api/auth/username-available" + consulta({ username: usuario })),
  cambiarContrasena: (actual, nueva) => pedir("/api/auth/password", { metodo: "POST", datos: { current_password: actual, new_password: nueva } }),
  borrar: (password) => pedir("/api/auth/me", { metodo: "DELETE", datos: { password } }),
  zona,
};

export const libros = {
  listar: () => pedir("/api/books"),
  crear: (datos) => pedir("/api/books", { metodo: "POST", datos }),
  cambiar: (id, datos) => pedir(`/api/books/${e(id)}`, { metodo: "PATCH", datos }),
  progreso: (id, pagina, minutos) => pedir(`/api/books/${e(id)}/progress`, { metodo: "POST", datos: { page: pagina, minutes: minutos || null } }),
  releer: (id) => pedir(`/api/books/${e(id)}/reread`, { metodo: "POST" }),
  guardarResena: (id, texto, spoiler) => pedir(`/api/books/${e(id)}/review`, { metodo: "PUT", datos: { body: texto, spoiler } }),
  borrar: (id) => pedir(`/api/books/${e(id)}`, { metodo: "DELETE" }),
};

// Traer tus libros de otra app (ver goodreads.js y backend/app/routes/imports.py).
export const importar = {
  goodreads: (filas) => pedir("/api/import/goodreads", { metodo: "POST", datos: { rows: filas } }),
};

export const catalogo = {
  // Lo más leído y las etiquetas: datos de Open Library (ver backend/app/openlibrary.py).
  loMasLeido: (periodo, cuantos = 7) => pedir("/api/trending" + consulta({ period: periodo, limit: cuantos })),
  etiquetas: () => pedir("/api/subjects"),
  librosDeEtiqueta: (slug, orden) => pedir(`/api/subjects/${e(slug)}/books` + consulta({ order: orden })),
  // El ranking con las notas de Readcrumbs (para cuando haya muchas cuentas).
  ranking: (periodo, genero) => pedir("/api/rankings" + consulta({ period: periodo, genre: genero })),
  generos: () => pedir("/api/genres"),
  animos: () => pedir("/api/moods"),
  librosDeAnimo: (slug) => pedir(`/api/moods/${e(slug)}/books`),
  ficha: (id) => pedir(`/api/catalog/${e(id)}`),
  // La sinopsis en el idioma de la web, de Google Books (ver backend/app/googlebooks.py).
  sinopsis: (id) => pedir(`/api/catalog/${e(id)}/synopsis`),
};

export const cifras = {
  resumen: () => pedir("/api/summary"),
  reto: (anio, meta) => pedir("/api/goal", { metodo: "PUT", datos: { year: anio, goal: meta } }),
  anio: (anio) => pedir(`/api/year/${e(anio)}`),
};

export const diario = {
  mes: (mes) => pedir("/api/journal" + consulta({ month: mes })),
  escribir: (datos) => pedir("/api/journal", { metodo: "POST", datos }),
  borrar: (id) => pedir(`/api/journal/${e(id)}`, { metodo: "DELETE" }),
  citas: (libro) => pedir("/api/journal/quotes" + consulta({ book_id: libro })),
};

export const colecciones = {
  listar: () => pedir("/api/collections"),
  ver: (id) => pedir(`/api/collections/${e(id)}`),
  crear: (nombre) => pedir("/api/collections", { metodo: "POST", datos: { name: nombre } }),
  renombrar: (id, nombre) => pedir(`/api/collections/${e(id)}`, { metodo: "PATCH", datos: { name: nombre } }),
  borrar: (id) => pedir(`/api/collections/${e(id)}`, { metodo: "DELETE" }),
  meter: (id, libro) => pedir(`/api/collections/${e(id)}/books/${e(libro)}`, { metodo: "PUT" }),
  sacar: (id, libro) => pedir(`/api/collections/${e(id)}/books/${e(libro)}`, { metodo: "DELETE" }),
};

export const amigos = {
  pagina: () => pedir("/api/friends"),
  perfil: (usuario) => pedir(`/api/friends/${e(usuario)}`),
  buscar: (texto) => pedir("/api/users/search" + consulta({ q: texto })),
  solicitar: (usuario) => pedir("/api/friends/requests", { metodo: "POST", datos: { username: usuario } }),
  aceptar: (id) => pedir(`/api/friends/requests/${e(id)}/accept`, { metodo: "POST" }),
  quitar: (id) => pedir(`/api/friends/${e(id)}`, { metodo: "DELETE" }),
  actividad: (limite = 30) => pedir("/api/activity" + consulta({ limit: limite })),
  meGusta: (id, si) => pedir(`/api/activity/${e(id)}/like`, { metodo: si ? "PUT" : "DELETE" }),
  empezarRacha: (amigo, libro) => pedir("/api/streaks", { metodo: "POST", datos: { friend_id: amigo, book_id: libro ?? null } }),
  dejarRacha: (id) => pedir(`/api/streaks/${e(id)}`, { metodo: "DELETE" }),
  recomendar: (amigo, libro, mensaje) => pedir("/api/recommendations", { metodo: "POST", datos: { friend_id: amigo, book_id: libro, message: mensaje } }),
  descartarRecomendacion: (id) => pedir(`/api/recommendations/${e(id)}`, { metodo: "DELETE" }),
};

export const paraTi = {
  todo: () => pedir("/api/for-you"),
  animo: (slug) => pedir(`/api/for-you/mood/${e(slug)}`),
  porqueTeGusto: () => pedir("/api/because-you-liked"),
  noMeInteresa: (libro) => pedir(`/api/for-you/dismiss/${e(libro)}`, { metodo: "PUT" }),
};
