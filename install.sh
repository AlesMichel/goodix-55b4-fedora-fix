#!/bin/sh
# Nainstaluje aplikaci "Otisky prstů" pro aktuálního uživatele.
set -eu
cd "$(dirname "$0")"

APP_ID=cz.alesmichel.GoodixFingerprint
BIN="$HOME/.local/bin/goodix-fingerprint"
APPS="$HOME/.local/share/applications"
DESKTOP="$APPS/$APP_ID.desktop"

if [ ! -f goodix-fingerprint.py ]; then
    echo "Chybí goodix-fingerprint.py vedle install.sh." >&2
    exit 1
fi

# Závislosti instalovat jen tehdy, když chybí (jinak se zbytečně ptá na sudo).
missing=""
for pkg in python3-gobject gtk4 libadwaita fprintd authselect; do
    rpm -q "$pkg" >/dev/null 2>&1 || missing="$missing $pkg"
done
if [ -n "$missing" ]; then
    echo "Instaluji chybějící balíčky:$missing"
    sudo dnf install -y $missing
fi

mkdir -p "$HOME/.local/bin" "$APPS"
install -m 755 goodix-fingerprint.py "$BIN"

cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=Otisky prstů
Comment=Čtečka Goodix: ovladač, skenování a ověření otisků
Exec="$BIN"
Icon=auth-fingerprint-symbolic
Categories=GTK;Settings;HardwareSettings;
Keywords=otisk;fingerprint;goodix;fprintd;
StartupNotify=true
StartupWMClass=$APP_ID
Terminal=false
EOF

if command -v desktop-file-validate >/dev/null 2>&1; then
    desktop-file-validate "$DESKTOP"
fi
update-desktop-database "$APPS" 2>/dev/null || true

echo "Hotovo. Aplikaci najdeš v nabídce jako „Otisky prstů“."
