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
    campos[campo] = error.msg || "Valor no válido.";
  }
  return campos;
}

const METODOS_QUE_CAMBIAN = new Set(["POST", "PUT", "PATCH", "DELETE"]);

// Hace una petición y devuelve el JSON de la respuesta (o null si no hay).
export async function pedir(ruta, { metodo = "GET", datos } = {}) {
  const cabeceras = { Accept: "application/json" };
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
    throw new ErrorApi(0, "No hay conexión con Readcrumbs. Revisa tu internet e inténtalo de nuevo.");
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
      throw new ErrorApi(respuesta.status, "Revisa los campos marcados.", campos);
    }
    throw new ErrorApi(respuesta.status, typeof detalle === "string" ? detalle : mensajePorDefecto(respuesta.status));
  }
  return cuerpo;
}

function mensajePorDefecto(estado) {
  if (estado === 401) return "Tu sesión ha caducado. Vuelve a entrar.";
  if (estado === 403) return "No tienes permiso para hacer eso.";
  if (estado === 404) return "No se ha encontrado.";
  if (estado === 429) return "Demasiados intentos seguidos. Espera unos minutos.";
  if (estado >= 500) return "Algo ha fallado en el servidor. Inténtalo dentro de un rato.";
  return "No se ha podido completar la acción.";
}

// Atajos con nombre para cada operación de la API. --------------------------

export const cuenta = {
  yo: () => pedir("/api/auth/me"),
  entrar: (email, password) => pedir("/api/auth/login", { metodo: "POST", datos: { email, password } }),
  crear: (datos) => pedir("/api/auth/signup", { metodo: "POST", datos }),
  salir: () => pedir("/api/auth/logout", { metodo: "POST" }),
  borrar: (password) => pedir("/api/auth/me", { metodo: "DELETE", datos: { password } }),
};

export const libros = {
  listar: () => pedir("/api/books"),
  crear: (datos) => pedir("/api/books", { metodo: "POST", datos }),
  cambiar: (id, datos) => pedir(`/api/books/${encodeURIComponent(id)}`, { metodo: "PATCH", datos }),
  guardarResena: (id, texto) => pedir(`/api/books/${encodeURIComponent(id)}/review`, { metodo: "PUT", datos: { body: texto } }),
  borrar: (id) => pedir(`/api/books/${encodeURIComponent(id)}`, { metodo: "DELETE" }),
  estadisticas: () => pedir("/api/stats"),
};
