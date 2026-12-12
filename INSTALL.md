# Instalación de LPC en Debian 12 (bookworm) con XFCE 4.18

Probado en: Debian 12, kernel 6.1, XFCE 4.18 sobre X11/LightDM, Python 3.11.2,
PyGObject 3.42.2, GTK 3.24.38. Ver `docs/DISCOVERY.md` para el inventario real.

## 1. Dependencias

La aplicación **no usa paquetes Python de PyPI** en runtime. Necesita:

```bash
sudo apt install python3-gi gir1.2-gtk-3.0 python3-gi-cairo \
                 fontconfig x11-utils x11-xserver-utils
# recomendados para todas las funciones:
sudo apt install xfce4 xfce4-power-manager light-locker xdg-utils
```

`sudo` lo ejecuta **el usuario**; LPC nunca lo usa.

## 2. Paquete `.deb`

```bash
./packaging/build-deb.sh
ls -l dist/lpc_0.1.1_all.deb
sudo apt install ./dist/lpc_0.1.1_all.deb
```

El paquete instala:

```
/usr/bin/lpc
/usr/bin/lpc-gui
/usr/lib/python3/dist-packages/lpc/
/usr/share/applications/lpc.desktop
/usr/share/icons/hicolor/scalable/apps/lpc.svg
/usr/share/doc/lpc/
```

Comprobar:

```bash
lpc --version
lpc info
lpc gui
```

Desinstalar (conserva configuración, backups e historial):

```bash
sudo apt remove lpc
```

Para borrar también los datos de usuario (decisión explícita):

```bash
rm -rf ~/.config/lpc ~/.local/state/lpc ~/.local/share/lpc ~/.cache/lpc
```

## 3. Instalación de usuario (sin sudo)

```bash
./scripts/install-user.sh
export PATH="$HOME/.local/bin:$PATH"
lpc gui
```

Instala en `~/.local/share/lpc/lib` y crea `~/.local/bin/lpc`.

Desinstalar:

```bash
./scripts/uninstall-user.sh          # conserva datos
./scripts/uninstall-user.sh --purge  # pregunta antes de borrar backups
```

### Con pipx (entorno aislado, sin sudo)

```bash
pipx install . --system-site-packages
lpc --version
```

`--system-site-packages` es necesario para que el venv de pipx vea
`python3-gi`/GTK 3 del sistema (LPC no tiene dependencias Python propias).
Desinstalar: `pipx uninstall linux-personalization-center`.

## 4. Ejecutar desde el repositorio

```bash
PYTHONPATH=src python3 -m lpc info
PYTHONPATH=src python3 -m lpc capabilities
PYTHONPATH=src python3 -m lpc gui
./scripts/run-dev.sh gui
```

## 5. Construir el entorno de desarrollo

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/ruff check .
.venv/bin/mypy src/
.venv/bin/pytest -q
```

`--system-site-packages` permite que el venv importe `python3-gi` (PyGObject y
GTK 3 vienen del sistema, no de PyPI).

## 6. Validación en vivo (importante)

LPC se construyó y probó con `LPC_DRY_RUN=1` y HOME/XDG aislados; **no se
aplicaron cambios reales** a tu escritorio. Antes de usar la app en serio, sigue
el checklist de [`docs/VALIDATION.md`](docs/VALIDATION.md). Empieza con:

```bash
lpc info
lpc capabilities
lpc get wallpaper.style
lpc doctor
```

Cada cambio real crea un backup automático; puedes volver atrás con:

```bash
lpc revert --yes
lpc backups list
```

## 7. Problemas frecuentes

**«Cannot connect to org.xfce.Xfconf»**
- No hay sesión XFCE activa o falta `DBUS_SESSION_BUS_ADDRESS`.
- Comprueba: `busctl --user list | grep xfconf`.
- LPC abrirá igualmente el dashboard y mostrará el adaptador como no disponible.

**La app arranca pero el módulo dice «no soportado»**
- Es intencionado: el ajuste no existe en XFCE 4.18 o requiere una API que este
  sistema no tiene (p. ej. fondo de pantalla de bloqueo).
- El motivo aparece bajo el ajuste y en `lpc capabilities`.

**«DPMS está desactivado»**
- Revisa `~/.config/autostart/` (en esta máquina `no-apagar-pantalla.desktop`
  ejecuta `xset -dpms`). LPC no modifica ese archivo.

**El panel no se mueve tras aplicar**
- XFCE aplica posición/orientación al reiniciar `xfce4-panel`. LPC muestra un
  diálogo para reiniciarlo; también puedes usar el botón del módulo Panel.

**Los cambios de tema no se ven en apps abiertas**
- GTK 3 relee el tema al iniciar ventanas nuevas o al reiniciar la app. Cierra y
  vuelve a abrir la aplicación.

**Wayland**
- No hay sesión Wayland instalada en este equipo. En Wayland algunas funciones
  X11 (propiedades de ventana) no estarían disponibles; la app lo reportaría.

## 8. Privacidad y permisos

- Sin telemetría, sin red, sin secretos en logs.
- Solo escribe bajo `$HOME` (`~/.config/lpc`, `~/.local/state/lpc`,
  `~/.local/share/lpc`, `~/.cache/lpc`, `~/.config/gtk-3.0` si usas acento o
  color del panel,
  `~/.local/share/fonts/lpc`, `~/.local/share/themes`, `~/.local/share/icons`).
- Nunca modifica `/etc`, el kernel, paquetes ni servicios del sistema.
- Los backups se validan para no salir de `$HOME`.

Ver [`SECURITY.md`](SECURITY.md).
