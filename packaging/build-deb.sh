#!/usr/bin/env bash
# Build the LPC Debian package without debhelper (only dpkg-deb is required).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

VERSION="$(python3 -c 'import sys; sys.path.insert(0, "src"); import lpc; print(lpc.__version__)')"
OUT="$ROOT/dist"
STAGE="$(mktemp -d "${TMPDIR:-/tmp}/lpc-deb.XXXXXX")"
PKG="$STAGE/lpc_${VERSION}_all"
trap 'rm -rf "$STAGE"' EXIT

mkdir -p "$PKG/DEBIAN" "$OUT"
mkdir -p "$PKG/usr/bin" "$PKG/usr/lib/python3/dist-packages" "$PKG/usr/share/applications"
mkdir -p "$PKG/usr/share/icons/hicolor/scalable/apps" "$PKG/usr/share/doc/lpc"

# Python package (runtime has no third-party pip dependencies).
cp -a src/lpc "$PKG/usr/lib/python3/dist-packages/lpc"
find "$PKG/usr/lib/python3/dist-packages/lpc" -type d -name '__pycache__' -prune -exec rm -rf {} +
find "$PKG/usr/lib/python3/dist-packages/lpc" -type f -name '*.pyc' -delete

cat > "$PKG/usr/bin/lpc" <<'PY'
#!/usr/bin/python3
"""Linux Personalization Center CLI."""
import sys

from lpc.cli import main

if __name__ == "__main__":
    sys.exit(main())
PY
chmod 0755 "$PKG/usr/bin/lpc"

cat > "$PKG/usr/bin/lpc-gui" <<'PY'
#!/usr/bin/python3
"""Linux Personalization Center GUI."""
import sys

from lpc.app import main

if __name__ == "__main__":
    sys.exit(main())
PY
chmod 0755 "$PKG/usr/bin/lpc-gui"

install -m 0644 assets/lpc.desktop "$PKG/usr/share/applications/lpc.desktop"
install -m 0644 assets/lpc.svg "$PKG/usr/share/icons/hicolor/scalable/apps/lpc.svg"

for doc in README.md INSTALL.md ARCHITECTURE.md SECURITY.md CHANGELOG.md docs/DISCOVERY.md docs/VALIDATION.md; do
    if [ -f "$ROOT/$doc" ]; then
        install -m 0644 "$ROOT/$doc" "$PKG/usr/share/doc/lpc/$(basename "$doc")"
    fi
done
install -m 0644 LICENSE "$PKG/usr/share/doc/lpc/LICENSE"

# The build environment may use a restrictive umask; installed files must be
# world-readable and binaries executable.
find "$PKG" -type d -exec chmod 0755 {} +
find "$PKG/usr/lib/python3/dist-packages/lpc" -type f -exec chmod 0644 {} +
find "$PKG/usr/share" -type f -exec chmod 0644 {} +
chmod 0755 "$PKG/usr/bin/lpc" "$PKG/usr/bin/lpc-gui"

cat > "$PKG/usr/share/doc/lpc/copyright" <<EOF
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: linux-personalization-center

Files: *
Copyright: 2026 LPC contributors
License: MIT
 Permission is hereby granted, free of charge, to any person obtaining a copy
 of this software and associated documentation files (the "Software"), to deal
 in the Software without restriction, including without limitation the rights
 to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 copies of the Software, and to permit persons to whom the Software is
 furnished to do so, subject to the following conditions:
 .
 The above copyright notice and this permission notice shall be included in all
 copies or substantial portions of the Software.
 .
 THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
 SOFTWARE.
EOF

INSTALLED_SIZE="$(du -sk "$PKG" | cut -f1)"
cat > "$PKG/DEBIAN/control" <<EOF
Package: lpc
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: all
Installed-Size: ${INSTALLED_SIZE}
Depends: python3 (>= 3.11), python3-gi, gir1.2-gtk-3.0, python3-gi-cairo, fontconfig, x11-utils, x11-xserver-utils
Recommends: xfce4, xfce4-power-manager, light-locker, xdg-utils
Maintainer: LPC contributors <lpc@example.invalid>
Homepage: https://example.invalid/linux-personalization-center
Description: reversible desktop personalization center for Linux
 LPC centralizes wallpaper, theme, icon, cursor, font, lock-screen timeout and
 XFCE panel customization behind native APIs (Xfconf/D-Bus/fontconfig).
 Every change is backed up under ~/.config/lpc/backups, recorded in a JSONL
 history, verified after writing and can be reverted. Unsupported features are
 reported honestly instead of simulated. The package has no telemetry and no
 third-party Python dependencies.
EOF

cat > "$PKG/DEBIAN/postinst" <<'SH'
#!/bin/sh
set -e
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t /usr/share/icons/hicolor || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
exit 0
SH
cat > "$PKG/DEBIAN/postrm" <<'SH'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
exit 0
SH
chmod 0755 "$PKG/DEBIAN/postinst" "$PKG/DEBIAN/postrm"

dpkg-deb --root-owner-group --build "$PKG" "$OUT/lpc_${VERSION}_all.deb" >/dev/null

echo "Built: $OUT/lpc_${VERSION}_all.deb"
echo "Install with: sudo apt install ./lpc_${VERSION}_all.deb"
echo "Run: lpc gui   (or lpc --help)"
