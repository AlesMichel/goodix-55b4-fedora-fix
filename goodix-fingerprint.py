#!/usr/bin/env python3
"""Otisky prstů – správce čtečky Goodix 27c6:55b4 na Fedoře (GTK4 + libadwaita).

Umí: zjistit stav čtečky, nainstalovat/aktualizovat ovladač libfprint-goodix55b4
z GitHubu, vrátit původní libfprint, naskenovat/ověřit/smazat otisky a zapnout
přihlašování otiskem (authselect).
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
from gi.repository import Adw, GLib, Gtk  # noqa: E402

REPO = "TheWeirdDev/libfprint-goodix55b4-milan"
BASE = f"https://github.com/{REPO}/releases/latest/download"
PKG = "libfprint-goodix55b4"
USB_IDS = {("27c6", "55b4"), ("27c6", "5584")}
USER = getpass.getuser()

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
        raise RuntimeError("Nepodařilo se zjistit verzi Fedory.")
    with urllib.request.urlopen(f"{BASE}/SHA256SUMS", timeout=20) as r:
        text = r.read().decode()
    info = parse_sums(text, fc)
    if not info:
        raise RuntimeError(f"Pro Fedoru {fc} není hotový balíček.")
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
        super().__init__(application_id="cz.alesmichel.GoodixFingerprint")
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
        self.win = Adw.ApplicationWindow(application=self, title="Otisky prstů",
                                         default_width=560, default_height=820)
        self.toasts = Adw.ToastOverlay()
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        self.refresh_btn = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Obnovit")
        self.refresh_btn.connect("clicked", lambda *_: self.refresh())
        header.pack_start(self.refresh_btn)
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
        self.cancel_btn = Gtk.Button(label="Zrušit", visible=False, halign=Gtk.Align.CENTER)
        self.cancel_btn.add_css_class("pill")
        self.cancel_btn.connect("clicked", self.on_cancel)
        for w in (self.status_icon, self.status_title, self.status_sub, self.progress, self.cancel_btn):
            inner.append(w)
        status_group.add(card)
        page.add(status_group)

        # ovladač
        drv = Adw.PreferencesGroup(title="Ovladač")
        self.row_sensor = Adw.ActionRow(title="Čtečka")
        self.row_installed = Adw.ActionRow(title="Nainstalovaný ovladač")
        self.row_latest = Adw.ActionRow(title="Nejnovější verze")
        self.install_btn = Gtk.Button(label="Instalovat", valign=Gtk.Align.CENTER, sensitive=False)
        self.install_btn.add_css_class("suggested-action")
        self.install_btn.connect("clicked", self.on_install)
        self.row_latest.add_suffix(self.install_btn)
        self.row_revert = Adw.ActionRow(title="Vrátit původní libfprint",
                                        subtitle="Odebere ovladač Goodix a vrátí balík z Fedory")
        self.revert_btn = Gtk.Button(label="Vrátit", valign=Gtk.Align.CENTER)
        self.revert_btn.add_css_class("destructive-action")
        self.revert_btn.connect("clicked", self.on_revert)
        self.row_revert.add_suffix(self.revert_btn)
        for r in (self.row_sensor, self.row_installed, self.row_latest, self.row_revert):
            drv.add(r)
        page.add(drv)

        # otisky
        self.fp_group = Adw.PreferencesGroup(title="Otisky",
                                             description="Prsty uložené pro uživatele " + USER)
        self.delete_all_btn = Gtk.Button(label="Smazat vše", valign=Gtk.Align.CENTER)
        self.delete_all_btn.add_css_class("flat")
        self.delete_all_btn.connect("clicked", self.on_delete_all)
        self.fp_group.set_header_suffix(self.delete_all_btn)
        self.empty_row = Adw.ActionRow(title="Žádný otisk zatím není uložený")
        self.fp_group.add(self.empty_row)
        page.add(self.fp_group)

        act = Adw.PreferencesGroup()
        self.finger_combo = Adw.ComboRow(title="Nový otisk",
                                         model=Gtk.StringList.new([n for _, n in FINGERS]))
        self.enroll_btn = Gtk.Button(label="Naskenovat", valign=Gtk.Align.CENTER)
        self.enroll_btn.add_css_class("suggested-action")
        self.enroll_btn.connect("clicked", self.on_enroll)
        self.finger_combo.add_suffix(self.enroll_btn)
        self.verify_row = Adw.ActionRow(title="Vyzkoušet otisk",
                                        subtitle="Ověří, jestli tě čtečka pozná")
        self.verify_btn = Gtk.Button(label="Ověřit", valign=Gtk.Align.CENTER)
        self.verify_btn.connect("clicked", self.on_verify)
        self.verify_row.add_suffix(self.verify_btn)
        act.add(self.finger_combo)
        act.add(self.verify_row)
        page.add(act)

        # přihlašování
        login = Adw.PreferencesGroup(title="Přihlašování")
        self.login_switch = Adw.SwitchRow(title="Přihlašování otiskem",
                                          subtitle="sudo, zamykací obrazovka a přihlášení")
        self.login_switch.connect("notify::active", self.on_login_toggled)
        login.add(self.login_switch)
        page.add(login)

        # výpis
        logg = Adw.PreferencesGroup()
        exp = Gtk.Expander(label="Podrobný výpis")
        self.log_view = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                                     top_margin=6, bottom_margin=6, left_margin=6, right_margin=6)
        sw = Gtk.ScrolledWindow(min_content_height=180, child=self.log_view)
        sw.add_css_class("card")
        exp.set_child(sw)
        logg.add(exp)
        page.add(logg)

        self.action_widgets = [self.refresh_btn, self.install_btn, self.revert_btn, self.enroll_btn,
                               self.verify_btn, self.login_switch, self.delete_all_btn, self.finger_combo]
        self.set_status("Zjišťuji stav…", "", ICON_FP)
        self.win.present()
        self.refresh()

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
        for w in self.action_widgets + [b for _, b in self.finger_rows]:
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
        for w in self.action_widgets + [b for _, b in self.finger_rows]:
            w.set_sensitive(True)
        self.install_btn.set_sensitive(self.latest is not None)
        self.verify_btn.set_sensitive(bool(self.fingers))

    def on_cancel(self, *_):
        self.cancelled = True
        if self.proc:
            self.proc.terminate()

    def run_stream(self, argv, on_line=None, on_exit=None):
        if self.running:
            # Čtečku smí mít v jednu chvíli jen jeden proces (jinak AlreadyInUse).
            # UI odemkne end_task() běžící akce.
            self.log("Jiná akce ještě běží, počkej na její konec.")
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
        self.row_latest.set_subtitle("Zjišťuji…")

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
        self.row_sensor.set_subtitle("Goodix 27c6:55b4 nalezena" if d["sensor"] else "Nenalezena")
        self.row_installed.set_subtitle(self.installed or "Není nainstalován (používá se libfprint z Fedory)")
        self.row_revert.set_visible(self.installed is not None)
        self.switch_guard = True
        self.login_switch.set_active(d["login"])
        self.switch_guard = False
        self.set_fingers(d["fingers"])
        if not d["sensor"]:
            self.set_status("Čtečka nenalezena", "Čtečka Goodix 27c6:55b4 není připojená.", ICON_WARN)
        elif not self.installed:
            self.set_status("Chybí ovladač", "Nainstaluj ovladač tlačítkem níže.", ICON_WARN)
        elif not d["fingers"]:
            self.set_status("Připraveno", "Zatím nemáš uložený žádný otisk. Vyber prst a naskenuj ho.", ICON_FP)
        else:
            self.set_status("Připraveno", f"Uložené otisky: {len(d['fingers'])}", ICON_FP)
        return False

    def apply_latest(self, latest):
        if isinstance(latest, Exception):
            self.latest = None
            self.row_latest.set_subtitle(f"Nepodařilo se zjistit: {latest}")
            self.install_btn.set_sensitive(False)
            return False
        self.latest = latest
        version = latest[2]
        if self.installed == version:
            self.row_latest.set_subtitle(f"{version} (máš aktuální)")
            self.install_btn.set_label("Přeinstalovat")
            self.install_btn.remove_css_class("suggested-action")
        else:
            self.row_latest.set_subtitle(version)
            self.install_btn.set_label("Aktualizovat" if self.installed else "Instalovat")
            self.install_btn.add_css_class("suggested-action")
        self.install_btn.set_sensitive(True)
        return False

    def set_fingers(self, fingers):
        self.fingers = fingers
        for row, _ in self.finger_rows:
            self.fp_group.remove(row)
        self.finger_rows = []
        self.empty_row.set_visible(not fingers)
        self.delete_all_btn.set_visible(bool(fingers))
        if not self.running:
            self.verify_btn.set_sensitive(bool(fingers))
        for f in fingers:
            row = Adw.ActionRow(title=FINGER_NAMES.get(f, f))
            row.add_prefix(Gtk.Image(icon_name=ICON_FP))
            btn = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER,
                             tooltip_text="Smazat otisk")
            btn.add_css_class("flat")
            btn.connect("clicked", self.on_delete_finger, f)
            row.add_suffix(btn)
            self.fp_group.add(row)
            self.finger_rows.append((row, btn))

    # ------------------------------------------------------------ otisky
    def on_enroll(self, *_):
        finger = FINGERS[self.finger_combo.get_selected()][0]
        if finger in self.fingers:
            self.confirm(f"Přepsat otisk – {FINGER_NAMES[finger]}?",
                         "Tenhle prst už je uložený. Skenování ho hned smaže a nahradí novým.",
                         "Přepsat", lambda: self._enroll(finger))
        else:
            self._enroll(finger)

    def _enroll(self, finger):
        name = FINGER_NAMES[finger]
        state = {"stage": 0, "done": None}
        self.set_status("Přilož prst na čtečku",
                        f"{name}: přikládej ho opakovaně, pokaždé trochu posunutý.", ICON_FP)
        self.start_task(cancellable=True, pulse=False)

        def on_line(line):
            m = re.search(r"Enroll result: (\S+)", line)
            if not m:
                return
            r = m.group(1)
            if r == "enroll-stage-passed":
                state["stage"] += 1
                self.progress.set_fraction(min(state["stage"] / 12, 0.95))
                self.set_status(f"Krok {state['stage']} hotový",
                                "Zvedni prst a přilož ho znovu, trochu jinak natočený.", ICON_FP)
            elif r == "enroll-completed":
                state["done"] = True
                self.progress.set_fraction(1)
                self.set_status("Otisk uložený", f"{name} je zaregistrovaný. Vyzkoušej ho tlačítkem Ověřit.", ICON_OK)
            elif r in ENROLL_RETRY:
                self.set_status("Zkus to znovu", ENROLL_RETRY[r], ICON_WARN)
            else:
                state["done"] = False
                self.set_status("Nepovedlo se", ENROLL_FAIL.get(r, r), ICON_ERR)

        def on_exit(rc):
            self.end_task()
            if self.cancelled:
                self.set_status("Zrušeno", "Registrace otisku byla přerušena.", ICON_WARN)
            elif state["done"] is None:
                self.set_status("Nepovedlo se", "Čtečka neodpověděla. Podívej se do podrobného výpisu.", ICON_ERR)
            self.refresh()

        self.run_stream(["fprintd-enroll", "-f", finger], on_line, on_exit)

    def on_verify(self, *_):
        state = {"done": None}
        self.set_status("Přilož prst na čtečku", "Ověřuji, jestli tě čtečka pozná…", ICON_FP)
        self.start_task(cancellable=True)

        def on_line(line):
            if any(t in line for t in ("No fingers enrolled", "has no fingers enrolled", "NoEnrolledPrints")):
                state["done"] = False
                self.set_status("Žádný otisk", "Nejdřív nějaký otisk naskenuj.", ICON_WARN)
                return
            m = re.search(r"Verify result: (\S+)", line)
            if not m:
                return
            r = m.group(1)
            if r == "verify-match":
                state["done"] = True
                self.set_status("Poznal tě", "Otisk sedí.", ICON_OK)
            elif r == "verify-no-match":
                state["done"] = False
                self.set_status("Nepoznal tě", "Zkus to znovu, případně naskenuj prst ještě jednou.", ICON_ERR)
            elif r in VERIFY_RETRY:
                self.set_status("Zkus to znovu", VERIFY_RETRY[r], ICON_WARN)
            else:
                state["done"] = False
                self.set_status("Nepovedlo se", r, ICON_ERR)

        def on_exit(rc):
            self.end_task()
            if self.cancelled:
                self.set_status("Zrušeno", "", ICON_WARN)
            elif state["done"] is None:
                self.set_status("Nepovedlo se", "Čtečka neodpověděla. Podívej se do podrobného výpisu.", ICON_ERR)

        self.run_stream(["fprintd-verify"], on_line, on_exit)

    def on_delete_finger(self, _btn, finger):
        self.confirm(f"Smazat otisk – {FINGER_NAMES.get(finger, finger)}?",
                     "Pro přihlašování ho pak budeš muset naskenovat znovu.", "Smazat",
                     lambda: self._delete_finger(finger))

    def _delete_finger(self, finger):
        self.start_task()

        def on_exit(rc):
            self.end_task()
            self.toast(f"{FINGER_NAMES.get(finger, finger)} smazán" if rc == 0 else "Mazání se nepovedlo")
            self.refresh()

        # fprintd-delete bere -f až ZA jménem uživatele; v pořadí "-f prst uživatel"
        # by „-f“ a název prstu bral jako uživatele a smazal VŠECHNY otisky.
        self.run_stream(["fprintd-delete", USER, "-f", finger], None, on_exit)

    def on_delete_all(self, *_):
        self.confirm("Smazat všechny otisky?",
                     "Budeš je muset naskenovat znovu.", "Smazat", self._delete_all)

    def _delete_all(self):
        self.start_task()

        def on_exit(rc):
            self.end_task()
            self.toast("Otisky smazány" if rc == 0 else "Mazání se nepovedlo")
            self.refresh()

        self.run_stream(["fprintd-delete", USER], None, on_exit)

    # ------------------------------------------------------------ ovladač
    def on_install(self, *_):
        if not self.latest:
            return
        name, sha, version = self.latest
        self.set_status("Stahuji ovladač…", name, ICON_FP)
        self.start_task()

        def worker():
            try:
                path = os.path.join(tempfile.mkdtemp(prefix="goodix55b4-"), name)
                urllib.request.urlretrieve(f"{BASE}/{name}", path)
                with open(path, "rb") as f:
                    digest = hashlib.sha256(f.read()).hexdigest()
                if digest != sha:
                    raise RuntimeError("Kontrolní součet nesedí, stažený soubor je poškozený.")
            except Exception as e:
                GLib.idle_add(self._install_failed, str(e))
                return
            GLib.idle_add(self._install_rpm, path, version, self.installed == version)

        threading.Thread(target=worker, daemon=True).start()

    def _install_failed(self, msg):
        self.end_task()
        self.log(msg)
        self.set_status("Stažení se nepovedlo", msg, ICON_ERR)
        return False

    def _install_rpm(self, path, version, reinstall):
        self.log(f"Staženo a ověřeno: {path}")
        self.set_status("Instaluji…", "Potvrď heslo administrátora.", ICON_FP)

        def on_exit(rc):
            shutil.rmtree(os.path.dirname(path), ignore_errors=True)
            self.end_task()
            if rc == 0:
                self.set_status("Ovladač nainstalovaný", f"Verze {version}. Teď naskenuj otisk.", ICON_OK)
            else:
                self.set_status("Instalace se nepovedla", "Podívej se do podrobného výpisu.", ICON_ERR)
            self.refresh()

        self.run_stream(["pkexec", "sh", "-c",
                         'dnf "$1" -y --allowerasing "$2" && systemctl restart fprintd', "sh",
                          "reinstall" if reinstall else "install", path],
                        None, on_exit)
        return False

    def on_revert(self, *_):
        self.confirm("Vrátit původní libfprint?",
                     "Čtečka Goodix pak přestane fungovat a uložené otisky nepůjdou použít.",
                     "Vrátit", self._revert)

    def _revert(self):
        self.set_status("Vracím původní libfprint…", "Potvrď heslo administrátora.", ICON_FP)
        self.start_task()

        def on_exit(rc):
            self.end_task()
            if rc == 0:
                self.set_status("Hotovo", "Používá se zase libfprint z Fedory.", ICON_OK)
            else:
                self.set_status("Nepovedlo se", "Podívej se do podrobného výpisu.", ICON_ERR)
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
                self.toast("Přihlašování otiskem zapnuté" if enable else "Přihlašování otiskem vypnuté")
            else:
                self.toast("Změna se nepovedla")
            self.refresh()

        action = "enable-feature" if enable else "disable-feature"
        self.run_stream(["pkexec", "authselect", action, "with-fingerprint"], None, on_exit)

    # ------------------------------------------------------------ dialog
    def confirm(self, heading, body, label, callback):
        dlg = Adw.AlertDialog(heading=heading, body=body)
        dlg.add_response("cancel", "Zrušit")
        dlg.add_response("ok", label)
        dlg.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_close_response("cancel")
        dlg.connect("response", lambda _d, r: callback() if r == "ok" else None)
        dlg.present(self.win)


if __name__ == "__main__":
    App().run(None)
