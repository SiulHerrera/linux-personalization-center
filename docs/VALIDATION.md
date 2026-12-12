# Validación en vivo de LPC

## Estado

| Prueba | Ejecutada por el agente | Resultado |
|---|---|---|
| `unittest` (78 tests) | Sí | OK |
| `ruff check` | Sí | OK |
| `mypy src/lpc` | Sí | OK |
| Smoke GTK de las 8 páginas (offscreen) | Sí | OK |
| Arranque real de la GUI en XFCE | Sí, con `LPC_DRY_RUN=1` y XDG aislados | OK |
| **Aplicación real de ajustes en el escritorio** | **No** | Pendiente de tu aprobación |
| Reinicio del panel | No | Pendiente |
| Bloqueo de sesión | No | Pendiente |

El agente **no modificó** tu configuración: todas las pruebas de escritura usaron
un backend xfconf simulado. Esta guía es para que valides tú, con backup previo y
rollback en cada paso.

## 0. Preparación (5 minutos)

```bash
# Guarda una foto del estado actual
mkdir -p ~/lpc-validacion
PYTHONPATH=src python3 -m lpc capabilities --json > ~/lpc-validacion/capacidades-antes.json
PYTHONPATH=src python3 -m lpc export ~/lpc-validacion/perfil-antes.json
PYTHONPATH=src python3 -m lpc backups list
```

Si usas el `.deb`, sustituye `PYTHONPATH=src python3 -m lpc` por `lpc`.

Comprueba primero que puedes revertir:

```bash
lpc backups list          # debe haber backups o estar vacío sin error
lpc history --limit 5
```

> Consejo: prueba primero en una sesión XFCE de prueba o cierra documentos
> importantes. El panel se reiniciará solo en el paso 6, y solo si lo confirmas.

## 1. Solo lectura

```bash
lpc info
lpc capabilities
lpc settings wallpaper
lpc get wallpaper.image
lpc doctor
```

**Esperado:** XFCE 4.18, X11, adaptador `xfce`, matriz con `Parcial` en
apariencia/bloqueo/panel, `Soportado` en fondo/fuentes/perfiles. No se escribe
nada.

Abre la GUI en modo simulación:

```bash
LPC_DRY_RUN=1 lpc gui
```

**Esperado:** dashboard con tu hardware, sidebar con badges, botón *Aplicar
cambios* deshabilitado hasta modificar algo. Cierra la ventana.

## 2. Fondo: modo de ajuste (bajo riesgo)

```bash
ANTES="$(lpc get wallpaper.style)"
echo "Antes: $ANTES"

lpc set wallpaper.style 2 --yes      # mosaico
lpc get wallpaper.style              # debe devolver 2
lpc history --limit 3                # entrada applied con backup
xprop -root XFDESKTOP_IMAGE_FILE_0   # debe seguir mostrando tu imagen

lpc revert --yes                     # vuelve al valor anterior
test "$(lpc get wallpaper.style)" = "$ANTES" && echo "ROLLBACK OK"
```

**Esperado:** el escritorio cambia a mosaico y vuelve. Historial con `apply` y
`revert`. Backup en `~/.config/lpc/backups/`.

Si el fondo no cambia visualmente, revisa:
- ¿`xfdesktop` está corriendo? `busctl --user list | grep xfdesktop`
- ¿La propiedad X11 cambia? `xprop -root XFDESKTOP_IMAGE_FILE_0`
- Log: `lpc logs --lines 50`

## 3. Fondo: color (bajo riesgo)

```bash
ANTES="$(lpc get wallpaper.color1)"
lpc set wallpaper.color1 "#336699" --yes
lpc get wallpaper.color1
lpc revert --yes
test "$(lpc get wallpaper.color1)" = "$ANTES" && echo "ROLLBACK OK"
```

Con la imagen visible el color puede no notarse; es normal. Lo importante es que
el valor se lea de vuelta y se revierta.

## 4. Fondo: imagen (bajo riesgo)

Elige una imagen propia (no la muevas después de aplicarla):

```bash
IMG="$HOME/Pictures/prueba-lpc.jpg"
ANTES="$(lpc get wallpaper.image)"
lpc set wallpaper.image "$IMG" --yes
lpc get wallpaper.image
xprop -root XFDESKTOP_IMAGE_FILE_0   # debe mostrar $IMG
lpc revert --yes
test "$(lpc get wallpaper.image)" = "$ANTES" && echo "ROLLBACK OK"
```

**Esperado:** cambio inmediato y verificable, sin reiniciar el panel.

## 5. Tema GTK y Xfwm4 (riesgo bajo/medio)

```bash
GTK_ANTES="$(lpc get appearance.gtk_theme)"
WM_ANTES="$(lpc get appearance.wm_theme)"

lpc set appearance.gtk_theme Adwaita-dark --yes
lpc set appearance.wm_theme Adwaita-dark --yes
# abre una app GTK nueva para ver el cambio

lpc revert --yes                     # revierte el último (wm_theme)
lpc revert --yes                     # revierte el anterior (gtk_theme)
test "$(lpc get appearance.gtk_theme)" = "$GTK_ANTES" && echo "GTK OK"
test "$(lpc get appearance.wm_theme)" = "$WM_ANTES" && echo "WM OK"
```

Si no hay `Adwaita-dark` en `~/.themes`, el ajuste lo lista desde
`/usr/share/themes`. Comprueba con `lpc settings appearance`.

## 6. Panel: tamaño (riesgo bajo)

```bash
ANTES="$(lpc get panel.size)"
lpc set panel.size 34 --yes
lpc get panel.size
sleep 1
# Observa el panel; si no cambia, usa el botón "Reiniciar el panel" de la GUI
# o: lpc set panel.size 34 --yes --restart
lpc revert --yes
test "$(lpc get panel.size)" = "$ANTES" && echo "ROLLBACK OK"
```

## 7. Panel: posición (riesgo medio, requiere reinicio)

Solo si aceptas que el panel desaparezca y reaparezca:

```bash
ANTES="$(lpc get panel.position)"
lpc set panel.position top --yes --restart
lpc get panel.position
# El panel debe estar arriba.
lpc set panel.position "$ANTES" --yes --restart
```

Si el panel no vuelve:

```bash
xfce4-panel -r
lpc backups list
lpc revert --backup <id> --yes --restart
```

## 8. Fuentes (bajo riesgo)

```bash
mkdir -p ~/lpc-validacion/fuentes
cp /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf ~/lpc-validacion/fuentes/ 2>/dev/null || true

lpc fonts install ~/lpc-validacion/fuentes/*.ttf --yes
lpc fonts list
# Abre la GUI > Fuentes y previsualiza la familia
lpc fonts remove ~/lpc-validacion/fuentes/DejaVuSans.ttf --yes
```

**Esperado:** la copia va a `~/.local/share/fonts/lpc/`, `fc-cache` se refresca
y la eliminación deja backup. No se tocan fuentes del sistema.

## 9. Perfiles (bajo riesgo)

```bash
lpc export ~/lpc-validacion/perfil.json
lpc set wallpaper.style 4 --yes

lpc apply ~/lpc-validacion/perfil.json --dry-run
# muestra cambios sin escribir

lpc apply ~/lpc-validacion/perfil.json --yes
lpc revert --yes
```

**Esperado:** `--dry-run` no crea backups; `apply` valida y aplica en un batch
con backup; `revert` deshace.

## 10. Slideshow (parcial)

```bash
mkdir -p ~/lpc-validacion/slideshow
cp ~/Pictures/*.jpg ~/lpc-validacion/slideshow/ 2>/dev/null || true

LPC_DRY_RUN=1 lpc slideshow run --folder ~/lpc-validacion/slideshow --interval 60
# Ctrl+C para salir (en dry-run no cambia nada)

lpc slideshow enable --folder ~/lpc-validacion/slideshow --interval 300
cat ~/.config/autostart/lpc-slideshow.desktop
lpc slideshow disable
```

**Esperado:** autostart creado/eliminado; el runner real cambia el fondo cada
intervalo mientras LPC está abierto.

## 11. Bloqueo (opcional)

```bash
lpc lock --yes
```

Bloquea la sesión inmediatamente; necesitas tu contraseña. No lo ejecutes con
trabajo sin guardar. Los tiempos de apagado se configuran en la GUI; si DPMS está
desactivado, la UI lo advierte.

## 12. Verificación de backups e historial

```bash
ls -la ~/.config/lpc/backups/
lpc backups list
ID="$(lpc backups list | head -1 | awk '{print $1}')"
lpc backups show "$ID" | head -40
lpc history --limit 10
```

**Esperado:** manifiestos con `xfconf`, `files`, `settings`, `scopes`; historial
con valores `old`/`new` y `backup_id`.

## 13. Criterios de aceptación

- [ ] `lpc info` detecta XFCE 4.18 / X11 / GPU / resolución reales.
- [ ] La GUI abre, navega y busca sin errores.
- [ ] Cada cambio aplicado aparece en `lpc history`.
- [ ] Cada cambio tiene un backup restaurable.
- [ ] `lpc revert` restaura el valor anterior en fondo, tema y panel.
- [ ] Los módulos no soportados muestran el motivo y no escriben.
- [ ] El escritorio queda igual tras el rollback.
- [ ] No se ejecutó `sudo` ni se modificó `/etc`.

## 14. Qué no hacer en la validación

- No apliques posición de panel sin plan de reinicio.
- No bloquees la sesión con trabajo sin guardar.
- No instales temas de origen desconocido.
- No borres `~/.config/lpc/backups` antes de terminar.
- No uses `sudo` con LPC: no lo necesita y no está soportado.

## 15. Si algo falla

1. `lpc logs --lines 100`.
2. `lpc backups list` y `lpc revert --yes`.
3. Para el panel: `xfce4-panel -r`.
4. Para GTK: `lpc set appearance.gtk_theme Adwaita --yes`.
5. Abre un issue con la salida de `lpc doctor`, `lpc capabilities --json` y el
   `manifest.json` del backup afectado (revisa que no contenga rutas privadas).
