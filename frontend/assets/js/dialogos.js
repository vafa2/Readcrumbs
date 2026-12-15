// ============================================================================
// Readcrumbs · ventanas de diálogo
// ----------------------------------------------------------------------------
// Las ventanitas que aparecen encima de la página: actualizar la página
// por la que vas, escribir en el diario, confirmar algo, poner el reto...
//
// Se crean con JavaScript cuando hacen falta y se borran al cerrarse, así
// no hay que repetir su HTML en cada página. Usan <dialog> y showModal():
// el navegador pone la capa difuminada de detrás, no deja que el foco del
// teclado se escape y las cierra con la tecla Esc.
// ============================================================================

import { amigos, cuenta, diario, libros } from "./api.js";
import { anunciarCambio, avatar, avisar, h, icono, tratarError } from "./ui.js";
import { t } from "./i18n.js";

let contador = 0;

// Crea y abre un diálogo. `cuerpo` es una lista de elementos.
export function crearDialogo({ titulo, cuerpo = [], clase = "" }) {
  const id = `dialogo-${++contador}`;
  const dialogo = h("dialog", { class: `dialogo ${clase}`.trim(), "aria-labelledby": id },
    h("div", { class: "dialogo__caja" },
      h("div", { class: "dialogo__cab" },
        h("h2", { id, text: titulo }),
        h("button", { type: "button", class: "cerrar", "aria-label": t("Cerrar"), on: { click: () => dialogo.close() } }, icono("cerrar")),
      ),
      cuerpo,
    ),
  );
  // Pulsar fuera de la caja (sobre la capa difuminada) también cierra.
  dialogo.addEventListener("click", (evento) => { if (evento.target === dialogo) dialogo.close(); });
  dialogo.addEventListener("close", () => dialogo.remove());
  document.body.append(dialogo);
  dialogo.showModal();
  return dialogo;
}

// Pone el botón en "ocupado" mientras dura una petición.
export async function ocupado(boton, tarea) {
  boton.setAttribute("aria-busy", "true");
  try {
    return await tarea();
  } finally {
    boton.removeAttribute("aria-busy");
  }
}


// ---------------------------------------------------------------------------
// Confirmar ("¿Seguro?")
// ---------------------------------------------------------------------------
export function confirmar({ titulo, texto, si = t("Sí"), no = t("Cancelar"), peligro = false }) {
  return new Promise((resolver) => {
    let respuesta = false;
    const dialogo = crearDialogo({
      titulo,
      cuerpo: [
        texto && h("p", { text: texto }),
        h("div", { class: "dialogo__acciones" },
          h("button", { type: "button", class: "boton boton--neutro", text: no, on: { click: () => dialogo.close() } }),
          h("button", { type: "button", class: `boton ${peligro ? "boton--peligro" : ""}`, text: si,
            on: { click: () => { respuesta = true; dialogo.close(); } } }),
        ),
      ],
    });
    dialogo.addEventListener("close", () => resolver(respuesta));
  });
}


// ---------------------------------------------------------------------------
// Pedir un texto o un número (nombre de colección, reto anual...)
// ---------------------------------------------------------------------------
export function pedirTexto({ titulo, etiqueta, valor = "", boton = t("Guardar"), tipo = "text", max = 60, ayuda }) {
  return new Promise((resolver) => {
    let respuesta = null;
    const campo = h("input", { class: "entrada", id: `campo-${contador + 1}`, type: tipo, value: valor, maxlength: tipo === "text" ? max : null,
      min: tipo === "number" ? 1 : null, max: tipo === "number" ? max : null, required: true, autocomplete: "off" });
    const formulario = h("form", { class: "campo", novalidate: true },
      h("label", { for: campo.id, text: etiqueta }), campo, ayuda && h("p", { class: "campo__ayuda", text: ayuda }),
      h("div", { class: "dialogo__acciones" }, h("button", { class: "boton", type: "submit", text: boton })),
    );
    formulario.addEventListener("submit", (evento) => {
      evento.preventDefault();
      if (!campo.value.trim()) return campo.focus();
      respuesta = campo.value.trim();
      dialogo.close();
    });
    const dialogo = crearDialogo({ titulo, cuerpo: [formulario] });
    dialogo.addEventListener("close", () => resolver(respuesta));
    campo.select();
  });
}


// ---------------------------------------------------------------------------
// Actualizar página
// ---------------------------------------------------------------------------
// `entrada` es una fila de tu biblioteca (book_id, title, pages, current_page...).
export function actualizarPagina(entrada) {
  const total = entrada.pages;
  const pagina = h("input", { class: "entrada", id: "progreso-pagina", type: "number", inputmode: "numeric", min: 0, max: total || null,
    value: entrada.current_page ?? 0, required: true });
  const minutos = h("input", { class: "entrada", id: "progreso-minutos", type: "number", inputmode: "numeric", min: 1, max: 1440, placeholder: t("Opcional") });
  const aviso = h("p", { class: "aviso", role: "alert" });
  const boton = h("button", { class: "boton", type: "submit", text: t("Guardar") });

  const formulario = h("form", { novalidate: true, class: "dialogo__caja-interior" },
    h("div", { class: "dos-campos" },
      h("div", { class: "campo" }, h("label", { for: "progreso-pagina", text: t("Voy por la página") }), pagina,
        total && h("p", { class: "campo__ayuda", text: t("de {total}", { total }) })),
      h("div", { class: "campo" }, h("label", { for: "progreso-minutos", text: t("Minutos leídos hoy") }), minutos),
    ),
    aviso,
    h("div", { class: "dialogo__acciones" }, boton),
  );

  const dialogo = crearDialogo({ titulo: entrada.title, cuerpo: [formulario] });
  pagina.select();

  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    const numero = Number(pagina.value);
    if (!Number.isInteger(numero) || numero < 0 || (total && numero > total)) {
      aviso.textContent = total ? t("Escribe un número entre 0 y {total}.", { total }) : t("Escribe un número de página.");
      return pagina.focus();
    }
    try {
      const nueva = await ocupado(boton, () => libros.progreso(entrada.book_id, numero, Number(minutos.value) || null));
      anunciarCambio("libro", { entrada: nueva });
      if (total && numero >= total && nueva.status !== "leido") {
        // Ha llegado al final: le proponemos marcarlo como leído.
        formulario.replaceWith(h("div", { class: "fin-libro" },
          h("p", { text: t("¡Has llegado a la última página! ¿Lo marcamos como leído?") }),
          h("div", { class: "dialogo__acciones" },
            h("button", { class: "boton boton--neutro", type: "button", text: t("Todavía no"), on: { click: () => dialogo.close() } }),
            h("button", { class: "boton", type: "button", text: t("Sí, terminado"), on: { click: async (ev) => {
              const terminada = await ocupado(ev.currentTarget, () => libros.cambiar(entrada.book_id, { status: "leido" })).catch(tratarError);
              if (!terminada) return;
              anunciarCambio("libro", { entrada: terminada });
              dialogo.close();
              avisar(t("¡Terminado! Ponle nota a «{titulo}».", { titulo: terminada.title }));
              const { abrirFicha } = await import("./ficha.js");
              abrirFicha(terminada.book_id);
            } } }),
          ),
        ));
        return;
      }
      dialogo.close();
      avisar(t("Página {n} apuntada. ¡Una miga más!", { n: numero }));
    } catch (error) {
      aviso.textContent = error.message;
    }
  });
}


// ---------------------------------------------------------------------------
// Escribir en el diario: una nota o una cita
// ---------------------------------------------------------------------------
// `libro` puede ser null (nota suelta) o { book_id/id, title }.
// `opciones` = lista de tus libros para elegir (si no viene un libro fijo).
export function anotar({ libro = null, tipo = "nota", opciones = [] } = {}) {
  let tipoActual = tipo;
  const texto = h("textarea", { class: "entrada", id: "anotar-texto", maxlength: 5000, required: true });
  const pagina = h("input", { class: "entrada", id: "anotar-pagina", type: "number", inputmode: "numeric", min: 1, placeholder: t("Opcional") });
  const etiqueta = h("label", { for: "anotar-texto" });
  const aviso = h("p", { class: "aviso", role: "alert" });
  const boton = h("button", { class: "boton", type: "submit", text: t("Guardar en el diario") });

  let selector = null;
  if (!libro) {
    selector = h("select", { class: "entrada", id: "anotar-libro" },
      h("option", { value: "", text: t("Ninguno (nota suelta)") }),
      opciones.map((o) => h("option", { value: o.book_id, text: o.title })),
    );
    // Si estás leyendo algo, lo más probable es que la nota sea de ese libro.
    if (opciones[0]?.status === "leyendo") selector.value = String(opciones[0].book_id);
  }

  const segmentos = h("div", { class: "segmentos", role: "group", "aria-label": "Qué quieres guardar" });
  const pintarTipo = () => {
    for (const b of segmentos.children) b.setAttribute("aria-pressed", String(b.dataset.tipo === tipoActual));
    etiqueta.textContent = tipoActual === "cita" ? t("La cita, tal cual") : t("Lo que quieras recordar");
    texto.placeholder = tipoActual === "cita" ? t("«Copia aquí la frase que te ha gustado»") : t("Qué te está pareciendo, qué te ha hecho pensar…");
  };
  for (const [valor, nombre, dibujo] of [["nota", t("Nota"), "lapiz"], ["cita", t("Cita"), "comillas"]]) {
    segmentos.append(h("button", { type: "button", data: { tipo: valor }, on: { click: () => { tipoActual = valor; pintarTipo(); } } },
      icono(dibujo), nombre));
  }
  pintarTipo();

  const formulario = h("form", { novalidate: true, class: "dialogo__caja-interior" },
    segmentos,
    selector && h("div", { class: "campo" }, h("label", { for: "anotar-libro", text: t("De qué libro") }), selector),
    h("div", { class: "campo" }, etiqueta, texto),
    h("div", { class: "campo campo--corto" }, h("label", { for: "anotar-pagina", text: t("Página") }), pagina),
    aviso,
    h("div", { class: "dialogo__acciones" }, boton),
  );
  const dialogo = crearDialogo({ titulo: libro ? libro.title : t("Escribir en el diario"), cuerpo: [formulario] });
  texto.focus();

  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    if (!texto.value.trim()) {
      aviso.textContent = t("Escribe algo antes de guardar.");
      return texto.focus();
    }
    const datos = {
      kind: tipoActual,
      body: texto.value.trim(),
      book_id: libro ? (libro.book_id ?? libro.id) : (Number(selector.value) || null),
      page: Number(pagina.value) || null,
    };
    try {
      await ocupado(boton, () => diario.escribir(datos));
      anunciarCambio("diario", {});
      dialogo.close();
      avisar(tipoActual === "cita" ? t("Cita guardada en tu diario.") : t("Guardado en tu diario."));
    } catch (error) {
      aviso.textContent = error.message;
    }
  });
}


// ---------------------------------------------------------------------------
// Recomendar un libro a un amigo
// ---------------------------------------------------------------------------
export async function recomendar(libro) {
  let datos;
  try {
    datos = await amigos.pagina();
  } catch (error) {
    return tratarError(error);
  }
  if (!datos.friends.length) {
    return crearDialogo({ titulo: t("Recomendar"), cuerpo: [
      h("p", { text: t("Todavía no tienes amigos en Readcrumbs. Búscalos por su nombre de usuario en la pestaña Amigos.") }),
      h("div", { class: "dialogo__acciones" }, h("a", { class: "boton", href: "/amigos", text: t("Ir a Amigos") })),
    ] });
  }
  let elegido = null;
  const lista = h("div", { class: "elegir-amigo", role: "group", "aria-label": t("A quién") });
  for (const amigo of datos.friends) {
    lista.append(h("button", { type: "button", class: "chip", "aria-pressed": "false", data: { id: amigo.id },
      on: { click: (ev) => {
        elegido = amigo.id;
        for (const b of lista.children) b.setAttribute("aria-pressed", String(b === ev.currentTarget));
      } } }, avatar(amigo, "22px"), amigo.display_name));
  }
  const mensaje = h("textarea", { class: "entrada", id: "recomendar-mensaje", maxlength: 280, placeholder: t("¿Por qué le va a gustar? (opcional)") });
  const aviso = h("p", { class: "aviso", role: "alert" });
  const boton = h("button", { class: "boton", type: "submit", text: t("Recomendar") });
  const formulario = h("form", { novalidate: true, class: "dialogo__caja-interior" },
    h("p", { class: "campo__etiqueta", text: t("¿A quién?") }), lista,
    h("div", { class: "campo" }, h("label", { for: "recomendar-mensaje", text: t("Unas palabras") }), mensaje),
    aviso, h("div", { class: "dialogo__acciones" }, boton),
  );
  const dialogo = crearDialogo({ titulo: t("Recomendar «{titulo}»", { titulo: libro.title }), cuerpo: [formulario] });
  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    if (!elegido) { aviso.textContent = t("Elige a quién se lo recomiendas."); return; }
    try {
      await ocupado(boton, () => amigos.recomendar(elegido, libro.id ?? libro.book_id, mensaje.value.trim() || null));
      dialogo.close();
      avisar(t("Recomendación enviada."));
    } catch (error) {
      aviso.textContent = error.message;
    }
  });
}


// ---------------------------------------------------------------------------
// Borrar la cuenta
// ---------------------------------------------------------------------------
export function borrarCuenta() {
  const clave = h("input", { class: "entrada", id: "borrar-clave", type: "password", autocomplete: "current-password", required: true });
  const aviso = h("p", { class: "aviso", role: "alert" });
  const boton = h("button", { class: "boton boton--peligro", type: "submit", text: t("Borrar mi cuenta para siempre") });
  const formulario = h("form", { novalidate: true, class: "dialogo__caja-interior" },
    h("p", { text: t("Se borrará todo al momento: tu biblioteca, tu diario, tus notas y reseñas, tus amigos y tus rachas. No se puede deshacer.") }),
    h("p", { class: "campo__ayuda" }, t("Si quieres guardar una copia, antes") + " ", h("a", { class: "enlace", href: "/api/auth/export", download: "", text: t("descarga tus datos") }), "."),
    h("div", { class: "campo" }, h("label", { for: "borrar-clave", text: t("Escribe tu contraseña para confirmar") }), clave),
    aviso, h("div", { class: "dialogo__acciones" }, boton),
  );
  crearDialogo({ titulo: t("Borrar tu cuenta"), cuerpo: [formulario] });
  clave.focus();
  formulario.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    if (!clave.value) { aviso.textContent = t("Escribe tu contraseña."); return clave.focus(); }
    try {
      await ocupado(boton, () => cuenta.borrar(clave.value));
      location.replace("/");
    } catch (error) {
      aviso.textContent = error.message;
    }
  });
}

