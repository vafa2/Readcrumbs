// ============================================================================
// Readcrumbs · Amigos
// ----------------------------------------------------------------------------
//   · Arriba, un aro por amigo con la portada de lo que está leyendo
//     (al pulsarlo se abre su perfil, con sus baldas).
//   · Rachas: días seguidos en los que habéis leído los dos.
//   · Actividad: qué terminan, empiezan, reseñan o te recomiendan.
//   · Al lado: con quién coincides más y lo más leído entre tus amigos.
// ============================================================================

import { amigos, libros } from "./api.js";
import { balda, botonQuieroLeer } from "./acciones.js";
import { abrirAnadir } from "./anadir.js";
import { actualizarPagina, confirmar, crearDialogo } from "./dialogos.js";
import { iniciar } from "./marco.js";
import {
  $, DIAS_CORTOS, avatar, avisar, h, hace, hoyISO, icono, leerFecha, migas, plural, portada, tratarError, vacio,
} from "./ui.js";

const estado = { yo: null, pagina: null, actividad: [], misLibros: [], rachaElegida: null, cuantos: 8 };

arrancar();

async function arrancar() {
  const yo = await iniciar({ pagina: "amigos" });
  if (!yo) return;
  estado.yo = yo;
  $("#buscar-amigos").addEventListener("click", buscarAmigos);
  await cargar();
  // Si actualizas la página de un libro (por ejemplo, desde "Te toca a ti"),
  // la racha cambia: volvemos a pedirlo todo.
  document.addEventListener("readcrumbs:cambio", () => cargar());

  // /amigos?amigo=marta abre directamente el perfil de Marta.
  const amigo = new URLSearchParams(location.search).get("amigo");
  if (amigo) abrirPerfil(amigo);
}

async function cargar() {
  try {
    [estado.pagina, estado.actividad, estado.misLibros] = await Promise.all([amigos.pagina(), amigos.actividad(40), libros.listar()]);
  } catch (error) {
    $("#actividad").replaceChildren(vacio(error.message));
    return;
  }
  pintarCabecera();
  pintarHistorias();
  pintarSolicitudes();
  pintarRachas();
  pintarActividad();
  pintarCoincides();
  pintarPopulares();
}

function pintarCabecera() {
  const { friends, streaks } = estado.pagina;
  const activas = streaks.filter((r) => r.days > 0).length;
  $("#cuantos").textContent = friends.length
    ? `${plural(friends.length, "amigo", "amigos")} · ${plural(activas, "racha activa", "rachas activas")}`
    : "Todavía sin amigos";
}


// ---------------------------------------------------------------------------
// Historias: un aro por amigo
// ---------------------------------------------------------------------------
// El aro es de color corteza si ha leído en los últimos días (active) y
// gris si no. La portada pequeña es lo que está leyendo ahora.
function pintarHistorias() {
  const lista = $("#historias");
  const { friends } = estado.pagina;
  if (!friends.length) {
    lista.replaceChildren(h("li", { class: "historias__vacio" },
      vacio("Aún no tienes amigos en Readcrumbs. **Búscalos por su nombre de usuario** y mándales una solicitud.",
        h("button", { type: "button", class: "boton", text: "Buscar amigos", on: { click: buscarAmigos } }))));
    return;
  }
  // Primero los que están leyendo ahora mismo.
  const ordenados = [...friends].sort((a, b) => Number(b.active) - Number(a.active));
  lista.replaceChildren(...ordenados.map((amigo) => h("li", {},
    h("button", { type: "button", class: `historia${amigo.active ? " historia--activa" : ""}`, on: { click: () => abrirPerfil(amigo.username) },
      "aria-label": `${amigo.display_name}${amigo.reading ? `, leyendo ${amigo.reading.title}` : ""}` },
      h("span", { class: "historia__aro" },
        avatar(amigo, "74px"),
        amigo.reading ? portada(amigo.reading, { clase: "historia__libro" }) : null,
      ),
      h("span", { class: "historia__nombre", text: amigo.display_name }),
    ),
  )));
}


// ---------------------------------------------------------------------------
// Solicitudes que te han llegado
// ---------------------------------------------------------------------------
function pintarSolicitudes() {
  const { pending_in: recibidas } = estado.pagina;
  $("#solicitudes").hidden = recibidas.length === 0;
  $("#solicitudes-lista").replaceChildren(...recibidas.map((persona) => h("li", { class: "solicitud" },
    avatar(persona, "40px"),
    h("p", {}, h("b", { text: persona.display_name }), h("span", { text: ` @${persona.username} · ${hace(persona.created_at)}` })),
    h("div", { class: "solicitud__botones" },
      h("button", { type: "button", class: "boton boton--pequeno", text: "Aceptar", on: { click: async () => {
        try {
          await amigos.aceptar(persona.id);
          avisar(`${persona.display_name} y tú ya sois amigos.`);
          cargar();
        } catch (error) { tratarError(error); }
      } } }),
      h("button", { type: "button", class: "boton boton--pequeno boton--neutro", text: "Ahora no", on: { click: async () => {
        try {
          await amigos.quitar(persona.id);
          cargar();
        } catch (error) { tratarError(error); }
      } } }),
    ),
  )));
}


// ---------------------------------------------------------------------------
// Rachas
// ---------------------------------------------------------------------------
function pintarRachas() {
  const { streaks, friends } = estado.pagina;
  const principal = $("#racha-principal");
  const lista = $("#rachas-lista");
  // La racha grande es la que hayas elegido; si no, la más larga.
  const ordenadas = [...streaks].sort((a, b) => b.days - a.days);
  const elegida = ordenadas.find((r) => r.id === estado.rachaElegida) || ordenadas[0];

  if (!elegida) {
    principal.replaceChildren(h("div", { class: "panel-verde racha racha--vacia" },
      h("p", { class: "racha__quien", text: "Rachas de lectura" }),
      h("p", { class: "racha__explica", text: "Elige a un amigo y empezad una racha: cada día que leáis los dos, una miga más. Si un día no lee ninguno, vuelve a empezar." }),
    ));
  } else {
    principal.replaceChildren(rachaGrande(elegida));
  }

  // Debajo: las demás rachas y amigos con los que aún no tienes.
  const conRacha = new Set(streaks.map((r) => r.friend_id));
  const filas = ordenadas.filter((r) => r !== elegida).map((racha) => h("li", {},
    h("button", { type: "button", class: "fila-racha", on: { click: () => { estado.rachaElegida = racha.id; pintarRachas(); } } },
      avatar(racha.friend, "44px"),
      h("span", { class: "fila-racha__textos" },
        h("b", { text: racha.friend.display_name }),
        h("span", { text: [racha.book?.title, racha.last_both ? `leísteis ${cuando(racha.last_both)}` : "aún sin días juntos"].filter(Boolean).join(" · ") }),
      ),
      h("span", { class: "fila-racha__dias", "aria-label": plural(racha.days, "día", "días") }, h("span", { class: "miga" }), h("b", { text: racha.days })),
    ),
  ));
  const sugeridos = friends.filter((a) => !conRacha.has(a.id) && a.active).slice(0, 3);
  for (const amigo of sugeridos) {
    filas.push(h("li", { class: "fila-racha" },
      avatar(amigo, "44px"),
      h("span", { class: "fila-racha__textos" },
        h("b", { text: amigo.display_name }),
        h("span", { text: amigo.reading ? `Está leyendo ${amigo.reading.title}` : "Ha leído estos días" }),
      ),
      h("button", { type: "button", class: "boton boton--suave boton--pequeno", text: "Empezar racha", on: { click: (ev) => empezarRacha(amigo, null, ev.currentTarget) } }),
    ));
  }
  lista.replaceChildren(...filas);
}

function rachaGrande(racha) {
  const libro = racha.book;
  return h("article", { class: "panel-verde racha" },
    h("div", { class: "racha__arriba" },
      h("div", {},
        h("p", { class: "racha__quien" },
          h("span", { class: "avatares" }, avatar(estado.yo, "26px"), avatar(racha.friend, "26px")),
          `Tu racha con ${racha.friend.display_name}`),
        h("p", { class: "racha__dias" }, h("b", { text: racha.days }), h("span", { text: racha.days === 1 ? "día seguido" : "días seguidos" })),
        libro ? h("p", { class: "racha__libro" }, "Leyendo a la vez", h("b", { text: libro.title })) : h("p", { class: "racha__libro", text: "Cada uno con su libro" }),
      ),
      libro ? h("button", { type: "button", class: "racha__portada", data: { libro: libro.id }, "aria-label": `Ficha de ${libro.title}` }, portada(libro)) : null,
    ),
    semana(racha.week),
    aviso(racha),
  );
}

// Los 7 últimos días: miga llena si leísteis los dos, media si solo uno.
// El de hoy va dentro de un aro punteado.
function semana(dias) {
  return h("ol", { class: "semana", "aria-label": "Los últimos 7 días" }, dias.map((dia) => {
    const fecha = leerFecha(dia.day);
    const letra = dia.today ? "Hoy" : DIAS_CORTOS[(fecha.getDay() + 6) % 7];
    const miga = h("span", { class: `miga${dia.both ? "" : dia.me || dia.them ? " medio" : " miga--vacia"}` });
    const quien = dia.both ? "los dos" : dia.me ? "solo tú" : dia.them ? "solo tu amigo" : "nadie";
    return h("li", { class: dia.today ? "hoy" : "", "aria-label": `${letra}: ${quien}` },
      dia.today ? h("span", { class: "anillo-hoy" }, dia.me || dia.them ? miga : null) : miga,
      h("span", { text: letra, "aria-hidden": "true" }),
    );
  }));
}

function aviso(racha) {
  const nombre = racha.friend.display_name;
  let texto;
  let toca = true;
  if (racha.me_today && racha.them_today) { texto = "Hoy ya habéis leído los dos. ¡Una miga más!"; toca = false; }
  else if (racha.me_today) { texto = `Tú ya has leído hoy. Le toca a ${nombre}.`; toca = false; }
  else if (racha.them_today) texto = `${nombre} ya ha leído hoy`;
  else texto = "Hoy aún no ha leído ninguno";
  return h("p", { class: "racha__aviso" }, h("span", { text: texto }),
    toca ? h("button", { type: "button", text: "Te toca a ti", on: { click: () => meTocaLeer(racha) } }) : null);
}

// "Te toca a ti": abre "¿Por qué página vas?" del libro de la racha (o del
// que estés leyendo). Al guardar, la página se recarga sola.
function meTocaLeer(racha) {
  const mios = estado.misLibros;
  const entrada = (racha.book && mios.find((l) => l.book_id === racha.book.id && l.status !== "leido"))
    || mios.filter((l) => l.status === "leyendo").sort((a, b) => (b.updated_at || "").localeCompare(a.updated_at || ""))[0];
  if (entrada) actualizarPagina(entrada);
  else if (racha.book) abrirAnadir({ texto: racha.book.title });
  else location.assign("/biblioteca");
}

async function empezarRacha(amigo, libroId, boton) {
  if (boton) boton.disabled = true;
  try {
    await amigos.empezarRacha(amigo.id, libroId);
    avisar(`Racha empezada con ${amigo.display_name}. Cada día que leáis los dos, una miga más.`);
    cargar();
  } catch (error) {
    if (boton) boton.disabled = false;
    tratarError(error);
  }
}

// "ayer", "hoy", "el 3 de diciembre"
function cuando(iso) {
  const dias = Math.round((leerFecha(hoyISO()) - leerFecha(iso)) / 86400000);
  if (dias <= 0) return "hoy";
  if (dias === 1) return "ayer";
  return `hace ${dias} días`;
}


// ---------------------------------------------------------------------------
// Actividad
// ---------------------------------------------------------------------------
const VERBOS = {
  termina: "terminó",
  empieza: "empezó",
  quiere: "quiere leer",
  abandona: "dejó",
  relee: "vuelve a leer",
  resena: "escribió sobre",
  recomienda: "te recomienda",
};

function pintarActividad() {
  const lista = $("#actividad");
  lista.removeAttribute("aria-busy");
  if (!estado.actividad.length) {
    lista.replaceChildren(h("li", {}, vacio("Cuando tus amigos empiecen, terminen o reseñen libros, lo verás aquí.")));
    return;
  }
  // Enseñamos 8 y el resto con "Ver más", para que la página no sea eterna.
  const visibles = estado.actividad.slice(0, estado.cuantos).map(entradaActividad);
  if (estado.actividad.length > estado.cuantos) {
    visibles.push(h("li", { class: "actividad__mas" }, h("button", { type: "button", class: "boton boton--neutro", text: "Ver más actividad",
      on: { click: () => { estado.cuantos += 8; pintarActividad(); } } })));
  }
  lista.replaceChildren(...visibles);
}

function entradaActividad(e) {
  const quien = h("b", { text: e.user.display_name });
  let frase;
  if (e.kind === "coleccion") frase = [quien, " creó la colección ", h("b", { text: e.detail || "" })];
  else frase = [quien, ` ${VERBOS[e.kind] || ""} `, e.book ? h("button", { type: "button", class: "actividad__libro", data: { libro: e.book.id }, text: e.book.title }) : ""];

  const nota_ = e.kind === "termina" && e.rating ? migas(e.rating, { tamano: "11px" }) : null;
  const texto = (e.kind === "resena" || e.kind === "recomienda") && e.detail ? `«${e.detail}»` : null;

  const botones = [];
  if (e.kind !== "recomienda") botones.push(botonMeGusta(e));
  if (e.book && !e.my_status) botones.push(botonQuieroLeer(e.book, { clase: "boton boton--suave boton--pequeno" }));
  if (e.book && e.my_status === "quiero_leer" && e.kind === "quiere") {
    botones.push(h("button", { type: "button", class: "boton boton--suave boton--pequeno", text: "Leerlo juntos",
      on: { click: (ev) => empezarRacha(e.user, e.book.id, ev.currentTarget) } }));
  }

  return h("li", { class: "actividad__item" },
    h("button", { type: "button", class: "actividad__avatar", "aria-label": `Perfil de ${e.user.display_name}`, on: { click: () => abrirPerfil(e.user.username) } }, avatar(e.user, "46px")),
    h("div", { class: "actividad__textos" },
      h("p", { class: "actividad__frase" }, ...frase, nota_ ? " " : null, nota_),
      h("p", { class: "actividad__detalle" }, texto ? h("span", { class: "actividad__cita", text: texto }) : null, texto ? " · " : null, hace(e.created_at)),
      botones.length ? h("div", { class: "actividad__botones" }, ...botones) : null,
    ),
    e.book ? h("button", { type: "button", class: "actividad__portada", data: { libro: e.book.id }, tabindex: "-1", "aria-hidden": "true" }, portada(e.book)) : null,
  );
}

function botonMeGusta(e) {
  const boton = h("button", { type: "button", class: "boton boton--suave boton--pequeno me-gusta", "aria-pressed": String(e.liked) });
  const pintar = () => {
    boton.replaceChildren(icono("corazon"), e.likes ? `Me gusta · ${e.likes}` : "Me gusta");
    boton.setAttribute("aria-pressed", String(e.liked));
  };
  boton.addEventListener("click", async () => {
    // Cambiamos el botón al momento y, si el servidor falla, lo dejamos como estaba.
    e.liked = !e.liked;
    e.likes += e.liked ? 1 : -1;
    pintar();
    try {
      await amigos.meGusta(e.id, e.liked);
    } catch (error) {
      e.liked = !e.liked;
      e.likes += e.liked ? 1 : -1;
      pintar();
      tratarError(error);
    }
  });
  pintar();
  return boton;
}


// ---------------------------------------------------------------------------
// Al lado: afinidad y lo más leído
// ---------------------------------------------------------------------------
function pintarCoincides() {
  const amigosConLibros = estado.pagina.friends.filter((a) => a.common > 0).sort((a, b) => b.affinity - a.affinity).slice(0, 5);
  $("#coincides").hidden = amigosConLibros.length === 0;
  $("#coincides-lista").replaceChildren(...amigosConLibros.map((amigo) => h("li", {},
    h("button", { type: "button", class: "coincide", on: { click: () => abrirPerfil(amigo.username) } },
      avatar(amigo, "42px"),
      h("span", { class: "coincide__nombre", text: amigo.display_name }),
      h("b", { class: "coincide__pct", text: `${amigo.affinity} %` }),
      h("span", { class: "barra-afinidad", vars: { "--ancho": `${amigo.affinity}%` }, title: `${plural(amigo.common, "libro", "libros")} en común` }),
    ),
  )));
}

function pintarPopulares() {
  const { popular } = estado.pagina;
  $("#populares").hidden = popular.length === 0;
  $("#populares-lista").replaceChildren(...popular.map(({ book, friends }) => h("li", {},
    h("button", { type: "button", class: "popular", data: { libro: book.id } },
      portada(book),
      h("span", {}, h("b", { text: book.title }), h("span", { class: "popular__cuantos", text: plural(friends, "amigo", "amigos") })),
    ),
  )));
}


// ---------------------------------------------------------------------------
// Buscar amigos
// ---------------------------------------------------------------------------
function buscarAmigos() {
  const entrada = h("input", { class: "entrada", type: "search", id: "buscar-gente", placeholder: "Nombre o @usuario", autocomplete: "off", minlength: 2 });
  const resultados = h("ul", { class: "gente", "aria-live": "polite" });
  const dialogo = crearDialogo({
    titulo: "Buscar amigos",
    cuerpo: [
      h("label", { class: "solo-lector", for: "buscar-gente", text: "Nombre o usuario" }),
      entrada,
      h("p", { class: "campo__ayuda", text: "Busca por su nombre de usuario. Nunca enseñamos el correo de nadie." }),
      resultados,
    ],
  });
  let espera;
  entrada.addEventListener("input", () => {
    clearTimeout(espera);
    const texto = entrada.value.trim();
    if (texto.length < 2) { resultados.replaceChildren(); return; }
    // Esperamos 300 ms sin teclear antes de preguntar al servidor.
    espera = setTimeout(async () => {
      try {
        const gente = await amigos.buscar(texto);
        resultados.replaceChildren(...(gente.length ? gente.map((p) => filaPersona(p, dialogo)) : [h("li", { class: "gente__nada", text: "No hay nadie con ese nombre." })]));
      } catch (error) { tratarError(error); }
    }, 300);
  });
  entrada.focus();
}

function filaPersona(persona, dialogo) {
  const RELACION = { amigos: "Ya sois amigos", enviada: "Solicitud enviada", recibida: "Aceptar" };
  let accion;
  if (persona.relation === "amigos" || persona.relation === "enviada") {
    accion = h("span", { class: "gente__estado", text: RELACION[persona.relation] });
  } else {
    accion = h("button", { type: "button", class: "boton boton--pequeno", text: persona.relation === "recibida" ? "Aceptar" : "Añadir", on: { click: async (ev) => {
      const boton = ev.currentTarget;
      boton.disabled = true;
      try {
        const respuesta = await amigos.solicitar(persona.username);
        boton.replaceWith(h("span", { class: "gente__estado", text: respuesta.relation === "amigos" ? "Ya sois amigos" : "Solicitud enviada" }));
        if (respuesta.relation === "amigos") { cargar(); dialogo.close(); avisar(`${persona.display_name} y tú ya sois amigos.`); }
      } catch (error) {
        boton.disabled = false;
        tratarError(error);
      }
    } } });
  }
  return h("li", { class: "gente__fila" }, avatar(persona, "38px"),
    h("p", {}, h("b", { text: persona.display_name }), h("span", { text: `@${persona.username}` })),
    accion);
}


// ---------------------------------------------------------------------------
// Perfil de un amigo (panel lateral)
// ---------------------------------------------------------------------------
async function abrirPerfil(usuario) {
  const cuerpo = h("div", { class: "panel__cuerpo perfil" }, h("div", { class: "esqueleto ficha-cargando" }));
  const panel = h("dialog", { tabindex: "-1", class: "panel panel--claro", "aria-label": "Perfil" },
    h("button", { type: "button", class: "panel__cerrar", "aria-label": "Cerrar", on: { click: () => panel.close() } }, icono("cerrar")),
    cuerpo,
  );
  panel.addEventListener("click", (ev) => { if (ev.target === panel) panel.close(); });
  panel.addEventListener("close", () => panel.remove());
  // Si abres un libro desde el perfil, cerramos el perfil para que la ficha se vea bien.
  panel.addEventListener("click", (ev) => { if (ev.target.closest("[data-libro]")) panel.close(); }, true);
  document.body.append(panel);
  panel.showModal();
  panel.focus();   // el foco al panel, no a la ×

  let p;
  try {
    p = await amigos.perfil(usuario);
  } catch (error) {
    cuerpo.replaceChildren(vacio(error.message));
    return;
  }
  const racha = estado.pagina?.streaks.find((r) => r.friend_id === p.user.id);
  const leyendo = p.reading[0];
  cuerpo.replaceChildren(
    h("div", { class: "perfil__cab" },
      avatar(p.user, "84px"),
      h("div", {},
        h("h2", { text: p.user.display_name }),
        h("p", { class: "perfil__usuario", text: `@${p.user.username}` }),
      ),
    ),
    h("ul", { class: "cifras-fila" },
      h("li", {}, h("b", { text: p.common ? `${p.affinity} %` : "–" }), h("span", { text: "afinidad" })),
      h("li", {}, h("b", { text: p.read_this_year }), h("span", { text: `leídos en ${new Date().getFullYear()}` })),
      h("li", {}, h("b", { text: p.common }), h("span", { text: p.common === 1 ? "libro en común" : "libros en común" })),
    ),
    leyendo ? h("button", { type: "button", class: "perfil__leyendo tarjeta", data: { libro: leyendo.book_id } },
      portada(leyendo),
      h("span", {},
        h("span", { class: "perfil__antes", text: "Está leyendo" }),
        h("b", { text: leyendo.title }),
        h("span", { class: "perfil__autor", text: leyendo.authors }),
        leyendo.pages && leyendo.current_page ? h("span", { class: "perfil__autor", text: `Página ${leyendo.current_page} de ${leyendo.pages}` }) : null,
      ),
    ) : null,
    h("div", { class: "perfil__botones" },
      racha
        ? h("button", { type: "button", class: "boton boton--suave", text: "Dejar la racha", on: { click: async () => {
          if (!await confirmar({ titulo: "¿Dejar la racha?", texto: `Se borra vuestra racha de ${plural(racha.days, "día", "días")}.`, si: "Dejarla", peligro: true })) return;
          try { await amigos.dejarRacha(racha.id); panel.close(); cargar(); } catch (error) { tratarError(error); }
        } } })
        : h("button", { type: "button", class: "boton", text: "Empezar racha", on: { click: (ev) => empezarRacha(p.user, leyendo?.book_id ?? null, ev.currentTarget) } }),
      h("button", { type: "button", class: "boton boton--neutro", text: "Quitar de amigos", on: { click: async () => {
        if (!await confirmar({ titulo: `¿Quitar a ${p.user.display_name}?`, texto: "Dejaréis de ver la actividad del otro. Podéis volver a ser amigos cuando queráis.", si: "Quitar", peligro: true })) return;
        try { await amigos.quitar(p.user.id); panel.close(); cargar(); } catch (error) { tratarError(error); }
      } } }),
    ),
    estanteria("Leídos", p.read, "Todavía no ha terminado ningún libro."),
    estanteria("Quiere leer", p.want, "No tiene libros pendientes."),
  );
}

function estanteria(titulo, entradas, vacia) {
  return h("section", { class: "estante" },
    h("div", { class: "estante__cab" }, h("h3", {}, titulo, h("small", { text: entradas.length }))),
    balda(entradas.slice(0, 12), { vacia }),
  );
}
