// ============================================================================
// Readcrumbs escritorio · proceso principal
// ----------------------------------------------------------------------------
// Una app de Electron tiene dos tipos de código:
//
//   - El PROCESO PRINCIPAL (este archivo). Es Node.js: puede abrir ventanas,
//     crear menús, hablar con Windows y descargar actualizaciones. Solo hay
//     uno y arranca al hacer doble clic en el icono.
//   - Los RENDERIZADORES: cada ventana es un Chromium (el motor de Chrome)
//     que muestra una página web. Aquí la ventana enseña la web de Readcrumbs
//     publicada en internet, con el mismo HTML, CSS y JS que el navegador.
//
// Cómo funciona la app, de principio a fin:
//
//   1. Abre una ventana con una pantalla de espera que va dentro de la app
//      (src/espera.html), para no enseñar una ventana en blanco.
//   2. Comprueba que el servidor responde. El plan gratuito de Render se
//      duerme si nadie entra en 15 minutos y tarda hasta un minuto en
//      despertar; mientras tanto la pantalla de espera lo explica.
//   3. Carga /biblioteca. Si no hay sesión, la propia web manda a /entrar.
//      La sesión es la misma cookie HttpOnly que en el navegador: Electron
//      la guarda en disco, así que al volver a abrir la app sigues dentro.
//   4. En segundo plano busca versiones nuevas en GitHub Releases. Si hay
//      una, la descarga y pregunta si quieres reiniciar para usarla.
//
// Lo que no es la biblioteca (la portada, privacidad, enlaces externos) se
// abre en el navegador normal: la app solo enseña lo que es "la app".
// ============================================================================

const path = require("node:path");
const { app, BrowserWindow, Menu, dialog, ipcMain, nativeTheme, net, session, shell } = require("electron");
const { autoUpdater } = require("electron-updater");
const { SERVIDOR_PUBLICADO } = require("./config");


// Dirección del servidor ----------------------------------------------------------
// Mientras desarrollas puedes apuntar a tu ordenador con
//   npm run local          (equivale a: electron . --servidor=http://localhost:8000)
// En la app instalada esa opción se ignora y siempre se usa la dirección
// publicada, que además tiene que ser https://.

function elegirServidor() {
  const opcion = process.argv.find((arg) => arg.startsWith("--servidor="));
  if (opcion && !app.isPackaged) return opcion.slice("--servidor=".length);
  return SERVIDOR_PUBLICADO;
}

const ORIGEN = new URL(elegirServidor()).origin; // "https://readcrumbs-cakz.onrender.com"

if (app.isPackaged && !ORIGEN.startsWith("https://")) {
  // Sin HTTPS la cookie de sesión viajaría sin cifrar. Mejor no arrancar.
  throw new Error(`La dirección del servidor tiene que empezar por https:// (ahora es ${ORIGEN})`);
}

// Páginas que se abren dentro de la ventana. El resto va al navegador.
const PAGINAS_DE_LA_APP = new Set(["/entrar", "/biblioteca"]);
const PAGINA_INICIAL = "/biblioteca";

// Una "marca" que se añade a la identificación del navegador (User-Agent).
// La web la busca para saber que está dentro de la app (ver entrar.js).
const MARCA_ESCRITORIO = `ReadcrumbsEscritorio/${app.getVersion()}`;

let ventana = null;
// Última página de la app que se abrió, para volver a ella tras un corte.
let ultimaDireccion = ORIGEN + PAGINA_INICIAL;


// Una sola copia de la app -----------------------------------------------------------
// Si Readcrumbs ya está abierta y se vuelve a hacer doble clic en el icono, en vez
// de abrir una segunda ventana se trae al frente la que ya hay.

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (!ventana) return;
    if (ventana.isMinimized()) ventana.restore();
    ventana.focus();
  });
  app.whenReady().then(arrancar);
}

app.on("window-all-closed", () => app.quit());


function arrancar() {
  // En Windows, este identificador agrupa las ventanas en la barra de tareas
  // y tiene que coincidir con el "appId" de package.json.
  app.setAppUserModelId("es.readcrumbs.escritorio");

  const sesion = session.defaultSession;
  sesion.setUserAgent(`${sesion.getUserAgent()} ${MARCA_ESCRITORIO}`);

  // La web no necesita cámara, micrófono, ubicación ni notificaciones: si
  // alguna vez una página las pide, la respuesta es siempre "no".
  sesion.setPermissionRequestHandler((_contenido, _permiso, responder) => responder(false));

  Menu.setApplicationMenu(crearMenu());
  crearVentana();
  abrirApp();
  prepararActualizaciones();
}


// La ventana ------------------------------------------------------------------------

function crearVentana() {
  ventana = new BrowserWindow({
    width: 1200,
    height: 820,
    minWidth: 380,
    minHeight: 520,
    title: "Readcrumbs",
    // El color del papel de Readcrumbs, para que no haya un fogonazo blanco o
    // negro antes de que cargue la página.
    backgroundColor: nativeTheme.shouldUseDarkColors ? "#1a2320" : "#eef0eb",
    autoHideMenuBar: true, // la barra de menú aparece al pulsar Alt
    show: false,
    webPreferences: {
      // Seguridad (son los valores por defecto de Electron, pero se dejan
      // escritos para que se vea que están puestos a propósito):
      contextIsolation: true, // la página no puede tocar el código de la app
      sandbox: true,          // la página corre con los mismos límites que en Chrome
      nodeIntegration: false, // la página no puede usar Node.js (ni leer tus archivos)
      // El "preload" es un archivo pequeño que se ejecuta antes que la
      // página. Solo da a la pantalla de espera el botón de reintentar.
      preload: path.join(__dirname, "preload.js"),
    },
  });

  ventana.once("ready-to-show", () => ventana.show());
  ventana.on("closed", () => { ventana = null; });

  const contenido = ventana.webContents;

  // Antes de cambiar de página, decidimos dónde se abre.
  contenido.on("will-navigate", vigilarNavegacion);
  contenido.on("will-redirect", vigilarNavegacion);

  // Enlaces con target="_blank" o window.open: nunca una ventana nueva de la
  // app, siempre el navegador.
  contenido.setWindowOpenHandler(({ url }) => {
    abrirEnNavegador(url);
    return { action: "deny" };
  });

  // Si una página no carga (sin internet, el servidor caído...), en vez del
  // error de Chromium enseñamos la pantalla de espera con "Reintentar".
  contenido.on("did-fail-load", (_evento, codigo, _descripcion, url, esPrincipal) => {
    // -3 es "navegación cancelada", que pasa cuando nosotros la paramos.
    if (!esPrincipal || codigo === -3 || url.startsWith("file:")) return;
    ultimaDireccion = url;
    mostrarEspera("sin-conexion");
  });

  // Un 502 o 503 de Render mientras publica una versión nueva: esperamos a
  // que vuelva en vez de enseñar su página de error.
  contenido.on("did-navigate", (_evento, url, codigoHttp) => {
    if (url.startsWith(ORIGEN) && codigoHttp >= 500) {
      ultimaDireccion = url;
      abrirApp();
    }
  });
}

// Qué hacer con cada dirección: "app" (se queda en la ventana), "inicio"
// (la portada: dentro de la app no tiene sentido, se va a /entrar) o "fuera".
function clasificar(direccion) {
  let url;
  try {
    url = new URL(direccion);
  } catch {
    return "fuera";
  }
  if (url.origin !== ORIGEN) return "fuera";
  if (url.pathname === "/") return "inicio";
  if (PAGINAS_DE_LA_APP.has(url.pathname)) return "app";
  return "fuera";
}

function vigilarNavegacion(evento, direccion) {
  // La pantalla de espera es un archivo local: solo la abrimos nosotros.
  if (direccion.startsWith("file:")) return evento.preventDefault();

  const tipo = clasificar(direccion);
  if (tipo === "app") {
    ultimaDireccion = direccion;
    return;
  }
  evento.preventDefault();
  if (tipo === "inicio") {
    // Pasa al salir de la cuenta: la web vuelve a la portada, y en la app
    // lo natural es volver a la pantalla de entrar.
    ventana.loadURL(ORIGEN + "/entrar");
  } else {
    abrirEnNavegador(direccion);
  }
}

function abrirEnNavegador(direccion) {
  // Solo direcciones web normales. Un enlace raro (file:, javascript:...)
  // podría abrir programas del ordenador, así que se ignora.
  try {
    const { protocol } = new URL(direccion);
    if (protocol === "https:" || protocol === "http:") shell.openExternal(direccion);
  } catch {
    // dirección mal formada: no se hace nada
  }
}


// Pantalla de espera y comprobación del servidor ----------------------------------

// Muestra src/espera.html con uno de estos estados:
//   "abriendo" · "despertando" · "sin-conexion" · "no-responde"
async function mostrarEspera(estado) {
  if (!ventana) return;
  const contenido = ventana.webContents;
  if (contenido.getURL().startsWith("file:")) {
    // Ya está en pantalla: solo cambia el texto.
    contenido.send("estado", estado);
    return;
  }
  // El estado va en la dirección (espera.html?estado=sin-conexion) para que
  // la página lo pinte nada más abrirse.
  await ventana.loadFile(path.join(__dirname, "espera.html"), { query: { estado } }).catch((error) => {
    console.error("No se ha podido abrir la pantalla de espera:", error.message);
  });
}

let abriendo = false;

async function abrirApp() {
  if (abriendo || !ventana) return; // evita dos comprobaciones a la vez
  abriendo = true;
  try {
    await mostrarEspera("abriendo");
    const resultado = await esperarAlServidor((estado) => mostrarEspera(estado));
    if (resultado === "listo") {
      await ventana.loadURL(ultimaDireccion).catch(() => {
        // Si falla, did-fail-load ya ha puesto la pantalla de "sin conexión".
      });
    } else {
      await mostrarEspera(resultado);
    }
  } finally {
    abriendo = false;
  }
}

const pausa = (ms) => new Promise((listo) => setTimeout(listo, ms));

// Pregunta al servidor hasta que contesta. Usa /robots.txt porque es una
// página pequeña y pública que no necesita base de datos.
async function esperarAlServidor(avisar) {
  const LIMITE = 100_000; // 100 segundos: más que lo que tarda Render en despertar
  const inicio = Date.now();

  // Si en 2,5 segundos no ha contestado, avisamos de que puede tardar.
  // Así, cuando el servidor está despierto, el aviso ni llega a verse.
  const aviso = setTimeout(() => avisar("despertando"), 2500);
  try {
    while (Date.now() - inicio < LIMITE) {
      if (!net.isOnline()) return "sin-conexion";
      try {
        const respuesta = await net.fetch(`${ORIGEN}/robots.txt`, {
          signal: AbortSignal.timeout(20_000),
        });
        if (respuesta.ok) return "listo";
      } catch (error) {
        // Estos errores de Chromium significan que no hay red o que la
        // dirección no existe: no tiene sentido seguir esperando.
        if (/ERR_INTERNET_DISCONNECTED|ERR_NAME_NOT_RESOLVED|ERR_NETWORK_CHANGED/.test(String(error))) {
          return "sin-conexion";
        }
      }
      await pausa(3000);
    }
    return "no-responde";
  } finally {
    clearTimeout(aviso);
  }
}

// El botón "Reintentar" de la pantalla de espera manda este mensaje.
ipcMain.on("reintentar", (evento) => {
  // Solo aceptamos el mensaje si viene de la pantalla de espera (un archivo
  // de la app), nunca de una página de internet.
  if (!evento.senderFrame || !evento.senderFrame.url.startsWith("file:")) return;
  abrirApp();
});


// Actualizaciones automáticas -------------------------------------------------------
// electron-updater lee el archivo latest.yml de la última versión publicada
// en GitHub Releases. Si su número es mayor que el de esta app
// (package.json → "version"), descarga el instalador nuevo en segundo plano.
// Al terminar, preguntamos si se quiere reiniciar ya. Si se elige "Más
// tarde", se instala sola la próxima vez que se cierre Readcrumbs.

const CADA_CUATRO_HORAS = 4 * 60 * 60 * 1000;
let avisoPendiente = false;

function prepararActualizaciones() {
  // Al probar con "npm start" la app no está instalada: no hay nada que actualizar.
  if (!app.isPackaged) return;

  autoUpdater.autoDownload = true;
  autoUpdater.autoInstallOnAppQuit = true;

  autoUpdater.on("update-downloaded", async (info) => {
    if (avisoPendiente || !ventana) return;
    avisoPendiente = true;
    const { response } = await dialog.showMessageBox(ventana, {
      type: "info",
      title: "Actualización de Readcrumbs",
      message: `Hay una versión nueva de Readcrumbs (${info.version}).`,
      detail: "Ya está descargada. Reinicia para empezar a usarla; si prefieres seguir, se instalará la próxima vez que cierres Readcrumbs.",
      buttons: ["Reiniciar ahora", "Más tarde"],
      defaultId: 0,
      cancelId: 1,
    });
    avisoPendiente = false;
    if (response === 0) autoUpdater.quitAndInstall();
  });

  // Un fallo al buscar actualizaciones (sin internet, GitHub caído...) no es
  // grave: se vuelve a intentar más tarde, sin molestar.
  autoUpdater.on("error", (error) => console.error("Actualizaciones:", error.message));

  const buscar = () => autoUpdater.checkForUpdates().catch(() => {});
  buscar();
  setInterval(buscar, CADA_CUATRO_HORAS);
}

// "Buscar actualizaciones…" en el menú Ayuda: lo mismo, pero contestando.
async function buscarActualizacionesAMano() {
  if (!app.isPackaged) {
    dialog.showMessageBox(ventana, {
      type: "info",
      message: "Las actualizaciones solo funcionan en la app instalada.",
      detail: "Ahora mismo Readcrumbs se está ejecutando desde el código (npm start).",
    });
    return;
  }
  try {
    const resultado = await autoUpdater.checkForUpdates();
    if (resultado && resultado.isUpdateAvailable) {
      dialog.showMessageBox(ventana, {
        type: "info",
        message: `Descargando la versión ${resultado.updateInfo.version}…`,
        detail: "Te avisaré cuando esté lista para instalar.",
      });
    } else {
      dialog.showMessageBox(ventana, {
        type: "info",
        message: "Tienes la última versión de Readcrumbs.",
        detail: `Versión ${app.getVersion()}`,
      });
    }
  } catch {
    dialog.showMessageBox(ventana, {
      type: "warning",
      message: "No se ha podido comprobar si hay actualizaciones.",
      detail: "Revisa tu conexión a internet e inténtalo más tarde.",
    });
  }
}


// Menú --------------------------------------------------------------------------------
// Los "role" son acciones que Electron ya sabe hacer (copiar, pegar, zoom...).
// Con label les ponemos el nombre en español.

function crearMenu() {
  const plantilla = [
    {
      label: "Readcrumbs",
      submenu: [
        {
          label: "Recargar",
          accelerator: "CmdOrCtrl+R",
          click: () => {
            if (!ventana) return;
            // Desde la pantalla de espera, "recargar" es volver a intentarlo.
            if (ventana.webContents.getURL().startsWith("file:")) abrirApp();
            else ventana.webContents.reload();
          },
        },
        { type: "separator" },
        { role: "quit", label: "Salir" },
      ],
    },
    {
      label: "Edición",
      submenu: [
        { role: "undo", label: "Deshacer" },
        { role: "redo", label: "Rehacer" },
        { type: "separator" },
        { role: "cut", label: "Cortar" },
        { role: "copy", label: "Copiar" },
        { role: "paste", label: "Pegar" },
        { role: "selectAll", label: "Seleccionar todo" },
      ],
    },
    {
      label: "Ver",
      submenu: [
        { role: "zoomIn", label: "Ampliar" },
        { role: "zoomOut", label: "Reducir" },
        { role: "resetZoom", label: "Tamaño real" },
        { type: "separator" },
        { role: "togglefullscreen", label: "Pantalla completa" },
        // Las herramientas de desarrollo (F12 en Chrome) solo al programar.
        ...(app.isPackaged ? [] : [{ role: "toggleDevTools", label: "Herramientas de desarrollo" }]),
      ],
    },
    {
      label: "Ayuda",
      submenu: [
        { label: "Buscar actualizaciones…", click: buscarActualizacionesAMano },
        { label: "Abrir Readcrumbs en el navegador", click: () => abrirEnNavegador(ORIGEN + "/") },
        { type: "separator" },
        {
          label: "Acerca de Readcrumbs",
          click: () =>
            dialog.showMessageBox(ventana, {
              type: "info",
              title: "Acerca de Readcrumbs",
              message: "Readcrumbs",
              detail: `Tu cuaderno de lecturas.\nVersión ${app.getVersion()}\n${ORIGEN}`,
            }),
        },
      ],
    },
  ];
  return Menu.buildFromTemplate(plantilla);
}
