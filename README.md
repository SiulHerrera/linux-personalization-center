# Linux Personalization Center (LPC)

Centro de personalización de escritorio para Linux: reúne fondo de pantalla,
temas, iconos, cursores, fuentes, pantalla de bloqueo, panel y perfiles en una
sola aplicación nativa, **con copia de seguridad, verificación y reversión en
cada cambio**.

> Estado: **0.1.1**. Backend, CLI, GUI e i18n es/en completos y con tests. La
> validación en vivo sobre el escritorio se entrega como checklist reproducible
> en [`docs/VALIDATION.md`](docs/VALIDATION.md); no se aplicaron cambios reales
> para no alterar tu configuración.

![Panel de inicio](docs/screenshots/dashboard.png)

## Qué resuelve

- **Un solo lugar** para ajustes que XFCE reparte entre `xfce4-appearance-settings`,
  `xfdesktop-settings`, `xfce4-panel` y `xfce4-power-manager`.
- **Honestidad de capacidades**: cada ajuste declara `soportado`, `parcial` o
  `no soportado` con el motivo real de *este* equipo. No se simula nada.
- **Reversibilidad**: antes de escribir se guarda un snapshot lógico (xfconf o
  archivos), se aplica, se **relee y verifica**, y si algo falla se revierte solo.
- **Sin privilegios**: solo configuración de usuario. Nunca `sudo`, nunca
  `/etc`, sin telemetría y sin red.

## Módulos

| Módulo | Estado en esta máquina | Detalle |
|---|---|---|
| Panel de inicio | Soportado | Distro, kernel, XFCE, X11, GPU, RAM, resolución, D-Bus, matriz de capacidades |
| Fondo de pantalla | Soportado | Imagen, color sólido/degradado, modos zoom/ajustar/estirar/mosaico/centrar; verificación vía propiedad X11 |
| Presentación (slideshow) | Parcial | Temporizador propio de LPC; xfdesktop 4.18 no trae slideshow |
| Colores y temas | Parcial | Tema GTK, Xfwm4, iconos, cursores, fuentes y opacidades; sin modo oscuro/acento/sonido nativos |
| Color de acento | Parcial (experimental) | CSS gestionado para GTK 3; no afecta Xfwm4 ni Qt |
| Pantalla de bloqueo | Parcial | Bloqueo inmediato y tiempos de pantalla; Light-locker no permite personalizar su pantalla |
| Fuentes | Soportado | Listado, vista previa Pango, instalación/eliminación de fuentes de usuario |
| Panel y barra | Parcial | Posición, tamaño, iconos, autohide, color y opacidad; sin panel en todos los monitores |
| Perfiles e historial | Soportado | JSON versionado, backups, historial y reversión |
| CLI `lpc` | Soportado | Mismo núcleo que la GUI |

Ver la matriz completa y las APIs verificadas en
[`docs/DISCOVERY.md`](docs/DISCOVERY.md).

## Capturas

| Fondo de pantalla | Fuentes |
|---|---|
| ![Fondo](docs/screenshots/wallpaper.png) | ![Fuentes](docs/screenshots/fonts.png) |

| Colores y temas | Panel |
|---|---|
| ![Apariencia](docs/screenshots/appearance.png) | ![Panel](docs/screenshots/panel.png) |

## Instalación

### Paquete Debian (recomendado)

```bash
./packaging/build-deb.sh
sudo apt install ./dist/lpc_0.1.1_all.deb
lpc gui
```

El paquete declara `python3-gi`, `gir1.2-gtk-3.0`, `fontconfig`, `x11-utils` y
`x11-xserver-utils`. No instala nada de Python desde PyPI.

### Instalación de usuario (sin sudo)

```bash
./scripts/install-user.sh
# asegúrate de que ~/.local/bin esté en PATH
lpc gui
```

### Desde el código

```bash
PYTHONPATH=src python3 -m lpc gui
PYTHONPATH=src python3 -m lpc --help
```

Requisitos: Debian/Ubuntu con Python 3.11+, `python3-gi`, `gir1.2-gtk-3.0`.
No hay dependencias Python de terceros en runtime.

## Uso

```bash
lpc info                         # entorno detectado
lpc capabilities                 # matriz de soporte real
lpc settings wallpaper           # ajustes y valores actuales
lpc get wallpaper.style
lpc set wallpaper.style 4 --yes  # backup + verificación + historial
lpc revert --yes                 # restaura el último cambio
lpc export perfil.json
lpc apply perfil.json --dry-run
lpc apply perfil.json --yes
lpc backups list
lpc history
lpc fonts list
lpc themes list
lpc doctor
lpc gui
```

Cada cambio escribe en:

```
~/.config/lpc/backups/<timestamp>-<id>/manifest.json
~/.local/state/lpc/history.jsonl
~/.local/state/lpc/logs/lpc.log
```

Las copias nunca se guardan fuera de `$HOME`; los archivos de sistema no se
tocan y las operaciones con `sudo` quedan fuera del alcance de la app.

## Perfiles

```json
{
  "format": "lpc-profile",
  "version": 1,
  "app": "lpc",
  "values": {
    "wallpaper.style": 4,
    "appearance.gtk_theme": "Qogir-Round-Dark",
    "panel.position": "bottom"
  }
}
```

La importación valida ids, tipos, rangos y soporte; los ajustes no soportados se
reportan y se omiten, nunca se finge aplicarlos. `--dry-run` muestra el diff sin
escribir.

## Limitaciones conocidas

- **Solo se aplican ajustes en XFCE 4.18/X11.** Los adaptadores GNOME y KDE
  detectan el entorno pero son de solo lectura en esta versión (no se han
  validado en vivo y no se inventan escrituras).
- **Pantalla de bloqueo**: Light-locker 1.8 dibuja su propia ventana; fondo y
  notificaciones del bloqueo se muestran como **no soportados**. No se edita
  `/etc/lightdm` ni se usa AccountsService.
- **Slideshow**: xfdesktop no lo trae; LPC lo hace con su temporizador y, si se
  activa el autostart, solo funciona mientras LPC está en ejecución.
- **Acento**: solo GTK 3, mediante un `@import` gestionado en `gtk.css`.
- **Panel en todos los monitores**: no existe en XFCE 4.18; se muestra como no
  soportado.
- **Cambios de posición o color del panel** requieren reiniciar
  `xfce4-panel`; la app lo reinicia tras confirmar (CLI: `--restart`).
- **DPMS**: si un autostart ejecuta `xset -dpms`, los tiempos de apagado no
  tendrán efecto visible; la UI lo detecta y lo advierte.
- **Wayland** no se ha validado en esta máquina (no hay sesión Wayland).

## Calidad

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/mypy src/
.venv/bin/pytest -q
```

- 87 tests unitarios/de integración con backend xfconf simulado y HOME aislado.
- Smoke test de las 8 páginas GTK con `Gtk.OffscreenWindow`.
- Tests de rollback, fallo de verificación, archivos, perfiles, archivos ZIP/TAR
  maliciosos, i18n y CLI.
- La GUI se validó en la sesión real **sin aplicar cambios** (`LPC_DRY_RUN=1`).

## Documentación

- [`docs/DISCOVERY.md`](docs/DISCOVERY.md) — hardware/software, APIs y matriz.
- [`docs/VALIDATION.md`](docs/VALIDATION.md) — checklist de validación en vivo.
- [`ARCHITECTURE.md`](ARCHITECTURE.md) — diseño y guía de extensión.
- [`SECURITY.md`](SECURITY.md) — modelo de amenazas, backups y permisos.
- [`INSTALL.md`](INSTALL.md) — instalación/desinstalación y problemas.
- [`CHANGELOG.md`](CHANGELOG.md) — cambios de la versión.

## Licencia

MIT. Justificación: herramienta de escritorio, maximiza reutilización y es
compatible con PyGObject/GTK (LGPL, enlace dinámico). Ver [`LICENSE`](LICENSE).
