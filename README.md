# Otisky prstů – čtečka Goodix 27c6:55b4 na Fedoře

Jednoduchá aplikace v GTK4 a libadwaita pro čtečku otisků **Goodix 27c6:55b4**
(např. Lenovo Yoga 6 13ABR8) na Fedoře. Rozhraní je česky.

Čtečka funguje s ovladačem
[libfprint-goodix55b4](https://github.com/TheWeirdDev/libfprint-goodix55b4-milan),
který nahrazuje balík `libfprint` z Fedory. Aplikace ten ovladač neobsahuje,
jen ho umí stáhnout a nainstalovat.

## Co umí

- ukázat, jestli je čtečka připojená a jaká verze ovladače je nainstalovaná,
- stáhnout nejnovější RPM ovladače z GitHubu, ověřit jeho SHA256 a nainstalovat
  ho (`pkexec dnf`),
- vrátit původní `libfprint` z Fedory,
- naskenovat, ověřit a smazat otisky (`fprintd-enroll`, `fprintd-verify`,
  `fprintd-delete`),
- zapnout a vypnout přihlašování otiskem (`authselect with-fingerprint`): zamykací
  obrazovka, přihlášení, sudo a okna pro heslo administrátora.

## Požadavky

- Fedora (testováno na Fedoře 43, GTK 4.20, libadwaita 1.8),
- `fprintd`, `authselect`, `python3-gobject`, `gtk4`, `libadwaita`,
- u čtečky 55b4 nahraný firmware podle návodu k ovladači.

## Instalace

```sh
git clone https://github.com/AlesMichel/goodix-fingerprint.git
cd goodix-fingerprint
./install.sh
```

Skript nainstaluje aplikaci jen pro aktuálního uživatele (`~/.local/bin` a
`~/.local/share/applications`). Chybějící balíčky doinstaluje přes `sudo dnf`.
Pak aplikaci najdete v nabídce GNOME jako **Otisky prstů**.

Odinstalace:

```sh
rm ~/.local/bin/goodix-fingerprint \
   ~/.local/share/applications/cz.alesmichel.GoodixFingerprint.desktop
```

## Dobré vědět

- Skenování prstu, který už je uložený, starý otisk smaže a nahradí novým.
  Aplikace se před tím zeptá.
- Po prvním přihlášení otiskem se neodemkne GNOME Keyring a zeptá se na heslo
  zvlášť.
- Probuzení notebooku ze spánku dotykem čtečky není podporované.

## Licence

MIT, viz [LICENSE](LICENSE).
