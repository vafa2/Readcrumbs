# 7. La app de escritorio (Windows)

Shiori también se puede instalar como un programa de Windows: icono en el escritorio y en la barra de tareas, ventana propia y actualizaciones automáticas, como Notion o Spotify.

Lo importante es entender que **la app no es una segunda Shiori**. Es una ventana que abre la web publicada en internet. Las cuentas, los libros y la base de datos siguen viviendo en el servidor de Render y Neon (capítulo 5), así que da igual si entras desde el navegador, desde la app o desde el móvil: ves lo mismo.

```
  App de escritorio (Electron)                   Internet
 ┌────────────────────────────────┐        ┌─────────────────────────┐
 │ proceso principal (main.js)    │        │ Render: FastAPI + web   │
 │  - abre la ventana             │  HTTPS │ Neon: PostgreSQL        │
 │  - decide qué se abre dentro   │ ─────> │                         │
 │  - busca actualizaciones ──┐   │        ├─────────────────────────┤
 │ ventana (Chromium)         │   │        │ GitHub Releases:        │
 │  - /entrar, /biblioteca    │   │ ─────> │  Shiori-Setup.exe       │
 └────────────────────────────┼───┘        │  latest.yml             │
                              └──────────> └─────────────────────────┘
```

## Por qué Electron (y no Tauri)

Para convertir una web en programa de escritorio hay dos herramientas populares:

| | **Electron** (elegida) | **Tauri** |
|---|---|---|
| Qué es | Un Chromium (el motor de Chrome) + Node.js empaquetados juntos | Usa el navegador que ya trae Windows (WebView2) + un programa en Rust |
| Lenguaje de la "cáscara" | JavaScript, el mismo del frontend | Rust, un lenguaje nuevo que habría que aprender |
| Qué hay que instalar para compilar | Solo Node.js | Rust, las Build Tools de Visual Studio y Node.js |
| Tamaño del instalador | ~100 MB | ~5 MB |
| Actualizaciones automáticas | `electron-updater` + GitHub Releases, muy probado (lo usan VS Code, Notion, Slack...) | Plugin propio, también gratis, pero exige generar y guardar claves de firma propias |

Para Shiori pesa más aprender una sola cosa nueva (Node.js, que es JavaScript) que el tamaño del instalador. Si algún día el tamaño importa, la web no cambia: solo habría que rehacer la carpeta `escritorio/`.

## Qué hay en `escritorio/`

```
escritorio/
├── package.json         ← nombre, versión y configuración del instalador
├── package-lock.json    ← versiones exactas de las librerías (no se edita a mano)
├── publicar-version.yml ← la tarea de GitHub Actions (ver "Antes de la primera versión")
├── build/icon.png       ← el icono del programa
└── src/
    ├── config.js        ← la dirección de Shiori en internet
    ├── main.js          ← el "cerebro" de la app (empieza leyendo esto)
    ├── preload.js       ← el puente, muy limitado, entre la ventana y main.js
    ├── espera.html/.css/.js ← la pantalla "Abriendo tu cuaderno…"
    └── fuentes/         ← las letras de la pantalla de espera
```

Vocabulario nuevo:

| Palabra | Qué significa |
|---|---|
| **Node.js** | JavaScript fuera del navegador. Con él se ejecutan programas en tu ordenador, como Python. |
| **npm** | El "pip" de Node.js: instala librerías. `package.json` es su `requirements.txt`. |
| **Electron** | Junta Chromium y Node.js para crear programas de escritorio con HTML, CSS y JS. |
| **electron-builder** | Convierte la app en un instalador `.exe`. |
| **electron-updater** | La librería que busca, descarga e instala las versiones nuevas. |
| **GitHub Releases** | La sección "Releases" de un repositorio: versiones con archivos descargables. Gratis en repositorios públicos. |
| **GitHub Actions** | Ordenadores de GitHub que ejecutan tareas solas (aquí: compilar el instalador). |
| **Versión semántica** | Números `MAYOR.MENOR.PARCHE`, como `1.4.2`. Arreglo pequeño: sube el último (`1.4.3`). Algo nuevo: el del medio (`1.5.0`). Un cambio enorme: el primero (`2.0.0`). |

## Cómo funciona por dentro

Al hacer doble clic en el icono, `main.js`:

1. **Abre la ventana con la pantalla de espera** (`espera.html`). Va dentro de la app, así que se ve al instante aunque no haya internet.
2. **Pregunta al servidor si está despierto** pidiendo `/robots.txt`. El plan gratuito de Render se duerme tras 15 minutos sin visitas y tarda hasta un minuto en arrancar. Si tarda más de 2,5 segundos, la pantalla lo explica: *"Despertando el servidor…"*. Si no hay internet, muestra *"Sin conexión"* con un botón de **Reintentar**.
3. **Carga `/biblioteca`.** Si no hay sesión, la propia web te manda a `/entrar`.
4. **Decide qué se abre dentro y qué fuera.** Solo `/entrar` y `/biblioteca` se abren en la ventana. La portada, la página de privacidad y cualquier enlace externo se abren en tu navegador normal. Al salir de la cuenta, la web va a la portada, y la app lo cambia por `/entrar`.
5. **Busca actualizaciones** al abrirse y cada 4 horas (ver más abajo).

### Las cuentas y la sesión

La app usa exactamente el mismo sistema que el navegador (capítulo 4): la cookie de sesión `HttpOnly`, la cookie CSRF y la cabecera `X-CSRF-Token`. Electron guarda las cookies en tu ordenador (en `%APPDATA%\Shiori`), así que al cerrar y volver a abrir la app sigues dentro durante 30 días.

Como la ventana carga la web desde su propia dirección (`https://shiori.onrender.com`), para el servidor la app es un navegador más. Por eso **no ha hecho falta tocar ni el login, ni las cookies, ni abrir CORS** (CORS es el permiso que necesitaría otra dirección para llamar a la API, y aquí no hay otra dirección).

**Registrarse se hace en la web.** La app añade `ShioriEscritorio/1.0.0` a su *User-Agent* (el texto con el que todo navegador se presenta al servidor). `frontend/assets/js/entrar.js` lo detecta, esconde la pestaña "Crear cuenta" y pone en su lugar el enlace *"¿Aún no tienes cuenta? Créala en la web"*, que se abre en el navegador.

### Seguridad

La ventana enseña páginas de internet, así que se trata como un navegador desconfiado:

- `contextIsolation`, `sandbox` y `nodeIntegration: false`: la página no puede usar Node.js, ni leer tus archivos, ni tocar el código de la app.
- `preload.js` solo da algo (el botón de reintentar) a la pantalla de espera, que es un archivo local. Las páginas de internet no reciben nada.
- `main.js` comprueba que los mensajes de ese botón vienen de la pantalla de espera.
- Ninguna página puede abrir ventanas nuevas ni navegar a otra web dentro de la app: va al navegador, y solo si es `http` o `https`.
- Cualquier permiso (cámara, micrófono, ubicación, notificaciones) se deniega.
- La app instalada se niega a arrancar si la dirección del servidor no es `https://`.
- La CSP de la web (capítulo 4) sigue funcionando igual dentro de la app, y `espera.html` tiene la suya.

## Probarla en tu ordenador

Necesitas **Node.js** una sola vez: descarga la versión **LTS** de https://nodejs.org e instálala con las opciones por defecto. Comprueba en una terminal nueva:

```powershell
node --version     # algo como v22.x o v24.x
npm --version
```

Después, desde la carpeta del proyecto:

```powershell
cd escritorio
npm install        # descarga Electron y las librerías (la primera vez, unos minutos)
npm start          # abre la app contra el servidor publicado
```

Para probarla contra tu servidor local, arranca primero la web con `iniciar.bat` y luego:

```powershell
npm run local      # la app usa http://localhost:8000
```

Al ejecutarla así (desde el código) no busca actualizaciones y el menú **Ver** incluye las herramientas de desarrollo (como F12 en Chrome).

## Antes de la primera versión (una sola vez)

1. **La dirección del servidor.** Abre `escritorio/src/config.js` y comprueba que `SERVIDOR_PUBLICADO` es la misma dirección que `SITE_URL` en Render. Si Render te dio otro nombre, cámbiala.
2. **La tarea de GitHub Actions.** GitHub solo lee las tareas que están en la carpeta `.github/workflows/`. Muévela allí:
   ```powershell
   New-Item -ItemType Directory -Force .github\workflows
   Move-Item escritorio\publicar-version.yml .github\workflows\escritorio.yml
   ```
   Si en `.github\workflows` hay un archivo vacío llamado `x`, bórralo.
3. Haz commit y push de todo como siempre.

## Publicar una versión

Cada vez que quieras que a la gente le llegue una versión nueva de la app:

1. **Sube el número de versión** en `escritorio/package.json`, en `"version"`. Por ejemplo, de `1.0.0` a `1.0.1`.
2. **Haz commit y push** del cambio.
3. **Crea una etiqueta** (*tag*) con ese número y súbela. Una etiqueta es un nombre fijo para un commit concreto:
   ```powershell
   git tag v1.0.1
   git push origin v1.0.1
   ```
4. **Espera a GitHub Actions.** En la pestaña **Actions** del repositorio verás la tarea "App de escritorio". Tarda unos 5-10 minutos. Si la etiqueta y `package.json` no coinciden, se para y te lo dice.
5. **Publica el borrador.** En la pestaña **Releases** aparecerá un borrador (*Draft*) `1.0.1` con `Shiori-Setup.exe`, `latest.yml` y un archivo `.blockmap`. Si quieres, descarga el instalador y pruébalo. Luego pulsa **Edit**, escribe qué ha cambiado y pulsa **Publish release**.

Mientras es borrador, nadie lo ve. En cuanto lo publicas, las apps instaladas lo encontrarán.

> **No hace falta publicar versión de la app cuando cambias la web.** Como la app carga la web desde el servidor, un cambio en `frontend/` o `backend/` llega a todos en cuanto Render lo publica. Solo hay que sacar versión nueva cuando cambia algo de `escritorio/`.

### Compilarla en tu ordenador (sin GitHub Actions)

```powershell
cd escritorio
npm run instalador     # crea escritorio\dist\Shiori-Setup.exe
```

Sirve para probar el instalador. La carpeta `dist/` no se sube a git (está en `.gitignore`).

## Cómo funciona la actualización automática

1. Al abrirse, y luego cada 4 horas, la app descarga `latest.yml` de la última versión publicada en GitHub Releases. Es un archivo pequeño de este estilo:
   ```yaml
   version: 1.0.1
   path: Shiori-Setup.exe
   sha512: 3q2+7w...
   ```
2. Compara `version` con la suya (la de `package.json` cuando se compiló). Si la de GitHub es mayor, descarga el instalador nuevo **en segundo plano**.
3. Comprueba que el archivo descargado tiene exactamente la huella `sha512` de `latest.yml`. Si alguien lo hubiera cambiado por el camino, no se instala.
4. Pregunta: *"Hay una versión nueva de Shiori. Reiniciar ahora / Más tarde"*. Si eliges "Más tarde", se instala sola la próxima vez que cierres Shiori.

También se puede comprobar a mano en **Ayuda → Buscar actualizaciones…** (el menú aparece al pulsar `Alt`).

## Descargarla desde la web

La portada enlaza a `/descargar`, una ruta de `backend/app/routes/site.py` que redirige a:

```
https://github.com/vafa2/Shiori/releases/latest/download/Shiori-Setup.exe
```

`latest` siempre apunta a la última versión publicada, y el instalador siempre se llama igual, así que el enlace nunca hay que cambiarlo. Si algún día el instalador se aloja en otro sitio, basta con poner la nueva dirección en la variable `DESKTOP_DOWNLOAD_URL` de Render.

## El aviso de "Windows protegió su PC"

La primera vez que alguien ejecuta `Shiori-Setup.exe`, Windows enseña un aviso azul de **SmartScreen**: *"Windows protegió su PC"* y *"Editor desconocido"*. Para instalarla: **Más información → Ejecutar de todas formas**. Las actualizaciones posteriores no lo muestran.

Sale porque el instalador no está **firmado**. Firmar es añadir al `.exe` un certificado que demuestra quién lo ha hecho, y esos certificados se pagan. Opciones, por si algún día interesa:

- **Microsoft Artifact Signing** (antes *Trusted Signing*): servicio de pago mensual de Microsoft, el más barato para particulares. Precio actual en https://azure.microsoft.com/pricing/details/artifact-signing/
- **SignPath Foundation**: firma gratis para proyectos de código abierto, pero exige que el repositorio tenga una licencia libre (MIT, GPL...) y cumplir sus condiciones: https://signpath.org
- Un certificado tradicional de una autoridad (cientos de euros al año).

Para uso personal o entre amigos, no merece la pena: basta con avisar del paso de "Ejecutar de todas formas".

## Más adelante: Mac y Linux

| | Qué hace falta | Coste |
|---|---|---|
| **Linux** | Añadir `"linux": { "target": "AppImage" }` a `package.json` y una tarea `ubuntu-latest` en la GitHub Action. `electron-updater` actualiza los AppImage solo. | Gratis |
| **macOS** | Compilar en un Mac (o con `macos-latest` en GitHub Actions). Para que macOS deje abrirla sin pelear y para que funcionen las **actualizaciones automáticas**, Apple exige firmarla y "notarizarla" con una cuenta de Apple Developer. | 99 $ al año |

Sin la cuenta de Apple se puede distribuir para Mac, pero cada persona tendría que autorizarla a mano en *Ajustes → Privacidad y seguridad*, y las actualizaciones tendrían que bajárselas desde la web.

## Problemas frecuentes

| Qué pasa | Por qué y qué hacer |
|---|---|
| `npm` no se reconoce | Node.js no está instalado o la terminal se abrió antes de instalarlo. Cierra y abre VS Code. |
| La app se queda en "Despertando el servidor…" | Render está arrancando: espera. Si pasa de 2 minutos, mira en Render si la web funciona en el navegador. |
| "El servidor no responde" | Lo mismo: comprueba la web en el navegador y la dirección de `src/config.js`. |
| La tarea de Actions falla en "Comprobar que la etiqueta coincide" | La etiqueta (`v1.0.1`) y `"version"` de `package.json` (`1.0.1`) no son iguales. Borra la etiqueta (`git tag -d v1.0.1` y `git push origin :v1.0.1`), corrige y vuelve a crearla. |
| La app no se actualiza | ¿Publicaste el borrador? ¿El número es mayor que el instalado? Los borradores no cuentan. |
