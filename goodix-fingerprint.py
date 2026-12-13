#!/usr/bin/env python3
"""Fingerprints – manager for the Goodix 27c6:55b4 fingerprint reader on Fedora.

Otisky prstů – správce čtečky Goodix 27c6:55b4 na Fedoře (GTK4 + libadwaita).

Shows the reader status, installs/updates the libfprint-goodix55b4 driver from
GitHub, restores the stock libfprint, enrolls/verifies/deletes fingerprints and
toggles fingerprint login (authselect). UI language: Czech when the system
locale is Czech, English otherwise.
"""
import getpass
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.request

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

APP_ID = "cz.alesmichel.GoodixFingerprint"
REPO = "TheWeirdDev/libfprint-goodix55b4-milan"
BASE = f"https://github.com/{REPO}/releases/latest/download"
PKG = "libfprint-goodix55b4"
USB_IDS = {("27c6", "55b4"), ("27c6", "5584")}
USER = getpass.getuser()


# ---------------------------------------------------------------- jazyk / language

CONFIG = os.path.join(GLib.get_user_config_dir(), "goodix-fingerprint", "language")


def ui_language():
    """Jazyk zvolený v aplikaci, jinak podle systému: 'cs' pro češtinu, jinak 'en'."""
    try:
        with open(CONFIG) as f:
            saved = f.read().strip()
        if saved in ("cs", "en"):
            return saved
    except OSError:
        pass
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var)
        if value:
            return "cs" if value.split(":")[0].lower().startswith("cs") else "en"
    return "en"


LANG = ui_language()

# Zdrojové texty jsou česky; tady je jejich anglický překlad.
EN = {
    # prsty
    "Pravý ukazováček": "Right index finger",
    "Levý ukazováček": "Left index finger",
    "Pravý prostředníček": "Right middle finger",
    "Levý prostředníček": "Left middle finger",
    "Pravý palec": "Right thumb",
    "Levý palec": "Left thumb",
    "Pravý prsteníček": "Right ring finger",
    "Levý prsteníček": "Left ring finger",
    "Pravý malíček": "Right little finger",
    "Levý malíček": "Left little finger",
    # hlášky čtečky
    "Snímek se nepovedl, přilož prst znovu.": "The scan failed, place your finger again.",
    "Prst byl na čtečce moc krátce, přilož ho znovu.": "Your finger was on the reader too briefly, place it again.",
    "Prst není uprostřed čtečky, přilož ho znovu.": "Your finger is not centered on the reader, place it again.",
    "Zvedni prst a přilož ho znovu.": "Lift your finger and place it again.",
    "Čtečka se odpojila. Zkus to znovu, případně restartuj počítač.":
        "The reader disconnected. Try again, or restart the computer.",
    "Čtečka už nemá místo na další otisk.": "The reader has no room for another fingerprint.",
    "Tenhle prst už je zaregistrovaný.": "This finger is already enrolled.",
    "Registrace se nepovedla.": "Enrollment failed.",
    "Neznámá chyba čtečky.": "Unknown reader error.",
    # systém
    "Nepodařilo se zjistit verzi Fedory.": "Could not detect the Fedora version.",
    "Pro Fedoru {fc} není hotový balíček.": "There is no prebuilt package for Fedora {fc}.",
    "Kontrolní součet nesedí, stažený soubor je poškozený.":
        "Checksum mismatch, the downloaded file is corrupted.",
    # okno
    "Otisky prstů": "Fingerprints",
    "Obnovit": "Refresh",
    "Jazyk": "Language",
    "Zrušit": "Cancel",
    "Ovladač": "Driver",
    "Čtečka": "Reader",
    "Nainstalovaný ovladač": "Installed driver",
    "Nejnovější verze": "Latest version",
    "Instalovat": "Install",
    "Aktualizovat": "Update",
    "Přeinstalovat": "Reinstall",
    "Vrátit původní libfprint": "Restore stock libfprint",
    "Odebere ovladač Goodix a vrátí balík z Fedory": "Removes the Goodix driver and restores the Fedora package",
    "Vrátit": "Restore",
    "Otisky": "Fingerprints",
    "Prsty uložené pro uživatele {user}": "Fingers enrolled for user {user}",
    "Smazat vše": "Delete all",
    "Žádný otisk zatím není uložený": "No fingerprint enrolled yet",
    "Nový otisk": "New fingerprint",
    "Naskenovat": "Enroll",
    "Vyzkoušet otisk": "Test fingerprint",
    "Ověří, jestli tě čtečka pozná": "Checks whether the reader recognizes you",
    "Ověřit": "Verify",
    "Přihlašování": "Login",
    "Přihlašování otiskem": "Fingerprint login",
    "sudo, zamykací obrazovka a přihlášení": "sudo, lock screen and login",
    "Podrobný výpis": "Details",
    "Smazat otisk": "Delete fingerprint",
    # stav
    "Zjišťuji stav…": "Checking status…",
    "Zjišťuji…": "Checking…",
    "Jiná akce ještě běží, počkej na její konec.": "Another action is still running, wait for it to finish.",
    "Goodix 27c6:55b4 nalezena": "Goodix 27c6:55b4 found",
    "Nenalezena": "Not found",
    "Není nainstalován (používá se libfprint z Fedory)": "Not installed (using libfprint from Fedora)",
    "Čtečka nenalezena": "Reader not found",
    "Čtečka Goodix 27c6:55b4 není připojená.": "The Goodix 27c6:55b4 reader is not connected.",
    "Chybí ovladač": "Driver missing",
    "Nainstaluj ovladač tlačítkem níže.": "Install the driver with the button below.",
    "Připraveno": "Ready",
    "Zatím nemáš uložený žádný otisk. Vyber prst a naskenuj ho.":
        "You have no fingerprint enrolled yet. Pick a finger and enroll it.",
    "Uložené otisky: {n}": "Enrolled fingerprints: {n}",
    "Nepodařilo se zjistit: {err}": "Could not check: {err}",
    "{version} (máš aktuální)": "{version} (up to date)",
    # otisky
    "Přepsat otisk – {finger}?": "Replace fingerprint – {finger}?",
    "Tenhle prst už je uložený. Skenování ho hned smaže a nahradí novým.":
        "This finger is already enrolled. Enrolling deletes it right away and replaces it.",
    "Přepsat": "Replace",
    "Přilož prst na čtečku": "Place your finger on the reader",
    "{finger}: přikládej ho opakovaně, pokaždé trochu posunutý.":
        "{finger}: place it repeatedly, slightly shifted each time.",
    "Krok {n} hotový": "Step {n} done",
    "Zvedni prst a přilož ho znovu, trochu jinak natočený.":
        "Lift your finger and place it again at a slightly different angle.",
    "Otisk uložený": "Fingerprint saved",
    "{finger} je zaregistrovaný. Vyzkoušej ho tlačítkem Ověřit.":
        "{finger} is enrolled. Test it with the Verify button.",
    "Zkus to znovu": "Try again",
    "Nepovedlo se": "Failed",
    "Zrušeno": "Cancelled",
    "Registrace otisku byla přerušena.": "Enrollment was interrupted.",
    "Čtečka neodpověděla. Podívej se do podrobného výpisu.": "The reader did not respond. See the details below.",
    "Ověřuji, jestli tě čtečka pozná…": "Checking whether the reader recognizes you…",
    "Žádný otisk": "No fingerprint",
    "Nejdřív nějaký otisk naskenuj.": "Enroll a fingerprint first.",
    "Poznal tě": "Recognized",
    "Otisk sedí.": "The fingerprint matches.",
    "Nepoznal tě": "Not recognized",
    "Zkus to znovu, případně naskenuj prst ještě jednou.": "Try again, or enroll the finger once more.",
    "Smazat otisk – {finger}?": "Delete fingerprint – {finger}?",
    "Pro přihlašování ho pak budeš muset naskenovat znovu.": "You will have to enroll it again to log in with it.",
    "Smazat": "Delete",
    "{finger} smazán": "{finger} deleted",
    "Mazání se nepovedlo": "Deletion failed",
    "Smazat všechny otisky?": "Delete all fingerprints?",
    "Budeš je muset naskenovat znovu.": "You will have to enroll them again.",
    "Otisky smazány": "Fingerprints deleted",
    # ovladač
    "Stahuji ovladač…": "Downloading driver…",
    "Stažení se nepovedlo": "Download failed",
    "Staženo a ověřeno: {path}": "Downloaded and verified: {path}",
    "Instaluji…": "Installing…",
    "Potvrď heslo administrátora.": "Confirm with the administrator password.",
    "Ovladač nainstalovaný": "Driver installed",
    "Verze {version}. Teď naskenuj otisk.": "Version {version}. Now enroll a fingerprint.",
    "Instalace se nepovedla": "Installation failed",
    "Podívej se do podrobného výpisu.": "See the details below.",
    "Vrátit původní libfprint?": "Restore stock libfprint?",
    "Čtečka Goodix pak přestane fungovat a uložené otisky nepůjdou použít.":
        "The Goodix reader will stop working and enrolled fingerprints will not be usable.",
    "Vracím původní libfprint…": "Restoring stock libfprint…",
    "Hotovo": "Done",
    "Používá se zase libfprint z Fedory.": "libfprint from Fedora is in use again.",
    # přihlašování
    "Přihlašování otiskem zapnuté": "Fingerprint login enabled",
    "Přihlašování otiskem vypnuté": "Fingerprint login disabled",
    "Změna se nepovedla": "The change failed",
}


def _(text):
    """Přeloží český zdrojový text do jazyka rozhraní."""
    return text if LANG == "cs" else EN.get(text, text)


FINGERS = [
    ("right-index-finger", "Pravý ukazováček"),
    ("left-index-finger", "Levý ukazováček"),
    ("right-middle-finger", "Pravý prostředníček"),
    ("left-middle-finger", "Levý prostředníček"),
    ("right-thumb", "Pravý palec"),
    ("left-thumb", "Levý palec"),
    ("right-ring-finger", "Pravý prsteníček"),
    ("left-ring-finger", "Levý prsteníček"),
    ("right-little-finger", "Pravý malíček"),
    ("left-little-finger", "Levý malíček"),
]
FINGER_NAMES = dict(FINGERS)


def finger_name(finger):
    return _(FINGER_NAMES[finger]) if finger in FINGER_NAMES else finger


ENROLL_RETRY = {
    "enroll-retry-scan": "Snímek se nepovedl, přilož prst znovu.",
    "enroll-swipe-too-short": "Prst byl na čtečce moc krátce, přilož ho znovu.",
    "enroll-finger-not-centered": "Prst není uprostřed čtečky, přilož ho znovu.",
    "enroll-remove-and-retry": "Zvedni prst a přilož ho znovu.",
}
ENROLL_FAIL = {
    "enroll-disconnected": "Čtečka se odpojila. Zkus to znovu, případně restartuj počítač.",
    "enroll-data-full": "Čtečka už nemá místo na další otisk.",
    "enroll-duplicate": "Tenhle prst už je zaregistrovaný.",
    "enroll-failed": "Registrace se nepovedla.",
    "enroll-unknown-error": "Neznámá chyba čtečky.",
}
VERIFY_RETRY = {
    "verify-retry-scan": "Snímek se nepovedl, přilož prst znovu.",
    "verify-swipe-too-short": "Prst byl na čtečce moc krátce, přilož ho znovu.",
    "verify-finger-not-centered": "Prst není uprostřed čtečky, přilož ho znovu.",
    "verify-remove-and-retry": "Zvedni prst a přilož ho znovu.",
}

ICON_FP = "auth-fingerprint-symbolic"
ICON_OK = "object-select-symbolic"
ICON_ERR = "dialog-error-symbolic"
ICON_WARN = "dialog-warning-symbolic"


# ---------------------------------------------------------------- systém

def _run(argv):
    try:
        r = subprocess.run(argv, capture_output=True, text=True,
                           env={**os.environ, "LC_ALL": "C"}, timeout=30)
        return r.returncode, r.stdout + r.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, str(e)


def fedora_version():
    try:
        with open("/etc/os-release") as f:
            for line in f:
                if line.startswith("VERSION_ID="):
                    return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return None


def sensor_present():
    root = "/sys/bus/usb/devices"
    try:
        for dev in os.listdir(root):
            try:
                with open(f"{root}/{dev}/idVendor") as v, open(f"{root}/{dev}/idProduct") as p:
                    if (v.read().strip(), p.read().strip()) in USB_IDS:
                        return True
            except OSError:
                continue
    except OSError:
        pass
    return False


def installed_version():
    rc, out = _run(["rpm", "-q", "--qf", "%{VERSION}-%{RELEASE}", PKG])
    return out.strip() if rc == 0 else None


def parse_sums(text, fc):
    """Vrátí (soubor, sha256, verze) balíčku pro danou verzi Fedory."""
    suffix = f".fc{fc}.x86_64.rpm"
    for line in text.splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        sha, name = parts[0], os.path.basename(parts[1])
        if re.fullmatch(re.escape(PKG) + r"-\d.*", name) and name.endswith(suffix):
            version = name[len(PKG) + 1:-len(".x86_64.rpm")]
            return name, sha, version
    return None


def latest_release():
    fc = fedora_version()
    if not fc:
        raise RuntimeError(_("Nepodařilo se zjistit verzi Fedory."))
    with urllib.request.urlopen(f"{BASE}/SHA256SUMS", timeout=20) as r:
        text = r.read().decode()
    info = parse_sums(text, fc)
    if not info:
        raise RuntimeError(_("Pro Fedoru {fc} není hotový balíček.").format(fc=fc))
    return info


def parse_fingers(text):
    return re.findall(r"#\d+:\s*(\S+)", text)


def enrolled_fingers():
    rc, out = _run(["fprintd-list", USER])
    return parse_fingers(out) if rc == 0 else []


def fingerprint_login_enabled():
    rc, out = _run(["authselect", "current"])
    return rc == 0 and "with-fingerprint" in out


# ---------------------------------------------------------------- aplikace

class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.connect("activate", self.on_activate)
        self.connect("shutdown", self.on_shutdown)
        self.proc = None
        self.running = False
        self.cancelled = False
        self.pulsing = False
        self.finger_rows = []
        self.installed = None
        self.latest = None
        self.switch_guard = False
        self.win = None
        self.fingers = []

    def on_shutdown(self, _app):
        # Nenechávat po zavření okna běžet fprintd-enroll/verify (drží čtečku).
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    # ------------------------------------------------------------ UI
    def on_activate(self, _app):
        if self.win:
            self.win.present()
            return
        if not self.lookup_action("lang"):
            lang_action = Gio.SimpleAction.new_stateful("lang", GLib.VariantType.new("s"),
                                                        GLib.Variant("s", LANG))
            lang_action.connect("change-state", self.on_language)
            self.add_action(lang_action)
        self.win = Adw.ApplicationWindow(application=self, title=_("Otisky prstů"),
                                         default_width=560, default_height=820)
        self.toasts = Adw.ToastOverlay()
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        self.refresh_btn = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text=_("Obnovit"))
        self.refresh_btn.connect("clicked", lambda *_a: self.refresh())
        header.pack_start(self.refresh_btn)
        menu = Gio.Menu()
        menu.append("Čeština", "app.lang::cs")
        menu.append("English", "app.lang::en")
        self.lang_btn = Gtk.MenuButton(icon_name="preferences-desktop-locale-symbolic",
                                       tooltip_text=_("Jazyk"), menu_model=menu)
        header.pack_end(self.lang_btn)
        view.add_top_bar(header)
        page = Adw.PreferencesPage()
        view.set_content(page)
        self.toasts.set_child(view)
        self.win.set_content(self.toasts)

        # stav
        status_group = Adw.PreferencesGroup()
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.add_css_class("card")
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8,
                        margin_top=18, margin_bottom=18, margin_start=18, margin_end=18)
        card.append(inner)
        self.status_icon = Gtk.Image(icon_name=ICON_FP, pixel_size=64)
        self.status_title = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
        self.status_title.add_css_class("title-3")
        self.status_sub = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
        self.status_sub.add_css_class("dimmed")
        self.progress = Gtk.ProgressBar(visible=False)
        self.cancel_btn = Gtk.Button(label=_("Zrušit"), visible=False, halign=Gtk.Align.CENTER)
        self.cancel_btn.add_css_class("pill")
        self.cancel_btn.connect("clicked", self.on_cancel)
        for w in (self.status_icon, self.status_title, self.status_sub, self.progress, self.cancel_btn):
            inner.append(w)
        status_group.add(card)
        page.add(status_group)

        # ovladač
        drv = Adw.PreferencesGroup(title=_("Ovladač"))
        self.row_sensor = Adw.ActionRow(title=_("Čtečka"))
        self.row_installed = Adw.ActionRow(title=_("Nainstalovaný ovladač"))
        self.row_latest = Adw.ActionRow(title=_("Nejnovější verze"))
        self.install_btn = Gtk.Button(label=_("Instalovat"), valign=Gtk.Align.CENTER, sensitive=False)
        self.install_btn.add_css_class("suggested-action")
        self.install_btn.connect("clicked", self.on_install)
        self.row_latest.add_suffix(self.install_btn)
        self.row_revert = Adw.ActionRow(title=_("Vrátit původní libfprint"),
                                        subtitle=_("Odebere ovladač Goodix a vrátí balík z Fedory"))
        self.revert_btn = Gtk.Button(label=_("Vrátit"), valign=Gtk.Align.CENTER)
        self.revert_btn.add_css_class("destructive-action")
        self.revert_btn.connect("clicked", self.on_revert)
        self.row_revert.add_suffix(self.revert_btn)
        for r in (self.row_sensor, self.row_installed, self.row_latest, self.row_revert):
            drv.add(r)
        page.add(drv)

        # otisky
        self.fp_group = Adw.PreferencesGroup(
            title=_("Otisky"), description=_("Prsty uložené pro uživatele {user}").format(user=USER))
        self.delete_all_btn = Gtk.Button(label=_("Smazat vše"), valign=Gtk.Align.CENTER)
        self.delete_all_btn.add_css_class("flat")
        self.delete_all_btn.connect("clicked", self.on_delete_all)
        self.fp_group.set_header_suffix(self.delete_all_btn)
        self.empty_row = Adw.ActionRow(title=_("Žádný otisk zatím není uložený"))
        self.fp_group.add(self.empty_row)
        page.add(self.fp_group)

        act = Adw.PreferencesGroup()
        self.finger_combo = Adw.ComboRow(title=_("Nový otisk"),
                                         model=Gtk.StringList.new([_(n) for _f, n in FINGERS]))
        self.enroll_btn = Gtk.Button(label=_("Naskenovat"), valign=Gtk.Align.CENTER)
        self.enroll_btn.add_css_class("suggested-action")
        self.enroll_btn.connect("clicked", self.on_enroll)
        self.finger_combo.add_suffix(self.enroll_btn)
        self.verify_row = Adw.ActionRow(title=_("Vyzkoušet otisk"),
                                        subtitle=_("Ověří, jestli tě čtečka pozná"))
        self.verify_btn = Gtk.Button(label=_("Ověřit"), valign=Gtk.Align.CENTER)
        self.verify_btn.connect("clicked", self.on_verify)
        self.verify_row.add_suffix(self.verify_btn)
        act.add(self.finger_combo)
        act.add(self.verify_row)
        page.add(act)

        # přihlašování
        login = Adw.PreferencesGroup(title=_("Přihlašování"))
        self.login_switch = Adw.SwitchRow(title=_("Přihlašování otiskem"),
                                          subtitle=_("sudo, zamykací obrazovka a přihlášení"))
        self.login_switch.connect("notify::active", self.on_login_toggled)
        login.add(self.login_switch)
        page.add(login)

        # výpis
        logg = Adw.PreferencesGroup()
        exp = Gtk.Expander(label=_("Podrobný výpis"))
        self.log_view = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                                     top_margin=6, bottom_margin=6, left_margin=6, right_margin=6)
        sw = Gtk.ScrolledWindow(min_content_height=180, child=self.log_view)
        sw.add_css_class("card")
        exp.set_child(sw)
        logg.add(exp)
        page.add(logg)

        self.action_widgets = [self.lang_btn, self.refresh_btn, self.install_btn, self.revert_btn, self.enroll_btn,
                               self.verify_btn, self.login_switch, self.delete_all_btn, self.finger_combo]
        self.set_status(_("Zjišťuji stav…"), "", ICON_FP)
        self.win.present()
        self.refresh()

    def on_language(self, action, value):
        """Uloží jazyk a postaví okno znovu."""
        global LANG
        if self.running or value.get_string() == LANG:
            return
        action.set_state(value)
        LANG = value.get_string()
        try:
            os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
            with open(CONFIG, "w") as f:
                f.write(LANG + "\n")
        except OSError:
            pass
        old, self.win, self.finger_rows = self.win, None, []
        self.on_activate(self)
        old.destroy()

    # ------------------------------------------------------------ pomocné
    def set_status(self, title, sub="", icon=None):
        self.status_title.set_label(title)
        self.status_sub.set_label(sub)
        self.status_sub.set_visible(bool(sub))
        if icon:
            self.status_icon.set_from_icon_name(icon)

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=text, timeout=4))

    def log(self, text):
        buf = self.log_view.get_buffer()
        buf.insert(buf.get_end_iter(), text + "\n")
        mark = buf.get_mark("end") or buf.create_mark("end", buf.get_end_iter(), False)
        buf.move_mark(mark, buf.get_end_iter())
        self.log_view.scroll_mark_onscreen(mark)

    def start_task(self, cancellable=False, pulse=True):
        self.cancelled = False
        for w in self.action_widgets + [b for _r, b in self.finger_rows]:
            w.set_sensitive(False)
        self.progress.set_visible(True)
        self.progress.set_fraction(0)
        self.cancel_btn.set_visible(cancellable)
        self.pulsing = pulse
        if pulse:
            GLib.timeout_add(120, self._pulse)

    def _pulse(self):
        if self.pulsing:
            self.progress.pulse()
        return self.pulsing

    def end_task(self):
        self.pulsing = False
        self.progress.set_visible(False)
        self.cancel_btn.set_visible(False)
        for w in self.action_widgets + [b for _r, b in self.finger_rows]:
            w.set_sensitive(True)
        self.install_btn.set_sensitive(self.latest is not None)
        self.verify_btn.set_sensitive(bool(self.fingers))

    def on_cancel(self, *_a):
        self.cancelled = True
        if self.proc:
            self.proc.terminate()

    def run_stream(self, argv, on_line=None, on_exit=None):
        if self.running:
            # Čtečku smí mít v jednu chvíli jen jeden proces (jinak AlreadyInUse).
            # UI odemkne end_task() běžící akce.
            self.log(_("Jiná akce ještě běží, počkej na její konec."))
            return
        self.running = True
        self.log("$ " + " ".join(argv))

        def worker():
            try:
                p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, bufsize=1, env={**os.environ, "LC_ALL": "C"})
            except OSError as e:
                GLib.idle_add(self._exit, on_exit, 127, str(e))
                return
            self.proc = p
            for line in p.stdout:
                GLib.idle_add(self._line, line.rstrip("\n"), on_line)
            rc = p.wait()
            self.proc = None
            GLib.idle_add(self._exit, on_exit, rc, None)

        threading.Thread(target=worker, daemon=True).start()

    def _line(self, line, cb):
        self.log(line)
        if cb:
            cb(line)
        return False

    def _exit(self, cb, rc, err):
        self.running = False
        if err:
            self.log(err)
        if cb:
            cb(rc)
        return False

    # ------------------------------------------------------------ obnovení stavu
    def refresh(self):
        self.row_latest.set_subtitle(_("Zjišťuji…"))

        def worker():
            data = dict(sensor=sensor_present(), installed=installed_version(),
                        fingers=enrolled_fingers(), login=fingerprint_login_enabled())
            GLib.idle_add(self.apply_local, data)
            try:
                latest = latest_release()
            except Exception as e:  # síť, GitHub…
                latest = e
            GLib.idle_add(self.apply_latest, latest)

        threading.Thread(target=worker, daemon=True).start()

    def apply_local(self, d):
        self.installed = d["installed"]
        self.row_sensor.set_subtitle(_("Goodix 27c6:55b4 nalezena") if d["sensor"] else _("Nenalezena"))
        self.row_installed.set_subtitle(self.installed or _("Není nainstalován (používá se libfprint z Fedory)"))
        self.row_revert.set_visible(self.installed is not None)
        self.switch_guard = True
        self.login_switch.set_active(d["login"])
        self.switch_guard = False
        self.set_fingers(d["fingers"])
        if not d["sensor"]:
            self.set_status(_("Čtečka nenalezena"), _("Čtečka Goodix 27c6:55b4 není připojená."), ICON_WARN)
        elif not self.installed:
            self.set_status(_("Chybí ovladač"), _("Nainstaluj ovladač tlačítkem níže."), ICON_WARN)
        elif not d["fingers"]:
            self.set_status(_("Připraveno"), _("Zatím nemáš uložený žádný otisk. Vyber prst a naskenuj ho."),
                            ICON_FP)
        else:
            self.set_status(_("Připraveno"), _("Uložené otisky: {n}").format(n=len(d["fingers"])), ICON_FP)
        return False

    def apply_latest(self, latest):
        if isinstance(latest, Exception):
            self.latest = None
            self.row_latest.set_subtitle(_("Nepodařilo se zjistit: {err}").format(err=latest))
            self.install_btn.set_sensitive(False)
            return False
        self.latest = latest
        version = latest[2]
        if self.installed == version:
            self.row_latest.set_subtitle(_("{version} (máš aktuální)").format(version=version))
            self.install_btn.set_label(_("Přeinstalovat"))
            self.install_btn.remove_css_class("suggested-action")
        else:
            self.row_latest.set_subtitle(version)
            self.install_btn.set_label(_("Aktualizovat") if self.installed else _("Instalovat"))
            self.install_btn.add_css_class("suggested-action")
        self.install_btn.set_sensitive(not self.running)
        return False

    def set_fingers(self, fingers):
        self.fingers = fingers
        for row, _b in self.finger_rows:
            self.fp_group.remove(row)
        self.finger_rows = []
        self.empty_row.set_visible(not fingers)
        self.delete_all_btn.set_visible(bool(fingers))
        if not self.running:
            self.verify_btn.set_sensitive(bool(fingers))
        for f in fingers:
            row = Adw.ActionRow(title=finger_name(f))
            row.add_prefix(Gtk.Image(icon_name=ICON_FP))
            btn = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER,
                             tooltip_text=_("Smazat otisk"), sensitive=not self.running)
            btn.add_css_class("flat")
            btn.connect("clicked", self.on_delete_finger, f)
            row.add_suffix(btn)
            self.fp_group.add(row)
            self.finger_rows.append((row, btn))

    # ------------------------------------------------------------ otisky
    def on_enroll(self, *_a):
        finger = FINGERS[self.finger_combo.get_selected()][0]
        if finger in self.fingers:
            self.confirm(_("Přepsat otisk – {finger}?").format(finger=finger_name(finger)),
                         _("Tenhle prst už je uložený. Skenování ho hned smaže a nahradí novým."),
                         _("Přepsat"), lambda: self._enroll(finger))
        else:
            self._enroll(finger)

    def _enroll(self, finger):
        name = finger_name(finger)
        state = {"stage": 0, "done": None}
        self.set_status(_("Přilož prst na čtečku"),
                        _("{finger}: přikládej ho opakovaně, pokaždé trochu posunutý.").format(finger=name),
                        ICON_FP)
        self.start_task(cancellable=True, pulse=False)

        def on_line(line):
            m = re.search(r"Enroll result: (\S+)", line)
            if not m:
                return
            r = m.group(1)
            if r == "enroll-stage-passed":
                state["stage"] += 1
                self.progress.set_fraction(min(state["stage"] / 12, 0.95))
                self.set_status(_("Krok {n} hotový").format(n=state["stage"]),
                                _("Zvedni prst a přilož ho znovu, trochu jinak natočený."), ICON_FP)
            elif r == "enroll-completed":
                state["done"] = True
                self.progress.set_fraction(1)
                self.set_status(_("Otisk uložený"),
                                _("{finger} je zaregistrovaný. Vyzkoušej ho tlačítkem Ověřit.").format(finger=name),
                                ICON_OK)
            elif r in ENROLL_RETRY:
                self.set_status(_("Zkus to znovu"), _(ENROLL_RETRY[r]), ICON_WARN)
            else:
                state["done"] = False
                self.set_status(_("Nepovedlo se"), _(ENROLL_FAIL.get(r, r)), ICON_ERR)

        def on_exit(rc):
            self.end_task()
            if self.cancelled:
                self.set_status(_("Zrušeno"), _("Registrace otisku byla přerušena."), ICON_WARN)
            elif state["done"] is None:
                self.set_status(_("Nepovedlo se"), _("Čtečka neodpověděla. Podívej se do podrobného výpisu."),
                                ICON_ERR)
            self.refresh()

        self.run_stream(["fprintd-enroll", "-f", finger], on_line, on_exit)

    def on_verify(self, *_a):
        state = {"done": None}
        self.set_status(_("Přilož prst na čtečku"), _("Ověřuji, jestli tě čtečka pozná…"), ICON_FP)
        self.start_task(cancellable=True)

        def on_line(line):
            if any(t in line for t in ("No fingers enrolled", "has no fingers enrolled", "NoEnrolledPrints")):
                state["done"] = False
                self.set_status(_("Žádný otisk"), _("Nejdřív nějaký otisk naskenuj."), ICON_WARN)
                return
            m = re.search(r"Verify result: (\S+)", line)
            if not m:
                return
            r = m.group(1)
            if r == "verify-match":
                state["done"] = True
                self.set_status(_("Poznal tě"), _("Otisk sedí."), ICON_OK)
            elif r == "verify-no-match":
                state["done"] = False
                self.set_status(_("Nepoznal tě"), _("Zkus to znovu, případně naskenuj prst ještě jednou."),
                                ICON_ERR)
            elif r in VERIFY_RETRY:
                self.set_status(_("Zkus to znovu"), _(VERIFY_RETRY[r]), ICON_WARN)
            else:
                state["done"] = False
                self.set_status(_("Nepovedlo se"), r, ICON_ERR)

        def on_exit(rc):
            self.end_task()
            if self.cancelled:
                self.set_status(_("Zrušeno"), "", ICON_WARN)
            elif state["done"] is None:
                self.set_status(_("Nepovedlo se"), _("Čtečka neodpověděla. Podívej se do podrobného výpisu."),
                                ICON_ERR)

        self.run_stream(["fprintd-verify"], on_line, on_exit)

    def on_delete_finger(self, _btn, finger):
        self.confirm(_("Smazat otisk – {finger}?").format(finger=finger_name(finger)),
                     _("Pro přihlašování ho pak budeš muset naskenovat znovu."), _("Smazat"),
                     lambda: self._delete_finger(finger))

    def _delete_finger(self, finger):
        self.start_task()

        def on_exit(rc):
            self.end_task()
            self.toast(_("{finger} smazán").format(finger=finger_name(finger)) if rc == 0
                       else _("Mazání se nepovedlo"))
            self.refresh()

        # fprintd-delete bere -f až ZA jménem uživatele; v pořadí "-f prst uživatel"
        # by „-f“ a název prstu bral jako uživatele a smazal VŠECHNY otisky.
        self.run_stream(["fprintd-delete", USER, "-f", finger], None, on_exit)

    def on_delete_all(self, *_a):
        self.confirm(_("Smazat všechny otisky?"), _("Budeš je muset naskenovat znovu."), _("Smazat"),
                     self._delete_all)

    def _delete_all(self):
        self.start_task()

        def on_exit(rc):
            self.end_task()
            self.toast(_("Otisky smazány") if rc == 0 else _("Mazání se nepovedlo"))
            self.refresh()

        self.run_stream(["fprintd-delete", USER], None, on_exit)

    # ------------------------------------------------------------ ovladač
    def on_install(self, *_a):
        if not self.latest:
            return
        name, sha, version = self.latest
        reinstall = self.installed == version
        self.set_status(_("Stahuji ovladač…"), name, ICON_FP)
        self.start_task()

        def worker():
            tmpdir = tempfile.mkdtemp(prefix="goodix55b4-")
            try:
                path = os.path.join(tmpdir, name)
                urllib.request.urlretrieve(f"{BASE}/{name}", path)
                with open(path, "rb") as f:
                    digest = hashlib.sha256(f.read()).hexdigest()
                if digest != sha:
                    raise RuntimeError(_("Kontrolní součet nesedí, stažený soubor je poškozený."))
            except Exception as e:
                shutil.rmtree(tmpdir, ignore_errors=True)
                GLib.idle_add(self._install_failed, str(e))
                return
            GLib.idle_add(self._install_rpm, path, version, reinstall)

        threading.Thread(target=worker, daemon=True).start()

    def _install_failed(self, msg):
        self.end_task()
        self.log(msg)
        self.set_status(_("Stažení se nepovedlo"), msg, ICON_ERR)
        return False

    def _install_rpm(self, path, version, reinstall):
        self.log(_("Staženo a ověřeno: {path}").format(path=path))
        self.set_status(_("Instaluji…"), _("Potvrď heslo administrátora."), ICON_FP)

        def on_exit(rc):
            shutil.rmtree(os.path.dirname(path), ignore_errors=True)
            self.end_task()
            if rc == 0:
                self.set_status(_("Ovladač nainstalovaný"),
                                _("Verze {version}. Teď naskenuj otisk.").format(version=version), ICON_OK)
            else:
                self.set_status(_("Instalace se nepovedla"), _("Podívej se do podrobného výpisu."), ICON_ERR)
            self.refresh()

        self.run_stream(["pkexec", "sh", "-c",
                         'dnf "$1" -y --allowerasing "$2" && systemctl restart fprintd', "sh",
                         "reinstall" if reinstall else "install", path],
                        None, on_exit)
        return False

    def on_revert(self, *_a):
        self.confirm(_("Vrátit původní libfprint?"),
                     _("Čtečka Goodix pak přestane fungovat a uložené otisky nepůjdou použít."),
                     _("Vrátit"), self._revert)

    def _revert(self):
        self.set_status(_("Vracím původní libfprint…"), _("Potvrď heslo administrátora."), ICON_FP)
        self.start_task()

        def on_exit(rc):
            self.end_task()
            if rc == 0:
                self.set_status(_("Hotovo"), _("Používá se zase libfprint z Fedory."), ICON_OK)
            else:
                self.set_status(_("Nepovedlo se"), _("Podívej se do podrobného výpisu."), ICON_ERR)
            self.refresh()

        self.run_stream(["pkexec", "sh", "-c",
                         f"dnf swap -y {PKG} libfprint && systemctl restart fprintd"], None, on_exit)

    # ------------------------------------------------------------ přihlašování
    def on_login_toggled(self, row, _pspec):
        if self.switch_guard:
            return
        enable = row.get_active()
        self.start_task()

        def on_exit(rc):
            self.end_task()
            if rc == 0:
                self.toast(_("Přihlašování otiskem zapnuté") if enable else _("Přihlašování otiskem vypnuté"))
            else:
                self.toast(_("Změna se nepovedla"))
            self.refresh()

        action = "enable-feature" if enable else "disable-feature"
        self.run_stream(["pkexec", "authselect", action, "with-fingerprint"], None, on_exit)

    # ------------------------------------------------------------ dialog
    def confirm(self, heading, body, label, callback):
        dlg = Adw.AlertDialog(heading=heading, body=body)
        dlg.add_response("cancel", _("Zrušit"))
        dlg.add_response("ok", label)
        dlg.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_close_response("cancel")
        dlg.connect("response", lambda _d, r: callback() if r == "ok" else None)
        dlg.present(self.win)


if __name__ == "__main__":
    App().run(None)
