#!/usr/bin/env bash
# Install LPC for the current user without sudo.
# Runtime dependencies are distribution packages (python3-gi, gir1.2-gtk-3.0).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PREFIX="${PREFIX:-$HOME/.local}"
LIBDIR="$PREFIX/share/lpc"
BINDIR="$PREFIX/bin"
APPDIR="$PREFIX/share/applications"
ICONDIR="$PREFIX/share/icons/hicolor/scalable/apps"

if ! python3 -c 'import gi; gi.require_version("Gtk","3.0"); from gi.repository import Gtk' 2>/dev/null; then
    echo "Error: missing PyGObject/GTK 3." >&2
    echo "On Debian/Ubuntu: sudo apt install python3-gi gir1.2-gtk-3.0 python3-gi-cairo" >&2
    exit 1
fi

mkdir -p "$LIBDIR/lib" "$BINDIR" "$APPDIR" "$ICONDIR"
rm -rf "$LIBDIR/lib/lpc"
cp -a "$ROOT/src/lpc" "$LIBDIR/lib/lpc"
find "$LIBDIR/lib/lpc" -type d -name '__pycache__' -prune -exec rm -rf {} +

cat > "$BINDIR/lpc" <<EOF
#!/bin/sh
export PYTHONPATH="$LIBDIR/lib\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m lpc "\$@"
EOF
chmod 0755 "$BINDIR/lpc"

sed "s|^Exec=lpc gui|Exec=$BINDIR/lpc gui|; s|^TryExec=lpc|TryExec=$BINDIR/lpc|" \
    "$ROOT/assets/lpc.desktop" > "$APPDIR/lpc.desktop"
install -m 0644 "$ROOT/assets/lpc.svg" "$ICONDIR/lpc.svg"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPDIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t "$PREFIX/share/icons/hicolor" >/dev/null 2>&1 || true
fi

cat <<EOF
Installed for $USER:
  $BINDIR/lpc
  $LIBDIR/lib/lpc
  $APPDIR/lpc.desktop
  $ICONDIR/lpc.svg

Make sure $BINDIR is in your PATH, then run:
  lpc gui
  lpc --help
EOF
