#!/bin/sh
# Nainstaluje aplikaci "Otisky prstů" pro aktuálního uživatele.
# Installs the "Fingerprints" app for the current user.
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
Name=Fingerprints
Name[cs]=Otisky prstů
Comment=Goodix reader: driver, fingerprint enrollment and verification
Comment[cs]=Čtečka Goodix: ovladač, skenování a ověření otisků
Exec="$BIN"
Icon=auth-fingerprint-symbolic
Categories=GTK;Settings;HardwareSettings;
Keywords=fingerprint;goodix;fprintd;login;otisk;otisky;
Keywords[cs]=otisk;prst;fingerprint;goodix;fprintd;přihlášení;
StartupNotify=true
StartupWMClass=$APP_ID
Terminal=false
EOF

if command -v desktop-file-validate >/dev/null 2>&1; then
    desktop-file-validate "$DESKTOP"
fi
update-desktop-database "$APPS" 2>/dev/null || true

echo "Hotovo / Done: „Otisky prstů“ / \"Fingerprints\" je v nabídce aplikací / is in the app menu."
