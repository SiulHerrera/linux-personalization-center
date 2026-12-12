# Arquitectura de LPC

## 1. Principios

1. **Núcleo separado de la UI.** GUI y CLI comparten `LpcService`; ninguna vista
   escribe xfconf directamente.
2. **Descubrir antes de escribir.** Cada ajuste declara su soporte real; si el
   backend no está, se muestra `no soportado` con motivo.
3. **Transacción con verificación.** Validar → snapshot → escribir → recargar →
   releer y comparar → historial; rollback automático ante cualquier fallo.
4. **Solo usuario.** Nunca `sudo`, nunca `/etc`, nunca servicios del sistema.
5. **Honestidad.** No se simulan funciones inexistentes (p. ej. fondo de la
   pantalla de bloqueo en Light-locker 1.8).

## 2. Capas

```
┌──────────────────────────────┐   ┌──────────────────────────────┐
│ GUI GTK 3 (src/lpc/ui)       │   │ CLI (src/lpc/cli.py)         │
│ páginas, búsqueda, diálogos  │   │ argparse, mismos servicios   │
└──────────────┬───────────────┘   └──────────────┬───────────────┘
               └───────────────┬──────────────────┘
                       ┌───────▼────────┐
                       │ LpcService     │  validación, transacción,
                       │ core/service   │  historial, perfiles
                       └───┬────────┬───┘
             ┌─────────────┘        └──────────────┐
   ┌─────────▼─────────┐                 ┌─────────▼─────────┐
   │ Adapter (XFCE)    │                 │ BackupManager     │
   │ settings/write/   │                 │ History           │
   │ verify/reload     │                 │ Config/Profiles   │
   └─────────┬─────────┘                 └───────────────────┘
             │ Gio.DBusProxy
   ┌─────────▼───────────────────────────────────────────────┐
   │ org.xfce.Xfconf · xfdesktop · xfce4-panel · fontconfig  │
   └─────────────────────────────────────────────────────────┘
```

## 3. Estructura

```
src/lpc/
  app.py, cli.py, __main__.py
  core/
    paths.py         XDG + overrides LPC_* (testabilidad)
    errors.py        excepciones tipadas y códigos de salida
    logs.py          logging rotativo + redacción
    i18n.py          gettext + catálogos .mo
    config.py        preferencias propias (JSON atómico)
    model.py         Support/Risk/Kind, SettingDef/State, normalización
    xfconf.py        cliente D-Bus tipado de org.xfce.Xfconf
    capabilities.py  detección multi-señal del entorno
    backups.py       snapshots lógicos + archivos, restore seguro
    history.py       JSONL append-only
    profiles.py      export/import/plan de perfiles v1
    service.py       orquestación transaccional
    assets.py        temas/cursores/fuentes + manifiesto
    accent.py        CSS de acento GTK 3 gestionado
    slideshow.py     temporizador GLib + autostart
  adapters/
    base.py          interfaz + fallback honesto
    xfce.py          adaptador completo (36 ajustes)
    gnome.py         detección, solo lectura (no validado)
    kde.py           detección, solo lectura (no validado)
    generic.py       fallback de solo lectura
    registry.py      selección de adaptador
  ui/
    main_window.py   headerbar, sidebar, stack, búsqueda
    widgets.py       CSS, badges, diálogos, selectores
    pages/           dashboard, wallpaper, appearance, lock, fonts,
                     panel, profiles, app_settings, settings_page
```

## 4. Modelo de ajustes

`SettingDef` es metadato inmutable; `SettingState` es la instantánea en vivo.

```python
SettingDef(
    id="panel.position",
    module="panel",
    kind=Kind.CHOICE,
    label="Panel position",
    description="Move the panel to a screen edge...",
    choices=(Choice("top", "Top"), ...),
    risk=Risk.MEDIUM,
    requires_restart=True,
    confirm=True,
    scopes=("panel",),
    xfconf=None,  # el adaptador resuelve las claves
)
```

El adaptador devuelve estados con:

- `value` canónico (bool/int/float/str/color `#rrggbb[aa]`/choice).
- `support` + `reason` (motivo legible, traducido).
- `refs`: claves xfconf exactas que se van a escribir (para el backup).
- `choices` dinámicas (temas/fuentes instalados).
- `files` (para operaciones basadas en archivos).

`normalize_value()` valida tipos, rangos, colores y choices antes de tocar nada.

## 5. Adaptadores

Interfaz (`adapters/base.py`):

```python
environment() -> EnvironmentInfo
modules() -> list[ModuleInfo]
settings(module=None) -> list[SettingState]
write(state, value) -> None
verify(state, value) -> bool
reload(scopes) -> None
restart_panel() -> None
```

### XfceAdapter

- **Lectura** vía `XfconfClient` (Gio.DBusProxy).
- **Fondo**: resuelve `monitor<salida>` con XRandR (p. ej. `monitorLVDS-1`),
  escribe `image-path`, `last-image`, `image-show`, cada
  `workspaceN/last-image`, `image-style` y `color-style` para que el cambio se
  aplique sin ambigüedad; verifica `XFDESKTOP_IMAGE_FILE_0` con `xprop`.
- **Panel**: posición compuesta (`p=8;x=…;y=…` + `mode`) calculada desde el
  tamaño de pantalla; el resto de claves son directas. Reinicio explícito.
- **Apariencia**: `xsettings` (`Net/ThemeName`, `Net/IconThemeName`,
  `Gtk/CursorThemeName`, fuentes, `Gdk/WindowScalingFactor`) y `xfwm4`
  (`theme`, `title_font`, opacidades).
- **Energía**: `xfce4-power-manager` DPMS/blank/lock.
- **Temas/fuentes**: enumeración de `~/.themes`, `~/.local/share/themes`,
  `/usr/share/themes`, `~/.icons`, `~/.local/share/icons`, `/usr/share/icons`
  y `fc-list`.
- **No soportado**: fondo/notificaciones de bloqueo, span de fondo, span de
  panel, tema de sonido, color-scheme global.

### GNOME / KDE / Generic

Detectan el entorno y alimentan el dashboard, pero **no escriben**: no se han
validado en vivo y este proyecto prefiere negarse antes que corromper un
escritorio. El núcleo (perfiles, backups, historial) ya es independiente del
adaptador; implementar uno nuevo es añadir `settings()/write()/verify()`.

## 6. Detección de capacidades

Señales combinadas, porque un shell remoto/sandbox puede no tener variables:

1. `XDG_CURRENT_DESKTOP`, `DESKTOP_SESSION`, `XDG_SESSION_DESKTOP`, `GDMSESSION`.
2. Propietario de nombres D-Bus (`org.xfce.Xfconf`, `org.gnome.Shell`,
   `org.kde.plasmashell`).
3. Variables de sesión (`DISPLAY`, `WAYLAND_DISPLAY`, `XDG_SESSION_TYPE`) y
   `loginctl` como respaldo.
4. Herramientas instaladas (`xfconf-query`, `xfwm4`, `kwriteconfig*`…).
5. Lectura real de canales xfconf antes de declarar un módulo soportado.

La GUI y `lpc capabilities --json` muestran la misma información.

## 7. Transacción de escritura

```
apply(changes)
 ├─ 1. resolver estados y normalizar; abortar con lista de problemas
 ├─ 2. descartar valores que ya coinciden
 ├─ 3. deduplicar refs xfconf + archivos + scopes
 ├─ 4. BackupManager.create(...)  → ~/.config/lpc/backups/<ts>-<rand>/
 ├─ 5. adapter.write() por ajuste
 ├─ 6. adapter.reload(scopes)     (p. ej. xfdesktop --reload)
 ├─ 7. adapter.verify(valor) por ajuste
 │      └─ fallo → BackupManager.restore(); historial "failed"; return
 ├─ 8. historial "applied" por ajuste; prune de backups
 └─ 9. si se pidió reinicio de panel: restart_panel()
```

### Formato de backup

```json
{
  "version": 1,
  "id": "20261212T163000-ab12cd",
  "created": "2026-12-12T16:30:00+00:00",
  "reason": "Apply: wallpaper.style",
  "settings": ["wallpaper.style"],
  "scopes": ["wallpaper"],
  "xfconf": [
    {"channel": "xfce4-desktop",
     "property": "/backdrop/screen0/monitorLVDS-1/workspace0/image-style",
     "existed": true, "type": "i", "text": "1", "locked": false}
  ],
  "files": [{"path": "~/.config/gtk-3.0/gtk.css", "existed": true,
             "stored": "files/000-gtk.css", "sha256": "...", "mode": 420}],
  "created_paths": [],
  "renamed": []
}
```

La restauración usa `SetProperty`/`ResetProperty` contra xfconfd (nunca edita el
XML por detrás del daemon). Los archivos se escriben de forma atómica y solo se
borran rutas creadas por LPC, con guardas de `$HOME` y raíces permitidas.

## 8. Perfiles

- `format: "lpc-profile"`, `version: 1`.
- Valores canónicos por id; nunca claves xfconf crudas.
- `plan_profile()` devuelve cambios, avisos (desconocido, no soportado, bloqueado,
  inválido) e ignorados.
- `apply` usa el mismo `apply()` transaccional; un perfil no puede saltarse
  backups ni verificación.

## 9. Temas, cursores y fuentes

`AssetManager`:

- **Archivos**: `.zip`, `.tar`, `.tar.gz`, `.tar.xz`, `.tar.bz2`.
- **Saneado**: rutas absolutas/`..`, symlinks/hardlinks, dispositivos, >20 000
  archivos, >500 MB expandidos.
- **Detección**: `gtk-3.0/`, `gtk-4.0/`, `xfwm4/`, `cursors/`, `index.theme`
  con `[Icon Theme]`.
- **Instalación**: `~/.local/share/themes/<name>` o `~/.local/share/icons/<name>`.
  Si existe, se renombra a `<name>.lpc-backup-<ts>` y se registra en el backup.
- **Fuentes**: copia a `~/.local/share/fonts/lpc/` + `fc-cache -f`; eliminar solo
  rutas de usuario, con backup del archivo.

## 10. i18n

- Fuente de traducciones: `po/es.json` (msgid → msgstr) y `po/en.json`.
- `scripts/build_i18n.py` genera `.po` y `.mo` **sin `msgfmt`** (escritor MO
  propio), valida placeholders `{...}` y escribe
  `src/lpc/locale/<lang>/LC_MESSAGES/lpc.mo`.
- `lpc.core.i18n` usa `gettext`; `system` sigue `LANG/LANGUAGE`, y la página de
  ajustes guarda `es`/`en`/`system` para el próximo arranque.
- Los catálogos `.mo` se incluyen en el paquete.

## 11. GUI

- `Gtk.Application` + `Gtk.ApplicationWindow` con `Gtk.HeaderBar`.
- Sidebar `Gtk.ListBox`; `Gtk.Stack` sin transiciones (rendimiento en llvmpipe).
- `SettingsPage` se genera desde `SettingState`: switch, spin, combo, color,
  font button, selector de archivo o entry; botón **Aplicar cambios** agrupa el
  batch y confirma riesgos.
- Búsqueda global indexa id/etiqueta/descripción/módulo; al elegir un resultado
  navega a la página y enfoca el control.
- Las páginas renderizan en `Gtk.OffscreenWindow` para el smoke test.

## 12. CLI

`argparse` con subcomandos; `--dry-run` es global (se acepta antes o después del
subcomando). Las operaciones de escritura exigen `--yes` si no hay TTY. Códigos:
0 OK, 2 validación, 3 no soportado, 1 error general.

## 13. Empaquetado

- `packaging/build-deb.sh` construye un `.deb` `Architecture: all` con
  `dpkg-deb`, sin debhelper.
- Dependencias de sistema declaradas; sin wheels ni `pip`.
- `scripts/install-user.sh` para instalación sin sudo.
- El `.desktop` y el icono SVG viven en `assets/`.

## 14. Pruebas

- `tests/support.py`: `FakeXfconf` y `FakeAdapter` en memoria; HOME/XDG aislados.
- Unitarios: modelo, perfiles, backups, historial, servicio (éxito, fallo de
  escritura, fallo de verificación, rollback, dry-run, revert), assets
  (zip-slip, symlink tar), acento, slideshow, i18n, CLI.
- GUI: smoke test offscreen de las 8 páginas.
- Criterio: ningún test escribe en la configuración real; `LPC_DRY_RUN=1` en los
  flujos que podrían hacerlo.

## 15. Extensiones

Para añadir un ajuste XFCE:

1. Añade su `SettingDef` en `XfceAdapter.settings()` con `xfconf`/refs y
   `support` real.
2. Implementa su rama en `write()` si necesita encoding especial.
3. Añade la verificación (lectura de vuelta o propiedad X11).
4. Añade el string a `po/es.json` y ejecuta `scripts/build_i18n.py`.
5. Añade un test con `FakeXfconf`.

Para otro escritorio: implementa `BaseAdapter` con `settings/write/verify/reload`
y regístralo en `adapters/registry.py`; el resto (GUI, CLI, backups, perfiles)
funciona sin cambios.
