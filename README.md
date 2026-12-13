# Goodix 55b4 fingerprint reader fix for Fedora

**English** | [Čeština](README.cs.md)

A GTK4/libadwaita app for the **Goodix 27c6:55b4** fingerprint reader
(e.g. Lenovo Yoga 6 13ABR8) on Fedora. The UI is in English and Czech; the
language follows the system and can be switched with the button in the window
header.

The reader works with the
[libfprint-goodix55b4](https://github.com/TheWeirdDev/libfprint-goodix55b4-milan)
driver, which replaces Fedora's `libfprint` package. This app does not ship the
driver, it only downloads and installs it.

<p align="center"><img src="screenshots/app-en.png" alt="Fingerprints app" width="420"></p>

## Features

- shows whether the reader is connected and which driver version is installed,
- downloads the latest driver RPM from GitHub, verifies its SHA256 and installs
  it (`pkexec dnf`),
- restores the stock `libfprint` from Fedora,
- enrolls, verifies and deletes fingerprints (`fprintd-enroll`,
  `fprintd-verify`, `fprintd-delete`),
- turns fingerprint login on and off (`authselect with-fingerprint`): lock
  screen, login, sudo and administrator password prompts.

## Requirements

- Fedora (tested on Fedora 43, GTK 4.20, libadwaita 1.8),
- `fprintd`, `authselect`, `python3-gobject`, `gtk4`, `libadwaita`,
- for the 55b4 reader, firmware flashed as described in the driver's
  instructions.

## Installation

```sh
git clone https://github.com/AlesMichel/goodix-55b4-fedora-fix.git
cd goodix-55b4-fedora-fix
./install.sh
```

The script installs the app for the current user only (`~/.local/bin` and
`~/.local/share/applications`). Missing packages are installed with
`sudo dnf`. The app then appears in the GNOME app menu as **Fingerprints**
(**Otisky prstů** in a Czech session).

Uninstall:

```sh
rm ~/.local/bin/goodix-fingerprint \
   ~/.local/share/applications/cz.alesmichel.GoodixFingerprint.desktop
rm -r ~/.config/goodix-fingerprint
```

## Good to know

- Enrolling a finger that is already enrolled deletes the old fingerprint and
  replaces it. The app asks before doing so.
- After logging in with a fingerprint, GNOME Keyring stays locked and asks for
  your password separately.
- Waking the laptop from sleep by touching the reader is not supported.

## License

MIT, see [LICENSE](LICENSE).
