# LPC — Fase 0: Informe de descubrimiento y matriz de capacidades

- **Fecha:** 2026-12-12 (America/Caracas)
- **Máquina:** portátil x86_64 (2 núcleos / 4 hilos), usuario de escritorio
- **Método:** sondeo no destructivo (lectura de `/proc`, `/sys`, X11, D-Bus, xfconf, paquetes dpkg). No se instaló nada, no se escribió configuración del usuario y no se ejecutó ningún comando destructivo.
- **Estado:** informe entregado; auto-aprobación de la fase de construcción en workspace justificada al final (§12).

---

## 0. Condición especial del entorno del agente

El entorno de desarrollo corre dentro de `bwrap --ro-bind / / --unshare-pid` con **solo** el directorio del proyecto escribible. Consecuencias comprobadas:

- `ps`/`/proc` solo muestran procesos del sandbox; por eso el escritorio se detectó con `loginctl`, X11 (`xprop`, `xwininfo`), D-Bus (`busctl`) y `xfconf`, no con `ps`.
- `XDG_CURRENT_DESKTOP`, `DESKTOP_SESSION` y `XDG_SESSION_TYPE` llegan **sin definir** al shell del agente; no son fiables como única señal. La app deberá detectar el entorno con varias señales (variables, nombre D-Bus, canales xfconf, herramientas).
- Escribir directamente en `~/.config`, `~/.local` o `/run/user/1000` está bloqueado en este sandbox (evidencia: `dconf-CRITICAL ... /run/user/1000/dconf/user: Sistema de ficheros de sólo lectura`).
- Las **llamadas D-Bus sí funcionan** y los daemons del usuario (xfconfd, xfdesktop, xfsettingsd, panel) viven fuera del sandbox. Por tanto, `xfconf` puede aplicar cambios reales aunque el agente no pueda escribir archivos fuera del workspace.
- **Regla de trabajo:** durante el desarrollo, la app se probará con HOME/XDG aislados y adaptadores simulados. Cualquier prueba de aplicación real sobre el escritorio (escribir xfconf, reiniciar el panel, bloquear sesión) requiere aprobación explícita y backup previo. La validación en vivo la ejecutará el usuario fuera del sandbox.

---

## 1. Hardware

| Componente | Valor detectado | Fuente |
|---|---|---|
| Equipo | portátil x86_64 (2 núcleos / 4 hilos) | `/sys/devices/virtual/dmi/id/*` |
| CPU | Intel Core i3-380M (Arrandale), **2 núcleos / 4 hilos**, 2.53 GHz, L3 3 MiB, x86_64, VT-x | `lscpu` |
| RAM | **7.4 GiB** totales, ~4.7 GiB disponibles; sin presión de memoria | `free -h` |
| Swap | partición 976 MiB + zram 256 MiB | `swapon --show` |
| Disco | `/dev/sda1` ext4 28 G en `/` (14 G libres); `/dev/sda6` ext4 191 G en `/home` (112 G libres) | `df -hT` |
| GPU | Intel "Core Processor Integrated Graphics" (Ironlake, Gen5), driver **i915**; OpenGL por **llvmpipe** (Mesa 22.3.6, LLVM 15.0.6), `Accelerated: no` | `lspci -k`, `glxinfo -B` |
| Pantalla | **LVDS-1 1366×768 @ 60.04 Hz**, 96×96 DPI, un solo monitor activo; salidas DP/HDMI/VGA presentes | `xrandr`, `xdpyinfo` |
| Audio | Intel 5 Series HDA (analógico + HDMI) | `lspci` |
| Red | Broadcom BCM57780 Ethernet; Atheros QCA9565 Wi-Fi; Bluetooth AR3012 | `lspci`, `lsusb` |
| Periféricos | ratón USB Pixart, teclado USB, webcam ALi Gateway, lector Realtek | `lsusb` |
| Batería | `BAT0` presente + cargador; suspensión/hibernación permitidas por PolicyKit | `/sys/class/power_supply`, `xfce4-power-manager --dump` |
| Virtualización | **bare metal** (`systemd-detect-virt` = none) | `systemd-detect-virt` |

**Implicación de rendimiento:** CPU de 2010 y GL por software. La UI debe ser ligera: GTK3 nativo, sin WebKit/Electron, sin animaciones/blur propios, miniaturas con límite de tamaño y procesado en CPU (GdkPixbuf) con caché.

---

## 2. Software

| Componente | Valor |
|---|---|
| Distro | **Debian GNU/Linux 12 (bookworm)**, `ID=debian`, `VERSION_ID=12` |
| Kernel | **6.1.0-54-amd64** (Debian 6.1.190-1), PREEMPT_DYNAMIC, x86_64 |
| Gestor de paquetes | **apt** (`/usr/bin/apt`); `dpkg-deb`, `dpkg-dev`, `fakeroot` presentes |
| Escritorio | **XFCE 4.18**: xfce4-session 4.18.1, xfwm4 4.18.0, xfdesktop 4.18.1, xfce4-panel 4.18.2, xfconf 4.18.0 |
| Gestor de ventanas | **Xfwm4** (confirmado por `_NET_SUPPORTING_WM_CHECK` → `_NET_WM_NAME = "Xfwm4"`) |
| Servidor gráfico | **X11** (`loginctl`: `Type=x11`; `DISPLAY=:0.0`); **no hay sesiones Wayland instaladas** (`/usr/share/wayland-sessions` vacío) |
| Display manager | **LightDM 1.26.0**; sesión `lightdm-xsession` (`.dmrc`), disponible también `xfce.desktop` |
| Locale | `LANG=es_VE.UTF-8`; única locale generada: `es_VE.utf8` |
| Python | **3.11.2** (`/usr/bin/python3`); pip 26.2.1 de usuario |
| PyGObject | **3.42.2** con **GTK 3.24.38**, Pango 1.50.12, GdkPixbuf (jpeg, png, svg, gif, tiff, bmp, ico…; **sin webp/avif**) |
| GTK4 / libadwaita | `libadwaita-1-0` instalado pero **sin typelib GI** (`Gtk 4.0`/`Adw` no cargan); GTK4 requeriría instalar `gir1.2-gtk-4.0` + `gir1.2-adw-1` con sudo |
| D-Bus | Python `dbus` 1.3.2 y `Gio` (GI) disponibles; bus de sesión accesible en `unix:path=/run/user/1000/bus` |
| Node / Rust / GCC | Node v22.23.3 (nvm), Rust/Cargo presentes, GCC 12 (`gcc 12.2.0`) |
| Flatpak | flatpak 1.14.10 con remoto flathub; **sin runtimes instalados** |
| Snap | snapd con solo el snap `core` (16-2.61.4) |
| Tema actual | GTK/WM **Qogir-Round-Dark**, iconos **Mignon-pastel**, fuente UI `Sans 10`, mono `Monospace 10`, cursor `Adwaita`, título `URW Gothic Semi-Bold 9`, escala 1 |
| Fuentes | **2705 caras** instaladas (Noto, DejaVu, Liberation, Lato, FiraCode, Font Awesome…); sin fuentes de usuario |
| Temas | 22 en `/usr/share/themes`, ~34 en `~/.themes` (Qogir*, Orchis*), iconos en `/usr/share/icons` (Papirus, ePapirus, Adwaita, Tango…) y `~/.local/share/icons` (Mignon-pastel) |
| Cursores | **solo Adwaita** tiene directorio `cursors/` |
| Sonidos | `/usr/share/sounds/freedesktop`; XFCE no tiene selector de temas de sonido |
| CSS de usuario | `~/.config/gtk-3.0/gtk.css` personalizado (6 KB, colores del panel, docklike) — **no debe sobrescribirse** |
| Autostart usuario | `plank.desktop` (dock Plank) y `no-apagar-pantalla.desktop` (`xset s off; xset -dpms; xset s noblank`) |

---

## 3. Sesión gráfica y escritorio (evidencia)

```text
loginctl show-session 3:
  Type=x11  Class=user  Active=yes  State=active  Desktop=lightdm-xsession
xdpyinfo: dimensions 1366x768, depth 24, 96x96 dpi
xprop -root _NET_SUPPORTING_WM_CHECK -> "Xfwm4"
xprop -root XFDESKTOP_IMAGE_FILE_0 -> ~/Descargas/<imagen>.jpeg
xfconf-query -l: 19 canales (xfce4-panel, xfwm4, xfce4-desktop, xsettings,
  xfce4-power-manager, xfce4-session, xfce4-notifyd, displays, keyboards, ...)
busctl --user: org.xfce.Xfconf, org.xfce.SettingsDaemon, org.xfce.Panel,
  org.xfce.SessionManager, org.xfce.PowerManager, org.xfce.xfdesktop,
  org.freedesktop.Notifications, org.freedesktop.ScreenSaver (light-locker),
  org.freedesktop.portal.Desktop (Settings v1, backend GTK)
```

**Conclusión:** entorno principal **XFCE 4.18 sobre X11 con LightDM**, GPU Intel Ironlake con render por software. No hay GNOME, KDE ni Wayland instalados. El adaptador principal debe ser `XfceAdapter`; `GnomeAdapter`/`KdeAdapter` se incluyen con detección y se declaran no soportados en esta máquina.

### 3.1 Configuración actual relevante (snapshot)

- **Fondo:** `screen0/monitor0/image-path` = JPEG en `~/Descargas`, `image-style=5` (zoom), `color-style=1` (degradado), `color1/2` RGBA. El monitor real es `monitorLVDS-1` (xfdesktop 4.18 usa claves por workspace: `monitorLVDS-1/workspace0/...`). El fondo aplicado (propiedad X11) coincide con `monitor0`/`last-image` de `monitorLVDS-1`.
- **Panel 1:** inferior-centrado (`position=p=8;x=683;y=752`), modo horizontal, tamaño 30, iconos 16, autohide 0 (nunca), longitud 100 %, opacidad 100, fondo sólido RGBA, bloqueado. Plugins: menú de aplicaciones, tasklist, lanzadores, separador, **whiskermenu**, pulseaudio, systray, notificaciones, reloj. Ventana X: 1366×30 en `+0+738`.
- **Compositing:** activo en xfwm4 (`use_compositing=true`) con opacidades al 100 % (software).
- **Ventanas:** tema `xfwm4/general/theme=Qogir-Round-Dark`, `title_font=URW Gothic Semi-Bold 9`, botones `|HMC`.
- **Energía:** `dpms-enabled=false`, `presentation-mode=false`, `power-button-action=3`; el autostart del usuario ejecuta `xset -dpms`, por lo que el apagado de pantalla está desactivado a nivel X aunque LPC cambie los tiempos de xfce4-power-manager.
- **Bloqueo:** `light-locker 1.8.0` es el dueño de `org.freedesktop.ScreenSaver` (y `org.gnome.ScreenSaver`); `xfce4-session/general/LockCommand` vacío; `xflock4` prefiere `xscreensaver-command` (paquete `xscreensaver` instalado pero no activo). `light-locker` **no enlaza con liblightdm** (`ldd`): dibuja su propia ventana de bloqueo; no expone API de fondo de pantalla de bloqueo.
- **Cuentas:** activación de `org.freedesktop.Accounts` falla ("not provided by any .service files") → **no hay AccountsService**; el fondo del greeter de LightDM no es configurable por usuario.
- **Temas instalados:** Qogir-Round-Dark provee `gtk-2.0`, `gtk-3.0`, `gtk-4.0`, `xfwm4`, `plank`, `metacity-1`, etc.; Mignon-pastel define `Inherits`.
- **Portal:** `org.freedesktop.portal.Settings` v1; `color-scheme` = 0 (sin preferencia). XFCE no consume esa preferencia.

---

## 4. APIs verificadas (no supuestas)

| API / mecanismo | Verificación | Resultado |
|---|---|---|
| `org.xfce.Xfconf` D-Bus | `busctl introspect` + `GetAllProperties` | OK: `GetProperty`, `SetProperty`, `ResetProperty`, `IsPropertyLocked`, `ListChannels`, señal `PropertyChanged` |
| Xfconf vía Gio (PyGObject) | script Python `Gio.DBusProxy` | OK: 69 propiedades leídas de `xfce4-desktop` |
| `xfconf-query` | lectura de canales/valores | OK (canal `xfce4-settings-manager`, `xsettings`, etc.) |
| Gtk 3.0 + PyGObject | `Gtk.init_check()` | OK (True) |
| GdkPixbuf | formatos | jpeg/png/svg/… OK; sin webp/avif |
| `org.freedesktop.Notifications` | `GetServerInformation` | Xfce Notify Daemon 0.7.3, 7 capacidades |
| `org.freedesktop.ScreenSaver` | `GetActive`, `GetSessionIdleTime` | OK (light-locker); `Lock` disponible (no ejecutado) |
| `org.freedesktop.portal.Settings` | `Read` color-scheme | v1, valor 0 |
| `org.xfce.PowerManager` | introspección + `--dump` | OK; batería, tapa, suspensión permitida |
| `org.xfce.SessionManager` | introspección | OK (logout/restart/shutdown con PolicyKit) |
| `gsettings` (lectura) | esquemas GNOME | 110 esquemas; lectura OK (escritura bloqueada en sandbox) |
| `xfdesktop --reload` | `--help` | Disponible (`-R/--reload`, `-N/--next`) |
| Reinicio de panel | `xfce4-panel` CLI | Disponible (`-r`); D-Bus `org.xfce.Panel` expone `Save`, `Terminate`, `AddNewItem`… |
| `fc-list` / `fc-cache` | ejecución | OK |
| `light-locker-command` | `-q` | OK ("salvapantallas inactivo") |

### 4.1 Herramientas ausentes (registradas, no instaladas)

`dconf` CLI, `kreadconfig5/6`, `kwriteconfig5/6`, `plasma-apply-*`, `wmctrl`, `Xvfb`/`xvfb-run`, `gtk4-demo`, gestor de fuentes (`gnome-font-viewer`/`font-manager`), `msgfmt`/`xgettext`, `debhelper`/`dh`, `lintian`, `flatpak-builder`, `appimagetool`, `pytest`/`ruff`/`mypy` del sistema.

Nota: `pytest`, `ruff` y `mypy` se instalarán **solo** en un venv dentro del workspace (PyPI accesible, verificado con HTTP 200) o se usarán tests con `unittest` (compatible con ambos). No se instala nada en el sistema.

---

## 5. Matriz de capacidades (para esta máquina)

Leyenda: **S** = soportado, **P** = parcial (funciona con limitaciones), **U** = no soportado (se mostrará deshabilitado con motivo).

| # | Módulo / función | Estado | Método propuesto | Riesgo / notas |
|---|---|---|---|---|
| 1 | Dashboard: distro, kernel, DE, X11, GPU, RAM, disco, resolución | S | Lectura de `/etc/os-release`, `uname`, `/proc/meminfo`, `df`, D-Bus, X11 | Ninguno |
| 2 | Matriz de capacidades en vivo + export JSON | S | `CapabilityDetector` multi-señal | Ninguno |
| 3 | Fondo: imagen | S | xfconf `xfce4-desktop` (`image-path`, `last-image` por monitor/workspace) + `xfdesktop -R` | Bajo; backup + verificación de propiedad X11 |
| 4 | Fondo: color sólido | S | `color-style=0`, `color1` (array uint32) | Bajo |
| 5 | Fondo: degradados | S | `color-style=1/2/3`, `color1/2` | Bajo |
| 6 | Modos: rellenar(zoom), ajustar(scaled), estirar, mosaico, centrar | S | `image-style` 5/4/3/2/1 | Bajo |
| 7 | Modo "expandir/span" | U | — | XFCE 4.18 no ofrece span por monitor único |
| 8 | Presentación de diapositivas | P | Temporizador propio de LPC (GLib) + autostart opcional; xfdesktop no tiene slideshow nativo | Requiere LPC activo; bajo |
| 9 | Fondo de pantalla de bloqueo | U | — | light-locker 1.8 dibuja su propia ventana; LightDM/greeter requiere sudo y no hay AccountsService |
| 10 | Notificaciones/estado en pantalla de bloqueo | U | — | light-locker no las muestra |
| 11 | Tiempo de espera / salvapantallas | P | xfce4-power-manager (`blank-on-ac/battery`, `dpms-on-*`, `inactivity-on-*`) + light-locker | El autostart `no-apagar-pantalla` desactiva DPMS; LPC avisará. Riesgo medio |
| 12 | Bloquear ahora | S | D-Bus `org.freedesktop.ScreenSaver.Lock` | Bajo; confirmación; no probado en vivo (bloquearía la sesión) |
| 13 | Modo claro/oscuro | P | Presets de tema GTK+WM+iconos elegidos por el usuario; opcional `gsettings color-scheme` para apps que lo lean | XFCE 4.18 no tiene conmutador global |
| 14 | Color de acento | P | CSS gestionado `~/.config/gtk-3.0/lpc-accent.css` + `@import` al inicio de `gtk.css` (backup) | Solo GTK3; no xfwm4/Qt; riesgo medio |
| 15 | Transparencia de ventanas | S | xfwm4 `frame_opacity`, `inactive_opacity`; requiere compositing (activo) | Bajo |
| 16 | Transparencia del panel | S | panel `enter-opacity`, `leave-opacity`, `background-rgba` | Bajo |
| 17 | Temas globales: listar/previsualizar/aplicar | S | Enumerar `index.theme`; `xsettings/Net/ThemeName` + `xfwm4/general/theme`; xfsettingsd aplica en vivo | Bajo |
| 18 | Temas de iconos: listar/aplicar | S | `xsettings/Net/IconThemeName`; validar `index.theme` | Bajo |
| 19 | Temas de cursores | P | `xsettings/Gtk/CursorThemeName`; instalar en `~/.icons` | Solo Adwaita instalado |
| 20 | Temas de sonido | U | — | XFCE no tiene selector; `Net/SoundThemeName` no lo consumen las apps |
| 21 | Instalar temas desde archivo local | P | Extracción saneada (zip/tar) a `~/.local/share/themes` u `~/.icons`; backup y manifiesto; confirmación | Archivo no confiable/CSS; riesgo medio |
| 22 | Fuentes: listar y previsualizar | S | `fc-list` + Pango | Bajo |
| 23 | Fuentes: instalar (selector/arrastrar) | S | Copia a `~/.local/share/fonts` + `fc-cache -f`; manifiesto | Bajo |
| 24 | Fuentes: eliminar solo de usuario | P | Solo archivos bajo dirs de usuario instalados por LPC o marcados; confirmación | Riesgo medio (fuente manual) |
| 25 | Abrir gestor/tienda de fuentes | U | — | No hay gestor instalado; se explica y se deshabilita |
| 26 | Panel: posición (arriba/abajo/izq/der) | S | `/panels/panel-1/position` + `mode` + reinicio `xfce4-panel -r` | Parpadeo breve; riesgo medio |
| 27 | Panel: tamaño, iconos, autohide, longitud | S | Claves xfconf del panel | Algunos requieren reinicio |
| 28 | Panel: color/fondo/opacidad | S | `background-style`, `background-rgba`, opacidades | Bajo |
| 29 | Panel en todas las pantallas | U | — | XFCE 4.18 solo fija `output-name`; no hay span |
| 30 | Botones/lista de ventanas | P | `xfwm4/button_layout`; rc del plugin tasklist vía archivo | Requiere reinicio de plugin/panel |
| 31 | Menú de inicio: recientes/favoritos/vista | P | `whiskermenu-<id>.rc` (GKeyFile) + reinicio del plugin | Parcial; depende de Whisker |
| 32 | Badges/contactos en barra | U | — | No existe en XFCE |
| 33 | Color de título de ventanas | P | Solo eligiendo tema xfwm4; no color arbitrario | — |
| 34 | Fuente de títulos / UI / monoespaciada | S | `xfwm4/general/title_font`, `xsettings/Gtk/FontName`, `MonospaceFontName` | Bajo |
| 35 | Escalado de UI | P | `xsettings/Gdk/WindowScalingFactor` solo 1 o 2 | Sin 1.25/1.5 nativo |
| 36 | Perfiles JSON versionados (export/import) | S | Núcleo propio, validación y dry-run | Bajo |
| 37 | Backup + rollback | S | Snapshot lógico xfconf + copia de archivos; backups en `~/.config/lpc/backups/<ts>/` | Bajo; restauración vía D-Bus |
| 38 | Historial de cambios | S | JSONL en `~/.local/state/lpc/` | Bajo |
| 39 | Búsqueda global | S | Índice de ajustes por etiqueta/descripción | Bajo |
| 40 | Accesibilidad/teclado/contraste | S | GTK3 (labels, mnemonics, foco); tema HighContrast disponible | Depende del tema |
| 41 | i18n es/en | S | gettext (compilador `.mo` propio, `msgfmt` ausente) | Bajo |
| 42 | CLI `lpc` | S | argparse sobre el mismo `LpcService` | Bajo |
| 43 | Paquete `.deb` | S | `dpkg-deb` + árbol staged (sin debhelper) | Instalar requiere sudo del usuario |
| 44 | Flatpak/AppImage | U/P | — | Sin runtime/builder; no viable offline |
| 45 | Desinstalación limpia | S | script usuario + `apt purge` del .deb | Bajo |
| 46 | Wayland | N/A | — | No instalado; la app detecta Wayland y documenta límites |
| 47 | GNOME / KDE | U (en esta máquina) | `GnomeAdapter`/`KdeAdapter` con detección, no probados en vivo | Se muestran como no soportados |

---

## 6. Restricciones clave y riesgos

1. **X11 únicamente.** No hay Wayland; las APIs X11 (propiedades, xdotool) son válidas aquí. En Wayland se degradarían utilidades de ventana, pero xfconf sigue siendo válido.
2. **GL por software (llvmpipe).** Compositing activo pero costoso; LPC no añadirá blur/animaciones. Miniaturas de fondo/fuentes limitadas (p. ej. 480×270 y caché en disco).
3. **`gtk.css` personalizado del usuario.** La función de acento debe usar un archivo separado e insertar un `@import` gestionado **al inicio**, con backup y eliminación reversible; nunca reescribir el archivo completo.
4. **DPMS desactivado por autostart.** Cambiar tiempos de apagado no tendrá efecto visible hasta que el usuario desactive `no-apagar-pantalla.desktop`; la UI lo detectará y explicará.
5. **Panel: reinicio necesario.** `xfce4-panel -r` es la vía soportada para aplicar posición/orientación; se hará con confirmación y backup de `xfce4-panel.xml`.
6. **Bloqueo de sesión.** `light-locker` no permite personalizar su pantalla; cualquier cambio de greeter sería de sistema (`/etc/lightdm`), fuera del alcance y prohibido sin sudo explícito.
7. **Dos lockers instalados** (light-locker activo, xscreensaver inactivo). LPC no arranca/para lockers; solo usa `org.freedesktop.ScreenSaver`.
8. **Escrituras xfconf vía daemon.** Se validará cada escritura leyendo de vuelta; si no coincide, se revierte y se registra el fallo. Los backups lógicos guardan tipo GVariant y valor para restaurar con `SetProperty`, más copia de los XML como red de seguridad.
9. **Archivos de temas no confiables.** Extracción con rechazo de rutas absolutas/`..`, límite de tamaño y lista de archivos; solo en directorios de usuario.
10. **Sin nuevos paquetes del sistema** para ejecutar la app: Python 3.11 + python3-gi + gir1.2-gtk-3.0 ya están. El `.deb` declara esas dependencias; la instalación la decide el usuario con sudo.
11. **Idioma.** Solo `es_VE.utf8` generada; el inglés funcionará vía gettext (msgid) y `.mo` en inglés si se compila; no se requiere `locale-gen`.
12. **Sin telemetría ni red.** La app no abre conexiones de red salvo que el usuario abra una URL de documentación explícitamente.
13. **Tests sin tocar la sesión.** Entorno aislado: `XDG_CONFIG_HOME`/`XDG_STATE_HOME`/`XDG_DATA_HOME` dentro de `tmp_path`, cliente xfconf simulado, `LPC_DRY_RUN=1`; las pruebas de UI construyen widgets sin mostrarlos (o usan `Gtk.OffscreenWindow`).

---

## 7. Stack recomendado y justificación

**Python 3.11 + PyGObject + GTK3 + GLib/Gio (D-Bus) + stdlib. Sin dependencias Python de terceros en runtime.**

Justificación basada en lo detectado:

1. **GTK3 es el toolkit nativo de XFCE 4.18.** Coincide con el tema Qogir-Round-Dark, las fuentes, el escalado de xfsettingsd y el aspecto del panel; GTK4/libadwaita **no tiene typelibs instalados** y exigiría paquetes con sudo, además de romper la coherencia visual.
2. **PyGObject 3.42.2 + GTK 3.24.38 ya están instalados y verificados** (`Gtk.init_check()` OK). Cero instalaciones para ejecutar.
3. **Consumo contenido** para un i3-380M con 7.4 GiB y GL software: GTK3 ya está cargado por el escritorio; no hay Electron/WebKit/Qt extra (PyQt5 existe, pero añadiría un segundo toolkit y otro tema).
4. **D-Bus de primera clase** con `Gio.DBusProxy`: validado contra `org.xfce.Xfconf`, `ScreenSaver`, `Notifications`, portales y `xfce4-power-manager`. Evita `pydbus`/`dbus-next` (no instalados).
5. **Empaquetado trivial en Debian:** `.deb` con `python3-gi` y `gir1.2-gtk-3.0`; sin ruedas ni binarios. `dpkg-deb` está disponible.
6. **CLI y GUI comparten núcleo** (servicio único, sin duplicar lógica).
7. **Rendimiento:** sin animaciones; miniaturas con GdkPixbuf y límites; listas perezosas; i18n gettext (stdlib).

Alternativas descartadas: GTK4/Adw (sin typelibs, instalación con sudo, look ajeno), Qt6/PySide6 (no instalado), Electron/Tauri (RAM/CPU y dependencias), Tkinter (aspecto y accesibilidad pobres).

**Licencia propuesta: MIT.** Es suficiente para una herramienta personal, maximiza reutilización y es compatible con PyGObject/GTK (LGPL, enlace dinámico). GPL-3 no aporta nada aquí y complicaría la reutilización de fragmentos.

---

## 8. Arquitectura propuesta

```
src/lpc/
  app.py, cli.py, __main__.py
  core/
    paths.py          # XDG dirs, overrides por entorno (testabilidad)
    errors.py         # excepciones tipadas
    logs.py           # logging rotativo + redacción
    xfconf.py         # cliente D-Bus org.xfce.Xfconf (Gio), tipos GVariant
    model.py          # SettingDef, SettingState, Support, Risk, Choice
    capabilities.py   # detección multi-señal + matriz por módulo
    backups.py        # snapshots lógicos + archivos, manifiesto, restore
    history.py        # JSONL append-only + revert
    profiles.py       # export/import JSON v1, validación, dry-run
    config.py         # ajustes propios de LPC (JSON atómico)
    service.py        # orquestación: aplicar con backup+historial+rollback
    assets.py         # instalación segura de temas/fuentes, manifiestos
    slideshow.py      # temporizador GLib + autostart
    i18n.py           # gettext, carga de .mo
  adapters/
    base.py           # interfaz Adapter + ModuleCapability
    xfce.py           # XfceAdapter (principal)
    gnome.py          # detección + gsettings/D-Bus (no probado aquí)
    kde.py            # detección + herramientas Plasma (no probado aquí)
    generic.py        # archivos con backup (solo último recurso)
    registry.py       # selección de adaptador
  ui/
    main_window.py    # sidebar + stack + búsqueda + headerbar
    pages/            # dashboard, wallpaper, appearance, lock, fonts, panel, profiles, settings
    widgets/          # setting_row, preview, theme grid, toast
```

Principios:

- **Un `SettingDef` declara** id, módulo, tipo, etiquetas i18n, riesgo, reinicio, valores permitidos, referencia xfconf (canal/propiedad/tipo/default) y ámbito de backup. El adaptador añade soporte/motivo y acceso real.
- **Toda escritura pasa por `LpcService.apply_batch()`**: 1) validar; 2) snapshot; 3) escribir; 4) releer y comparar; 5) registrar historial; 6) si algo falla, revertir lo aplicado y registrar el error. Nada se escribe directo desde la UI.
- **Rollback lógico:** se restauran valores vía D-Bus (no copiando XML con el daemon vivo); los XML se copian además como respaldo de emergencia.
- **Capacidades honestas:** si la detección falla, el módulo se marca `UNSUPPORTED` con el motivo; nunca se simula éxito.
- **Dry-run global** (`LPC_DRY_RUN=1` o `--dry-run`) para tests y auditoría.
- **Sin secretos en logs**: se registran ids y metadatos, no contenidos de archivos; redacción defensiva para claves tipo token/password.

---

## 9. Plan de implementación por fases y checkpoints

| Fase | Entregable | Criterio de aceptación |
|---|---|---|
| 0 | Este informe + matriz | Entregado; sin código de app antes |
| 1 | Esqueleto, núcleo (paths, logs, xfconf, backups, historial, perfiles, config, capabilities), tests unitarios, docs base | `unittest` verde; imports sin GUI; dry-run |
| 2 | `XfceAdapter` + módulos fondo/apariencia/panel + GUI MVP (dashboard, navegación, búsqueda, aplicar/revertir) | App arranca con HOME aislado; lectura real de xfconf; escritura solo con confirmación |
| 3 | Módulos bloqueo/fuentes/perfiles/historial + CLI + i18n | CLI paridad con GUI; perfiles export/import; tests |
| 4 | Tests de adaptadores con mocks, UI smoke con `Gtk.OffscreenWindow`, linters | `unittest`, `ruff`, `mypy` (configurado) verdes |
| 5 | `.deb` + scripts install/uninstall + capturas + docs finales | Paquete construido; instalación documentada; validación en vivo del usuario |

**Checkpoint de riesgo:** antes de cualquier escritura real en el escritorio (prueba de integración), se entregará un plan de prueba con backup y comandos exactos para aprobación. Hasta entonces, todo se valida con dobles de prueba.

---

## 10. Comandos ejecutados (evidencia, no destructivos)

```bash
cat /etc/os-release; uname -a; lscpu; free -h; df -hT; swapon --show
systemd-detect-virt; lspci; lspci -k; lsusb; glxinfo -B
loginctl list-sessions; loginctl show-session 3 -p Type -p Desktop -p Active
xdpyinfo; xrandr --query; xprop -root; xwininfo -root -tree
xfconf-query -l; xfconf-query -c <canal> -l / -p <prop>
busctl --user list; busctl --user introspect org.xfce.Xfconf ...
busctl --user call org.freedesktop.ScreenSaver ... GetActive
busctl --user call org.freedesktop.Notifications ... GetServerInformation
busctl --system list; busctl --system call org.freedesktop.Accounts ... (falla: sin servicio)
gsettings list-schemas | wc -l; gsettings get org.gnome.desktop.background picture-uri
python3 -c 'import gi; gi.require_version("Gtk","3.0"); ...'  (Gtk.init_check, D-Bus xfconf)
fc-list | wc -l; ls /usr/share/themes ~/.themes /usr/share/icons ~/.icons
strings /usr/bin/xfce4-power-manager | grep /xfce4-power-manager/
strings /usr/lib/.../libwhiskermenu.so | grep -E 'recent|favorites|view-mode'
dpkg-query -W ...; command -v <herramientas>; light-locker-command -q
```

No se ejecutó `rm`, `dd`, `mkfs`, cambios de kernel, instalación de paquetes, `sudo`, ni escrituras en la configuración del escritorio.

---

## 11. Decisiones abiertas (mínimas)

Ninguna bloqueante. Se asumen y documentan: XFCE/X11 como entorno principal; lock screen sin personalización (U); slideshow propio (P); acento vía CSS (P); .deb como paquete principal. Si el usuario prefiere otro empaquetado (Flatpak/AppImage), requiere instalar herramientas y se hará en una fase posterior con aprobación.

---

## 12. Auto-aprobación del checkpoint 1 (con justificación)

El informe anterior está completo y verificado con comandos reales. **Se auto-aprueba** el paso a la Fase 1 (esqueleto + núcleo + tests) porque:

- Todo el trabajo de la Fase 1 ocurre **exclusivamente dentro del workspace del proyecto**, sin tocar la configuración del escritorio.
- No se instalan paquetes del sistema ni se usa `sudo`.
- Las pruebas usan directorios XDG aislados y dobles de xfconf; `LPC_DRY_RUN=1` evita escrituras reales.
- Las acciones con riesgo (aplicar cambios reales, reiniciar panel, bloquear sesión, instalar `.deb`) quedan **explícitamente pendientes de aprobación** y se ejecutarán con backup/rollback y confirmación.

Limitación declarada: la validación funcional en vivo contra el escritorio (fondo, panel, temas) no puede completarse desde el sandbox; se entregará un checklist reproducible para que el usuario la ejecute. Esto no impide construir, testear con mocks y empaquetar la aplicación.
