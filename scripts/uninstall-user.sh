#!/usr/bin/env bash
# Remove the per-user LPC installation. User settings/backups are kept unless
# --purge is passed (and confirmed).
set -euo pipefail

PREFIX="${PREFIX:-$HOME/.local}"
LIBDIR="$PREFIX/share/lpc"
BINDIR="$PREFIX/bin"
APPDIR="$PREFIX/share/applications"
ICONDIR="$PREFIX/share/icons/hicolor/scalable/apps"
PURGE=0
ASSUME_YES=0
for arg in "$@"; do
    case "$arg" in
        --purge) PURGE=1 ;;
        --yes|-y) ASSUME_YES=1 ;;
        *) echo "Unknown option: $arg" >&2; exit 2 ;;
    esac
done

# Safety: never operate on an empty or root prefix.
if [ -z "$PREFIX" ] || [ "$PREFIX" = "/" ]; then
    echo "Refusing to uninstall with an unsafe PREFIX." >&2
    exit 1
fi

remove_file() {
    if [ -e "$1" ]; then
        rm -f "$1"
        echo "Removed $1"
    fi
}

remove_file "$BINDIR/lpc"
remove_file "$APPDIR/lpc.desktop"
remove_file "$ICONDIR/lpc.svg"
if [ -d "$LIBDIR/lib/lpc" ]; then
    rm -rf "$LIBDIR/lib/lpc"
    echo "Removed $LIBDIR/lib/lpc"
fi
rmdir "$LIBDIR/lib" "$LIBDIR" 2>/dev/null || true

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPDIR" >/dev/null 2>&1 || true
fi

if [ "$PURGE" -eq 1 ]; then
    if [ "$ASSUME_YES" -ne 1 ]; then
        printf 'Delete ALL LPC settings, backups and history in %s? [y/N] ' "$HOME"
        read -r answer
        case "$answer" in
            y|Y|yes|s|si|sí) ;;
            *) echo "Keeping user data."; exit 0 ;;
        esac
    fi
    for path in "$HOME/.config/lpc" "$HOME/.local/state/lpc" "$HOME/.local/share/lpc" "$HOME/.cache/lpc"; do
        if [ -d "$path" ]; then
            rm -rf "$path"
            echo "Removed $path"
        fi
    done
fi

echo "Uninstalled LPC for $USER (user data kept)."
