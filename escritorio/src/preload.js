// ============================================================================
// Readcrumbs escritorio · preload
// ----------------------------------------------------------------------------
// Este archivo se ejecuta dentro de la ventana justo antes que cada página.
// Es el único puente entre la página y el proceso principal (main.js).
//
// Por seguridad, solo abre el puente a la pantalla de espera, que es un
// archivo que va dentro de la app (su dirección empieza por file:). Las
// páginas que llegan de internet no reciben nada: para ellas, la ventana es
// un navegador normal.
//
// contextBridge copia solo las dos funciones que elegimos; la página no
// puede llegar desde ahí al resto de Electron ni a Node.js.
// ============================================================================

const { contextBridge, ipcRenderer } = require("electron");

if (location.protocol === "file:") {
  contextBridge.exposeInMainWorld("escritorio", {
    // main.js avisa del estado: "abriendo", "despertando", "sin-conexion"...
    alCambiarEstado: (funcion) => ipcRenderer.on("estado", (_evento, estado) => funcion(estado)),
    // El botón "Reintentar".
    reintentar: () => ipcRenderer.send("reintentar"),
  });
}
