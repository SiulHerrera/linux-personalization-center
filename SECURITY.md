# Seguridad y privacidad de LPC

## 1. Principios

- **Sin telemetría, sin red.** LPC no abre conexiones salvo que el usuario pida
  abrir una carpeta/URL con `xdg-open`.
- **Sin secretos.** No lee credenciales, keyrings ni historiales. Los logs
  redactan cadenas que parezcan `password/token/secret/api_key`.
- **Sin privilegios.** Solo escribe bajo `$HOME`. No usa `sudo`, no toca
  `/etc`, no modifica kernel, paquetes, servicios ni firmware.
- **Reversible por diseño.** Toda escritura tiene snapshot previo, verificación
  y rollback automático si falla.

## 2. Modelo de amenazas

| Amenaza | Mitigación |
|---|---|
| Escritura parcial que deje el escritorio raro | Backup + verificación + restore automático |
| Pérdida de configuración del usuario | Snapshots en `~/.config/lpc/backups/`; historial JSONL |
| Archivo de tema malicioso (zip-slip, symlink, bomba) | Saneado de rutas, rechazo de enlaces, límites de tamaño/conteo |
| Fuente/archivo enorme | Límite 20 MB por archivo de backup; 50 MB por fuente |
| Claves de sistema bloqueadas por política | `IsPropertyLocked`; la UI deshabilita |
| Comando destructivo | No existe ninguna ruta que borre fuera de `$HOME`; guardas de raíz |
| Fuga de datos en logs | Redacción defensiva; solo ids/valores de ajustes |
| Secuestro de un archivo de config personal | `gtk.css` se modifica solo con una línea `@import` gestionada y backup |
| Escritura en `/etc` o `sudo` silencioso | No implementado; el módulo lo muestra como no soportado |

## 3. Permisos y alcance

LPC escribe exclusivamente en:

```
~/.config/lpc/                    configuración, perfiles, backups
~/.local/state/lpc/               logs, historial
~/.local/share/lpc/               manifiesto de assets instalados
~/.cache/lpc/                     miniaturas y extracción temporal
~/.config/gtk-3.0/                solo con acento o color de panel (gtk.css + lpc-accent.css)
~/.local/share/themes/            temas instalados por LPC
~/.local/share/icons/             iconos/cursores instalados por LPC
~/.local/share/fonts/lpc/         fuentes instaladas por LPC
~/.config/autostart/              solo si se activa el autostart del slideshow
```

No modifica:

- `/etc/lightdm`, `/etc/xdg`, `/usr/share`, `/var`, kernel, GRUB, systemd system.
- Configuración de otros usuarios.
- El panel se reinicia solo con confirmación explícita; no se matan procesos
  ajenos.

## 4. Backups

Cada operación crea `~/.config/lpc/backups/<timestamp>-<random>/`:

- `manifest.json` con versión, motivo, ajustes, scopes, propiedades xfconf
  (tipo GVariant + texto + si existían/bloqueadas), archivos con sha256/modo y
  rutas creadas/renombradas.
- Copias de archivos en `files/`.
- Directorio `0700`, manifiesto `0600` (creado con `mkstemp` + `chmod`).

La restauración:

- Usa `SetProperty`/`ResetProperty` contra xfconfd (no edita XML con el daemon
  vivo).
- Escribe archivos con `os.replace` atómico.
- Solo borra rutas creadas por LPC, con `_is_safe_to_delete()` (debe estar bajo
  `$HOME` y bajo raíces conocidas).
- Los directorios reemplazados se renombran a `<name>.lpc-backup-<ts>` y se
  restauran.

**Límites:** un backup no protege de un `rm -rf ~/.config/lpc` manual ni de un
fallo de disco. Para cambios masivos, exporta un perfil y copia la carpeta de
backups a otro medio.

## 5. Archivos de temas (no confiables)

`AssetManager` rechaza:

- Rutas absolutas, `..`, nombres vacíos.
- Symlinks, hardlinks, dispositivos, FIFOs.
- Más de 20 000 entradas o 500 MB expandidos.
- Formatos distintos de `.zip/.tar/.tar.gz/.tar.xz/.tar.bz2`.

Se extrae en un directorio temporal dentro de `~/.cache/lpc`, se valida la
estructura (`gtk-3.0/`, `xfwm4/`, `cursors/`, `index.theme`) y se mueve al
destino de usuario. Aun así, **el CSS de un tema puede cambiar el aspecto de tus
apps**; instala solo archivos de confianza y revisa el resultado.

## 6. Fuentes

- Solo se aceptan `.ttf/.otf/.ttc/.otc` de hasta 50 MB.
- Se copian a `~/.local/share/fonts/lpc/`.
- `fc-cache -f` se ejecuta como usuario.
- La eliminación solo se permite bajo `~/.local/share/fonts` o `~/.fonts`, con
  backup previo del archivo.

## 7. Acento GTK 3

Es la única modificación de un archivo existente del usuario. Mecanismo:

1. Backup de `gtk.css` y `lpc-accent.css` (si existen).
2. Escritura atómica de `lpc-accent.css` con `@define-color`.
3. Inserción de **una** línea al inicio de `gtk.css`:
   `@import url("lpc-accent.css");`
4. Al quitar el acento se elimina esa línea y el archivo, y se restaura desde el
   backup.

No se toca ninguna otra regla de `gtk.css`. Afecta solo a GTK 3; no a Xfwm4/Qt.

## 8. Pantalla de bloqueo

- LPC no edita `/etc/lightdm`, no usa AccountsService y no cambia el greeter.
- `light-locker-command`/`org.freedesktop.ScreenSaver.Lock` solo se invoca cuando
  el usuario pulsa **Bloquear ahora** y confirma.
- Los ajustes de tiempo van a xfce4-power-manager; si DPMS está desactivado por
  un autostart (`xset -dpms`), la UI lo advierte y no toca ese archivo.

## 9. Panel

- Posición/orientación se guardan en xfconf; el reinicio de `xfce4-panel` es una
  acción explícita con diálogo.
- No se eliminan plugins ni se reescriben archivos `.rc` de plugins.
- Si el panel no vuelve, se puede restaurar con `lpc backups list` +
  `lpc revert --backup <id> --yes --restart` o iniciar `xfce4-panel` manualmente.

## 10. Logs

- `~/.local/state/lpc/logs/lpc.log`, rotación 1 MB × 3.
- Se registran ids de ajustes, canales, resultados y errores; no contenidos de
  archivos ni credenciales.
- Filtro `RedactFilter` para `password|passwd|token|secret|api_key|authorization`.
- El historial guarda valores de ajustes (p. ej. rutas de fondos); no es un log
  de secretos.

## 11. Escritorio y sesión

- **X11**: se usan propiedades de ventana para verificar el fondo. No hay
  capturas de pantalla automáticas.
- **Wayland**: no validado; la detección lo reporta y algunas comprobaciones X11
  no estarían disponibles.
- **Modo dry-run** (`--dry-run` o `LPC_DRY_RUN=1`) no escribe ni crea backups.
- **Tests**: HOME/XDG aislados y `FakeXfconf`; nunca tocan la sesión real.

## 12. Recuperación de emergencia

Si algo va mal tras un cambio:

```bash
lpc backups list
lpc revert --yes                 # último cambio
lpc backups show <id>
lpc revert --backup <id> --yes
```

Si el panel no responde:

```bash
xfce4-panel -r
```

Si un tema rompe GTK:

```bash
lpc set appearance.gtk_theme Adwaita --yes
```

Los backups están en `~/.config/lpc/backups/`; puedes copiarlos a otro medio.

## 13. Reportar vulnerabilidades

Este es un proyecto personal. Abre un issue privado o escribe a
`lpc@example.invalid` (placeholder) con reproducción, impacto y versión. No
publiques exploits antes de que haya una corrección.

## 14. Datos y borrado

```bash
# conservar backups, borrar solo la app
./scripts/uninstall-user.sh

# borrar también configuración, backups e historial (irreversible)
./scripts/uninstall-user.sh --purge
# o, con el .deb:
rm -rf ~/.config/lpc ~/.local/state/lpc ~/.local/share/lpc ~/.cache/lpc
```
