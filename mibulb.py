"""Desktop app for a Mi / Yeelight Wi-Fi bulb over the local miIO protocol."""
import colorsys
import datetime as dt
import fcntl
import json
import os
import re
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

from PySide6.QtCore import Qt, QTime, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QProxyStyle,
                               QPushButton, QSlider, QSpinBox, QStyle, QSystemTrayIcon, QTimeEdit, QVBoxLayout,
                               QWidget)

from miio_lite import HELLO, Device, parse_header
from miqr import QrLogin

VERSION = "2.7.1"  # a release is the tag v<VERSION>; see "Releasing" in the README
CONFIG = Path.home() / ".config" / "mibulb.json"
# PyInstaller unpacks bundled files under _MEIPASS; from source they sit next to this file.
LOGO = str(Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "packaging" / "mibulb.svg")
DEFAULTS = {"ip": "", "token": "", "to_tray": True, "start_hidden": False, "theme": "dark", "presets": [],
            "sunset_daily": False, "sunset_start": "18:00", "sunset_end": "21:00", "sunset_bright": 1, "sunset_ct": 1700,
            "sunset_off": False}

# Rough colour of white light per kelvin, only for drawing the UI.
CT_STOPS = [(1700, (255, 138, 42)), (4000, (255, 241, 220)), (6500, (188, 212, 255))]


def gradient(colors):
    stops = ", ".join(f"stop:{i / (len(colors) - 1):.3f} {c}" for i, c in enumerate(colors))
    return f"qlineargradient(x1:0, y1:0, x2:1, y2:0, {stops})"


BRIGHT_SCALE = gradient(["#2a2a2e", "#fff3d6"])
TEMP_SCALE = gradient(["#%02x%02x%02x" % c for _, c in CT_STOPS])
HUE_SCALE = gradient(["#ff0000", "#ffff00", "#00ff00", "#00ffff", "#0000ff", "#ff00ff", "#ff0000"])

STYLE = """
QWidget { background: #17181c; color: #e8e9ed; font-size: 14px; }
QLabel#title { font-size: 20px; font-weight: 600; }
QLabel#muted { color: #8b8f99; }
QLabel#scale { color: #8b8f99; font-size: 11px; }
QPushButton { background: #24262d; border: 1px solid #30333b; border-radius: 10px; padding: 8px 14px; }
QPushButton:hover { background: #2c2f37; }
QPushButton:pressed { background: #202228; }
QLineEdit { background: #202228; border: 1px solid #30333b; border-radius: 8px; padding: 7px 10px; }
QLineEdit:focus { border-color: #ff6f91; }
QSlider { min-height: 26px; }
QSlider::groove:horizontal { height: 12px; border-radius: 6px; }
QSlider::handle:horizontal { width: 22px; margin: -5px 0; border-radius: 11px; background: #ffffff; border: 3px solid #17181c; }
QCheckBox { spacing: 10px; }
QCheckBox::indicator { width: 18px; height: 18px; border-radius: 5px; border: 1px solid #3a3d46; background: #202228; }
QCheckBox::indicator:checked { background: #ff6f91; border-color: #ff6f91; }
QMenu { background: #202228; border: 1px solid #30333b; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: 6px; }
QMenu::item:selected { background: #2c2f37; }
"""
# The light theme swaps the dark colours above one for one.
LIGHT = {"#17181c": "#f4f5f7", "#e8e9ed": "#1d1f24", "#8b8f99": "#6b707a", "#24262d": "#ffffff", "#2c2f37": "#e4e7ec",
         "#202228": "#eceef2", "#30333b": "#d5d8de", "#3a3d46": "#c3c7ce"}


def tone(color, theme):
    return LIGHT.get(color, color) if theme == "light" else color


def apply_theme(theme):
    css = re.sub("#[0-9a-f]{6}", lambda m: tone(m[0], theme), STYLE)
    if theme == "light":  # a white handle needs an edge to show on the pale end of the scales
        css += "QSlider::handle:horizontal { border-color: #b9bec7; }"
    QApplication.instance().setStyleSheet(css)


class JumpStyle(QProxyStyle):
    """A click on a slider's colour scale jumps straight to that value."""

    def styleHint(self, hint, *args):
        if hint == QStyle.SH_Slider_AbsoluteSetButtons:
            return Qt.LeftButton.value
        return super().styleHint(hint, *args)


def ct_color(kelvin):
    for (k0, c0), (k1, c1) in zip(CT_STOPS, CT_STOPS[1:]):
        if kelvin <= k1:
            t = max(0.0, (kelvin - k0) / (k1 - k0))
            return QColor(*(round(a + (b - a) * t) for a, b in zip(c0, c1)))
    return QColor(*CT_STOPS[-1][1])


def rgb_color(rgb):
    return QColor((rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255)


def hue_rgb(hue):
    r, g, b = colorsys.hsv_to_rgb(hue / 360, 1, 1)
    return (round(r * 255) << 16) | (round(g * 255) << 8) | round(b * 255)


def good_token(token):
    return bool(re.fullmatch("[0-9a-fA-F]{32}", token))


def day_minutes(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def load_config():
    return {**DEFAULTS, **(json.loads(CONFIG.read_text()) if CONFIG.exists() else {})}


def save_config(cfg):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    # Private from the start (the token gives full control of the bulb), and swapped in whole so a crash never leaves half a file.
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(cfg, f)
    os.replace(tmp, CONFIG)


def single_instance():
    """Returns a lock held for the app's lifetime, or None if another copy is running (two copies would overwrite each other's config)."""
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    lock = open(CONFIG.with_suffix(".lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        return None
    return lock


def discover(seconds=6):
    """Broadcast a miIO hello; returns {device id: ip} for every Xiaomi device that answers."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.settimeout(1)
    found, deadline = {}, time.time() + seconds
    try:
        while time.time() < deadline:
            # Bulbs answer unreliably (seen live), so repeat the hello every second.
            s.sendto(HELLO, ("<broadcast>", 54321))
            try:
                while True:
                    data, (ip, _) = s.recvfrom(1024)
                    try:
                        found[str(parse_header(data)[0])] = ip
                    except ValueError:  # not a miIO reply
                        pass
            except socket.timeout:
                pass
    except OSError:  # no network: empty result
        pass
    finally:
        s.close()
    return found


def wait_for(widget, fn):
    """Runs fn on a thread while the window keeps painting (a LAN scan takes 6 s); returns its result."""
    result = {}
    work = threading.Thread(target=lambda: result.update(value=fn()), daemon=True)
    work.start()
    widget.setEnabled(False)
    QApplication.setOverrideCursor(Qt.WaitCursor)
    while work.is_alive():
        QApplication.processEvents()
        time.sleep(0.05)
    QApplication.restoreOverrideCursor()
    widget.setEnabled(True)
    return result.get("value")


def pick_bulb(devices, parent):
    """Pick a light from the cloud device list; returns its dict or None."""
    lights = [d for d in devices if d.get("model", "").startswith("yeelink.light")] or devices
    if not lights:
        QMessageBox.warning(parent, "Mi account", "Logged in, but no devices were found on this account in any region.")
        return None
    if len(lights) == 1:
        return lights[0]
    names = [f"{d.get('name')} ({d.get('model')}, {d.get('localip') or 'no IP'}, ID {d.get('did')})" for d in lights]
    name, ok = QInputDialog.getItem(parent, "Pick bulb", "Which device?", names, 0, False)
    return lights[names.index(name)] if ok else None


def cloud_login(parent):
    """Show a Mi account QR code, wait for the login, then return the chosen device dict (or None)."""
    login, result = QrLogin(), {}
    try:
        png = login.start()
    except Exception as e:
        QMessageBox.critical(parent, "Mi account", f"Could not get a login QR code:\n{e}")
        return None
    dlg = QDialog(parent)
    dlg.setWindowTitle("Log in with Mi Home")
    qr = QLabel(alignment=Qt.AlignCenter)
    pixmap = QPixmap()
    pixmap.loadFromData(png)
    qr.setPixmap(pixmap)
    status = QLabel("Scan with Mi Home or your phone camera and log in,\nor log in on this PC.", alignment=Qt.AlignCenter)
    status.setObjectName("muted")
    browser = QPushButton("Open login page in browser")
    browser.clicked.connect(lambda: webbrowser.open(login.login_url))
    layout = QVBoxLayout(dlg)
    for w in (qr, status, browser):
        layout.addWidget(w)

    def work():
        try:
            login.wait()
            result["logged_in"] = True  # Qt widgets are not thread-safe: poll() updates the label
            result["devices"] = login.devices()
        except Exception as e:
            result["error"] = e

    def poll():
        if result.get("logged_in"):
            status.setText("Logged in, looking for your bulb…")
        if "devices" in result or "error" in result:
            dlg.accept()

    threading.Thread(target=work, daemon=True).start()
    timer = QTimer(dlg, interval=100)
    timer.timeout.connect(poll)
    timer.start()
    if dlg.exec() != QDialog.Accepted:
        print("setup: login window closed before the login finished", file=sys.stderr)
        return None
    if "error" in result:
        print(f"setup: login failed: {result['error']!r}", file=sys.stderr)
        QMessageBox.critical(parent, "Mi account", f"Login or device list failed:\n{result['error']}")
        return None
    # Setup diagnostics for the terminal; never print tokens.
    for d in result["devices"]:
        print(f"setup: cloud device {d.get('name')!r} model={d.get('model')} did={d.get('did')} ip={d.get('localip')!r} token={'yes' if d.get('token') else 'no'}", file=sys.stderr)
    return pick_bulb(result["devices"], parent)


class Settings(QDialog):
    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("Mi Bulb settings")
        self.setMinimumWidth(400)
        self.ip = QLineEdit(cfg["ip"], placeholderText="192.168.1.x")
        self.token = QLineEdit(cfg["token"], placeholderText="32 characters", echoMode=QLineEdit.Password)
        find = QPushButton("Find bulb with Mi account…")
        find.clicked.connect(self.find)
        self.to_tray = QCheckBox("Minimize and close to the system tray", checked=cfg["to_tray"])
        self.start_hidden = QCheckBox("Start hidden in the tray", checked=cfg["start_hidden"])
        self.theme = QComboBox()
        self.theme.addItem("Dark", "dark")
        self.theme.addItem("Light", "light")
        self.theme.setCurrentIndex(self.theme.findData(cfg["theme"]))
        theme_form = QFormLayout()
        theme_form.addRow("Theme", self.theme)
        self.daily = QCheckBox("Dim every evening (while the app runs)", checked=cfg["sunset_daily"])
        self.start, self.end = (QTimeEdit(QTime.fromString(cfg[k], "HH:mm"), displayFormat="HH:mm") for k in ("sunset_start", "sunset_end"))
        self.end_bright = QSpinBox(minimum=1, maximum=100, value=cfg["sunset_bright"], suffix=" %")
        self.end_ct = QSpinBox(minimum=1700, maximum=6500, singleStep=100, value=cfg["sunset_ct"], suffix=" K")
        self.off = QCheckBox("Turn off at the end", checked=cfg["sunset_off"])
        sunset_form = QFormLayout()
        sunset_form.addRow("Start", self.start)
        sunset_form.addRow("End", self.end)
        sunset_form.addRow("End brightness", self.end_bright)
        sunset_form.addRow("End warmth", self.end_ct)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)

        bulb_title = QLabel("Bulb")
        bulb_title.setObjectName("title")
        app_title = QLabel("App")
        app_title.setObjectName("title")
        sunset_title = QLabel("Sunset")
        sunset_title.setObjectName("title")
        sunset_hint = QLabel("A slow fade from Start to End, to the light below.")
        sunset_hint.setObjectName("muted")
        form = QFormLayout()
        form.addRow("IP address", self.ip)
        form.addRow("Token", self.token)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        version = QLabel(f"Mi Bulb {VERSION}")
        version.setStyleSheet(f"color: {tone('#8b8f99', cfg['theme'])};")
        for item in (bulb_title, form, find, sunset_title, sunset_hint, self.daily, sunset_form, self.off, app_title, self.to_tray, self.start_hidden,
                     theme_form, version, buttons):
            (layout.addLayout if isinstance(item, QFormLayout) else layout.addWidget)(item)

    def find(self):
        bulb = cloud_login(self)
        if not bulb:
            return
        ip, did = bulb.get("localip") or "", str(bulb.get("did", ""))
        if not ip:  # the cloud can have the token but no local IP: look for the device id on the LAN
            nearby = wait_for(self, discover)
            print(f"setup: LAN scan found {nearby}, looking for did={did!r}", file=sys.stderr)
            ip = nearby.get(did, "")
        if not ip:
            QMessageBox.information(self, "Bulb IP", f"Got the token, but the bulb (device ID {did}) did not answer on your network.\nEnter its IP from your router's device list.")
        self.ip.setText(ip)
        self.token.setText(bulb.get("token", ""))

    def save(self):
        ip, token = self.ip.text().strip(), self.token.text().strip()
        if not ip or not good_token(token):
            QMessageBox.warning(self, "Settings", "Enter the bulb's IP and its 32-character token, or use Find bulb.")
            return
        if self.start.time() == self.end.time():
            QMessageBox.warning(self, "Settings", "Sunset Start and End must be different times.")
            return
        self.cfg = {**self.cfg, "ip": ip, "token": token, "to_tray": self.to_tray.isChecked(), "start_hidden": self.start_hidden.isChecked(),
                    "theme": self.theme.currentData(), "sunset_daily": self.daily.isChecked(),
                    "sunset_start": self.start.time().toString("HH:mm"), "sunset_end": self.end.time().toString("HH:mm"),
                    "sunset_bright": self.end_bright.value(), "sunset_ct": self.end_ct.value(), "sunset_off": self.off.isChecked()}
        save_config(self.cfg)
        self.accept()


class Main(QWidget):
    def __init__(self, cfg, tray):
        super().__init__()
        self.cfg, self.tray, self.on, self.light, self.mode = cfg, tray, False, QColor("#fff1dc"), "ct"
        self.bulb = Device(cfg["ip"], cfg["token"], timeout=2)
        self.searched = False  # one LAN search per outage, so an unplugged bulb doesn't cost 6 s on every click
        self.fading, self.auto_day = False, None
        self.setWindowTitle("Mi Bulb")
        self.setFixedWidth(360)

        logo = QLabel()
        logo.setPixmap(QIcon(LOGO).pixmap(28, 28))
        title = QLabel("Mi Bulb")
        title.setObjectName("title")
        settings = QPushButton("Settings")
        settings.clicked.connect(self.open_settings)
        head = QHBoxLayout()
        head.addWidget(logo)
        head.addWidget(title)
        head.addStretch()
        head.addWidget(settings)

        self.power = QPushButton()
        self.power.setFixedSize(132, 132)
        self.power.setCursor(Qt.PointingHandCursor)
        self.power.clicked.connect(self.toggle)
        custom = QPushButton("Custom color…")
        custom.clicked.connect(self.pick_color)
        save = QPushButton("Save current…")
        save.clicked.connect(self.save_preset)
        self.sunset_button = QPushButton("Sunset")
        self.sunset_button.clicked.connect(self.sunset)
        buttons = QHBoxLayout()
        buttons.addWidget(custom)
        buttons.addWidget(save)
        self.presets = QGridLayout()
        self.presets.setSpacing(8)
        self.status = QLabel("")
        self.status.setObjectName("muted")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(6)
        layout.addLayout(head)
        layout.addSpacing(12)
        layout.addWidget(self.power, alignment=Qt.AlignCenter)
        layout.addSpacing(12)
        self.bright = self.add_slider(layout, "Brightness", 1, 100, BRIGHT_SCALE, "Dim", "Bright", lambda v: f"{v}%", self.set_bright)
        self.ct = self.add_slider(layout, "White", 1700, 6500, TEMP_SCALE, "Warm", "Cool", lambda v: f"{v} K", self.set_ct)
        self.hue = self.add_slider(layout, "Color", 0, 359, HUE_SCALE, "", "", lambda v: f"{v}°", self.set_hue)
        layout.addWidget(QLabel("Presets"))
        layout.addLayout(self.presets)
        layout.addSpacing(6)
        layout.addLayout(buttons)
        layout.addWidget(self.sunset_button)
        layout.addWidget(self.status)
        self.show_presets()
        clock = QTimer(self, interval=60_000)
        clock.timeout.connect(self.auto_sunset)
        clock.start()

    def add_slider(self, layout, name, lo, hi, scale, left, right, fmt, apply):
        value = QLabel()
        value.setObjectName("muted")
        top = QHBoxLayout()
        top.addWidget(QLabel(name))
        top.addStretch()
        top.addWidget(value)
        slider = QSlider(Qt.Horizontal, minimum=lo, maximum=hi)
        slider.setStyleSheet(f"QSlider::groove:horizontal {{ background: {scale}; }}")
        slider.setTracking(False)  # send once on release, not on every drag step
        slider.valueChanged.connect(apply)
        for signal in (slider.valueChanged, slider.sliderMoved):
            signal.connect(lambda v: value.setText(fmt(v)))
        ends = QHBoxLayout()
        for text in (left, right):
            label = QLabel(text)
            label.setObjectName("scale")
            ends.addWidget(label)
            ends.addStretch() if text == left else None
        layout.addLayout(top)
        layout.addWidget(slider)
        if left or right:
            layout.addLayout(ends)
        layout.addSpacing(8)
        return slider

    def send(self, cmd, params):
        if self.fading and cmd not in ("get_prop", "start_cf", "cron_add"):
            self.stop_sunset()  # the bulb keeps a flow running through set_bright (seen live), so stop it before any change
        # shortcut: calls block the window for up to ~4 s (2 s timeout, 1 retry) if the bulb is offline; move to a thread if that annoys.
        try:
            result = self.bulb.send(cmd, params, retry_count=1)
        except OSError as e:  # timed out: the router may have given the bulb a new IP
            if self.searched or not self.find_new_ip():
                self.searched = True
                self.show_status(f"Bulb not reachable: {e}", error=True)
                return None
            return self.send(cmd, params)
        except Exception as e:
            self.show_status(f"Bulb error: {e}", error=True)
            return None
        self.searched = False
        self.show_status("")
        return result

    def find_new_ip(self):
        """Looks for the bulb on the LAN: only the bulb itself answers its own token. Saves and switches to its IP."""
        self.searched = True
        self.show_status("Bulb not answering, searching the network…")
        def search():
            tried = {self.cfg["ip"]}
            for _ in range(3):  # the bulb often misses the first scan after a failed call (seen live)
                for ip in set(discover().values()) - tried:
                    tried.add(ip)
                    try:
                        Device(ip, self.cfg["token"], timeout=2).send("get_prop", ["power"])
                        return ip
                    except Exception:
                        pass
        ip = wait_for(self, search)
        if not ip:
            return False
        self.cfg["ip"] = ip
        save_config(self.cfg)
        self.bulb = Device(ip, self.cfg["token"], timeout=2)
        return True

    def show_status(self, text, error=False):
        self.status.setStyleSheet(f"color: {'#ff6b6b' if error else tone('#8b8f99', self.cfg['theme'])};")
        self.status.setText(text)

    def refresh(self):
        props = self.send("get_prop", ["power", "bright", "ct", "rgb", "color_mode", "hue", "sat", "flowing"])
        if not props:
            return
        for slider, value in ((self.bright, props[1]), (self.ct, props[2])):
            slider.blockSignals(True)  # showing the bulb's state must not send it back
            slider.setValue(int(value))
            slider.blockSignals(False)
        # color_mode: 1 = RGB, 2 = white (ct), 3 = HSV; the app treats HSV as a colour like RGB.
        self.mode = "rgb" if props[4] in ("1", "3") else "ct"
        if props[4] == "3":
            self.light = QColor.fromHsv(int(props[5]), int(props[6]) * 255 // 100, 255)
        elif props[4] == "1":
            self.light = rgb_color(int(props[3] or 0))
        if self.mode == "rgb":
            self.hue.blockSignals(True)
            self.hue.setValue(max(self.light.hsvHue(), 0))
            self.hue.blockSignals(False)
        else:
            self.light = ct_color(int(props[2]))
        for slider in (self.bright, self.ct, self.hue):
            slider.sliderMoved.emit(slider.value())  # update the value labels only
        self.show_power(props[0] == "on")
        self.show_fading(props[7] == "1")  # also a sunset started before the app was

    def show_fading(self, on):
        self.fading = on
        self.sunset_button.setText("Stop sunset" if on else "Sunset")
        self.sunset_action.setText(self.sunset_button.text())

    def fade_minutes(self):
        """Minutes left until End while between Start and End (the window may cross midnight); outside it, 30."""
        now = dt.datetime.now()
        start, end = day_minutes(self.cfg["sunset_start"]), day_minutes(self.cfg["sunset_end"])
        left = (end - now.hour * 60 - now.minute) % 1440
        if not 0 < left <= (end - start) % 1440:
            return 30
        # Wall-clock minutes, then real time: a fade across a daylight-saving change is an hour shorter or longer.
        at_end = (now + dt.timedelta(minutes=left)).replace(second=0, microsecond=0)
        return max(1, round((at_end.astimezone() - now.astimezone()).total_seconds() / 60))

    def sunset(self):
        """Fade to the end light by End. The bulb runs the fade (and the off timer) itself, so they finish even if the app is closed."""
        if self.fading:
            self.stop_sunset()
            return self.refresh()
        # Always: self.on can be stale (bulb switched off from Mi Home), and an off bulb ignores the fade (seen live).
        if self.send("set_power", ["on", "smooth", 300]) is None:
            return
        cfg, minutes = self.cfg, self.fade_minutes()
        # start_cf: run once and stay at the end (action 1); one step in white mode (2) to the end warmth and brightness.
        # The off is the bulb's sleep timer, not flow action 2: stop_cf would run that action and turn the bulb off on cancel (seen live).
        flow = f"{minutes * 60_000},2,{cfg['sunset_ct']},{cfg['sunset_bright']}"
        if self.send("start_cf", [1, 1, flow]) is not None and (not cfg["sunset_off"] or self.send("cron_add", [0, minutes]) is not None):
            self.on = True
            self.show_fading(True)
            QTimer.singleShot(minutes * 60_000 + 5000, self.refresh)  # show the end state when it's done

    def stop_sunset(self):
        self.show_fading(False)
        self.send("stop_cf", [])
        if self.cfg["sunset_off"]:  # the bulb has one sleep timer; leave one set elsewhere alone
            self.send("cron_del", [0, 0])

    def auto_sunset(self):
        now = dt.datetime.now()
        # A 5 minute window, as the minute timer can skip the exact minute.
        if not self.cfg["sunset_daily"] or self.auto_day == now.date() or (now.hour * 60 + now.minute - day_minutes(self.cfg["sunset_start"])) % 1440 >= 5:
            return
        props = self.send("get_prop", ["power", "flowing"])
        if props is None:
            return  # not answering: try again next minute, within the window
        self.auto_day = now.date()
        if props == ["on", "0"]:  # an off bulb stays off rather than lighting up just to fade out
            self.on = True
            self.sunset()

    def show_power(self, on):
        self.on = on
        theme = self.cfg["theme"]
        fill, text = (self.light.name(), "#17181c") if on else (tone("#24262d", theme), tone("#8b8f99", theme))
        self.power.setText("On" if on else "Off")
        self.power.setStyleSheet(f"QPushButton {{ background: {fill}; color: {text}; border: 6px solid {tone('#2c2f37', theme)}; border-radius: 66px; font-size: 22px; font-weight: 600; }}")
        icon = QIcon(LOGO)
        if not on:  # grey silhouette in the tray while the bulb is off
            pm = icon.pixmap(64, 64)
            painter = QPainter(pm)
            painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
            painter.fillRect(pm.rect(), QColor("#8b8f99"))
            painter.end()
            icon = QIcon(pm)
        self.tray.setIcon(icon)
        self.tray.setToolTip(f"Mi Bulb: {'on' if on else 'off'}, {self.bright.value()}%")

    def toggle(self):
        if self.send("set_power", ["off" if self.on else "on", "smooth", 300]) is not None:
            self.show_power(not self.on)

    def set_bright(self, v):
        if self.send("set_bright", [v, "smooth", 300]) is not None:
            self.show_power(self.on)  # refresh the tray tooltip

    def set_ct(self, v):
        if self.send("set_ct_abx", [v, "smooth", 300]) is not None:
            self.light, self.mode = ct_color(v), "ct"
            self.show_power(self.on)

    def set_rgb(self, rgb):
        if self.send("set_rgb", [rgb, "smooth", 300]) is not None:
            self.light, self.mode = rgb_color(rgb), "rgb"
            self.show_power(self.on)

    def set_hue(self, v):
        self.set_rgb(hue_rgb(v))

    def pick_color(self):
        color = QColorDialog.getColor(self.light, self, "Bulb color")
        if color.isValid():
            self.set_rgb(color.rgb() & 0xFFFFFF)

    def show_presets(self):
        """Rebuild the preset buttons and the tray menu (which lists the presets too)."""
        while item := self.presets.takeAt(0):
            item.widget().hide()  # deleteLater() only runs on a later event-loop pass
            item.widget().deleteLater()
        for i, p in enumerate(self.cfg["presets"]):
            color = ct_color(p["ct"]) if p["mode"] == "ct" else rgb_color(p["rgb"])
            chip = QPushButton(p["name"], toolTip=f"{p['bright']}% · right-click to delete")
            chip.setStyleSheet(f"QPushButton {{ background: {color.name()}; color: {'#17181c' if color.lightness() > 140 else '#ffffff'}; border: none; border-radius: 10px; padding: 10px 6px; font-weight: 600; }}")
            chip.clicked.connect(lambda _=False, p=p: self.apply_preset(p))
            chip.setContextMenuPolicy(Qt.CustomContextMenu)
            chip.customContextMenuRequested.connect(lambda pos, p=p, chip=chip: self.preset_menu(p, chip.mapToGlobal(pos)))
            self.presets.addWidget(chip, i // 3, i % 3)
        if not self.cfg["presets"]:
            hint = QLabel("Save the current light to switch back to it in one click.", wordWrap=True)
            hint.setObjectName("muted")
            self.presets.addWidget(hint, 0, 0)
        self.build_tray_menu()

    def build_tray_menu(self):
        menu = QMenu(self)
        for p in self.cfg["presets"]:
            menu.addAction(p["name"], lambda p=p: self.apply_preset(p))
        if self.cfg["presets"]:
            menu.addSeparator()
        menu.addAction("Show / hide", self.toggle_window)
        menu.addAction("Turn on / off", self.toggle)
        self.sunset_action = menu.addAction(self.sunset_button.text(), self.sunset)
        menu.addAction("Settings…", self.open_settings)
        menu.addSeparator()
        menu.addAction("Quit", QApplication.quit)
        old = self.tray.contextMenu()
        self.tray.setContextMenu(menu)
        if old:
            old.deleteLater()

    def save_preset(self):
        name, ok = QInputDialog.getText(self, "Save preset", "Name for the current light:")
        if not ok or not name.strip():
            return
        p = {"name": name.strip(), "mode": self.mode, "bright": self.bright.value(), "ct": self.ct.value(), "rgb": self.light.rgb() & 0xFFFFFF}
        # A preset with the same name is replaced, keeping its place.
        names = [q["name"] for q in self.cfg["presets"]]
        presets = list(self.cfg["presets"])
        if p["name"] in names:
            presets[names.index(p["name"])] = p
        else:
            presets.append(p)
        self.cfg["presets"] = presets
        save_config(self.cfg)
        self.show_presets()

    def preset_menu(self, p, pos):
        menu = QMenu(self)
        delete = menu.addAction(f"Delete “{p['name']}”")
        if menu.exec(pos) == delete:
            self.cfg["presets"] = [q for q in self.cfg["presets"] if q is not p]
            save_config(self.cfg)
            self.show_presets()

    def apply_preset(self, p):
        if self.send("set_power", ["on", "smooth", 300]) is None:
            return  # always: the bulb ignores colour changes while off, and self.on can be stale
        self.on = True
        if p["mode"] == "rgb":
            self.set_rgb(p["rgb"])
        else:
            self.set_ct(p["ct"])
        self.set_bright(p["bright"])
        self.refresh()  # move the sliders to the preset

    def open_settings(self):
        dlg = Settings(dict(self.cfg), self)
        if dlg.exec() == QDialog.Accepted:
            self.cfg = dlg.cfg
            apply_theme(self.cfg["theme"])
            self.show_power(self.on)
            self.bulb = Device(self.cfg["ip"], self.cfg["token"], timeout=2)
            self.searched = False
            self.refresh()

    def to_tray(self):
        return self.cfg["to_tray"] and self.tray.isVisible()

    def toggle_window(self):
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.showNormal()
            self.raise_()
            self.activateWindow()
            self.refresh()

    def closeEvent(self, event):
        if self.to_tray():
            event.ignore()
            self.hide()
        else:
            QApplication.quit()

    def changeEvent(self, event):
        if event.type() == event.Type.WindowStateChange and self.isMinimized() and self.to_tray():
            QTimer.singleShot(0, self.hide)
        super().changeEvent(event)


def main():
    if "--version" in sys.argv:
        print(f"Mi Bulb {VERSION}")
        return
    app = QApplication(sys.argv)
    app.setStyle(JumpStyle("Fusion"))
    app.setWindowIcon(QIcon(LOGO))
    app.setQuitOnLastWindowClosed(False)  # hiding to the tray must not quit; Main.closeEvent quits otherwise
    lock = single_instance()  # held until the app exits
    if not lock:
        QMessageBox.information(None, "Mi Bulb", "Mi Bulb is already running. Open it from the system tray.")
        return

    try:
        cfg = load_config()
    except ValueError as e:  # a hand-edited file; overwriting it would lose the token and presets
        QMessageBox.critical(None, "Mi Bulb", f"Could not read {CONFIG}:\n{e}\n\nFix or delete the file, then start Mi Bulb again.")
        return
    apply_theme(cfg["theme"])
    if not good_token(cfg["token"]):  # first run, or a bad token saved by 2.7 or older: settings page is the setup
        dlg = Settings(cfg)
        if dlg.exec() != QDialog.Accepted:
            sys.exit("Setup cancelled.")
        cfg = dlg.cfg

    tray = QSystemTrayIcon(QIcon(LOGO))
    win = Main(cfg, tray)
    tray.activated.connect(lambda reason: reason == QSystemTrayIcon.Trigger and win.toggle_window())
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray.show()
    if not (cfg["start_hidden"] and tray.isVisible()):
        win.show()
    QTimer.singleShot(0, win.refresh)  # read the bulb after the window and tray are up
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
