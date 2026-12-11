"""Run: .venv/bin/python -m unittest -v   (no bulb, display or network needed)."""
import base64
import datetime as dt
import hashlib
import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from cryptography.hazmat.decrepit.ciphers.algorithms import ARC4  # noqa: E402
from cryptography.hazmat.primitives.ciphers import Cipher  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QSystemTrayIcon  # noqa: E402

import mibulb  # noqa: E402
import miio_lite  # noqa: E402
import miqr  # noqa: E402

app = QApplication.instance() or QApplication([])


class FakeBulb:
    """Answers like a Yeelight bulb and records every command."""

    def __init__(self, *args, **kwargs):
        self.sent, self.flows = [], []
        self.state = {"power": "on", "bright": "62", "ct": "2700", "rgb": "0", "mode": "2", "hue": "0", "sat": "0", "flowing": "0"}

    def send(self, cmd, params, retry_count=None):
        self.sent.append((cmd, params[0] if params else None))
        if cmd == "get_prop":
            names = {"color_mode": "mode"}
            return [self.state[names.get(p, p)] for p in params]
        if cmd == "set_power":
            self.state["power"] = params[0]
        elif cmd == "set_rgb":
            self.state.update(mode="1", rgb=str(params[0]))
        elif cmd == "set_ct_abx":
            self.state.update(mode="2", ct=str(params[0]))
        elif cmd == "set_bright":
            self.state["bright"] = str(params[0])
        elif cmd == "start_cf":
            self.state["flowing"] = "1"
            self.flows.append(params[2])
        elif cmd == "stop_cf":
            self.state["flowing"] = "0"
        return ["ok"]


class AppTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        patches = [mock.patch.object(mibulb, "CONFIG", Path(self.dir.name) / "mibulb.json"),
                   mock.patch.object(mibulb, "Device", FakeBulb)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.dir.cleanup)
        cfg = mibulb.load_config()
        cfg.update(ip="192.0.2.1", token="ab" * 16)
        self.win = mibulb.Main(cfg, QSystemTrayIcon(QIcon(mibulb.LOGO)))
        self.bulb = self.win.bulb
        self.win.refresh()

    def save_preset(self, name):
        with mock.patch.object(QInputDialog, "getText", return_value=(name, True)):
            self.win.save_preset()

    def test_showing_state_sends_nothing_back(self):
        self.assertEqual([c for c, _ in self.bulb.sent], ["get_prop"])
        self.assertEqual((self.win.bright.value(), self.win.ct.value(), self.win.mode), (62, 2700, "ct"))

    def test_hsv_mode_counts_as_color(self):
        self.bulb.state.update(mode="3", hue="270", sat="100")
        self.win.refresh()
        self.save_preset("Purple")
        p = mibulb.load_config()["presets"][0]
        self.assertEqual(p["mode"], "rgb")
        self.assertEqual(mibulb.rgb_color(p["rgb"]).hsvHue(), 270)

    def test_presets_save_replace_apply_delete(self):
        self.save_preset("Reading")
        self.win.set_rgb(0xFF0000)
        self.save_preset("Movie")
        self.win.set_rgb(0x00FF00)
        self.save_preset("Movie")  # same name replaces in place
        presets = mibulb.load_config()["presets"]
        self.assertEqual([(p["name"], p["mode"]) for p in presets], [("Reading", "ct"), ("Movie", "rgb")])
        self.assertEqual(presets[1]["rgb"], 0x00FF00)
        self.assertEqual([a.text() for a in self.win.tray.contextMenu().actions()][:2], ["Reading", "Movie"])

        self.win.toggle()  # bulb off: applying must power it on first
        self.bulb.sent.clear()
        self.win.apply_preset(self.win.cfg["presets"][0])
        self.assertEqual(self.bulb.sent[:3], [("set_power", "on"), ("set_ct_abx", 2700), ("set_bright", 62)])

        class Delete(QMenu):
            def exec(self, pos):
                return self.actions()[0]

        with mock.patch.object(mibulb, "QMenu", Delete):
            self.win.preset_menu(self.win.cfg["presets"][1], None)
        self.assertEqual([p["name"] for p in mibulb.load_config()["presets"]], ["Reading"])

    def test_settings_save_keeps_presets(self):
        self.save_preset("Reading")
        mibulb.Settings(dict(self.win.cfg)).save()
        self.assertEqual([p["name"] for p in mibulb.load_config()["presets"]], ["Reading"])
        dlg = mibulb.Settings({**self.win.cfg, "token": "O" * 32})  # a letter O for a zero: not hex
        with mock.patch.object(mibulb.QMessageBox, "warning") as warned:
            dlg.save()
        warned.assert_called_once()
        self.assertEqual(mibulb.load_config()["token"], "ab" * 16)

    def test_config_is_private_and_replaced_whole(self):
        mibulb.save_config({"token": "x"})
        self.assertEqual(stat.S_IMODE(mibulb.CONFIG.stat().st_mode), 0o600)
        self.assertEqual(mibulb.load_config()["token"], "x")
        self.assertFalse(mibulb.CONFIG.with_suffix(".tmp").exists())

    def test_second_copy_is_refused(self):
        first = mibulb.single_instance()
        self.addCleanup(first.close)
        self.assertIsNone(mibulb.single_instance())

    def test_picker_tells_identical_bulbs_apart(self):
        bulbs = [{"name": "Bulb", "model": "yeelink.light.color5", "did": d, "localip": "", "token": d} for d in ("1", "2")]
        with mock.patch.object(QInputDialog, "getItem", side_effect=lambda *a: (a[3][1], True)):
            self.assertEqual(mibulb.pick_bulb(bulbs, None)["did"], "2")

    def test_light_theme_swaps_dark_colours(self):
        self.win.cfg["theme"] = "light"
        mibulb.apply_theme("light")
        self.addCleanup(mibulb.apply_theme, "dark")
        self.assertNotIn("#17181c", app.styleSheet())
        self.win.show_power(False)
        self.assertIn(mibulb.LIGHT["#24262d"], self.win.power.styleSheet())

    def test_moved_bulb_is_found_and_saved(self):
        class Moved(FakeBulb):  # answers only at its new IP, like a bulb the router renumbered
            def __init__(self, ip, *args, **kwargs):
                super().__init__()
                self.ip = ip

            def send(self, cmd, params, retry_count=None):
                if self.ip != "192.0.2.9":
                    raise TimeoutError("timed out")
                return super().send(cmd, params, retry_count)
        with mock.patch.object(mibulb, "Device", Moved), \
                mock.patch.object(mibulb, "discover", return_value={"1": "192.0.2.5", "2": "192.0.2.9"}) as scan:
            self.win.bulb = Moved("192.0.2.1")
            self.assertIsNotNone(self.win.send("set_power", ["on"]))
            self.assertEqual((self.win.bulb.ip, mibulb.load_config()["ip"]), ("192.0.2.9", "192.0.2.9"))
            scan.return_value = {}
            self.win.bulb = Moved("192.0.2.1")
            self.assertIsNone(self.win.send("set_power", ["on"]))  # unplugged: one search, then a red line
            self.assertIsNone(self.win.send("set_power", ["on"]))  # and no second 6 s scan
            self.assertEqual(scan.call_count, 4)  # 1 to find it, then 3 tries while unplugged

    def at(self, hh, mm):
        """Runs the app as if the clock showed hh:mm today."""
        class Clock(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls.combine(dt.date.today(), dt.time(hh, mm))
        return mock.patch.object(mibulb.dt, "datetime", Clock)

    def test_sunset_start_and_cancel(self):
        self.win.cfg.update(sunset_start="18:00", sunset_end="21:00", sunset_bright=5, sunset_ct=2000, sunset_off=True)
        self.bulb.state["power"] = "off"  # switched off from Mi Home; the app still thinks it's on
        self.bulb.sent.clear()
        with self.at(19, 30):
            self.win.sunset()
        self.assertEqual(self.bulb.sent, [("set_power", "on"), ("start_cf", 1), ("cron_add", 0)])
        self.assertEqual(self.bulb.flows[-1], "5400000,2,2000,5")  # 90 min to 21:00
        self.assertEqual(self.win.sunset_button.text(), "Stop sunset")
        self.win.set_bright(80)  # a manual change stops the fade first (the bulb itself would keep fading)
        self.assertEqual(self.bulb.sent[3:], [("stop_cf", None), ("cron_del", 0), ("set_bright", 80)])
        self.assertEqual((self.win.sunset_button.text(), self.win.sunset_action.text()), ("Sunset", "Sunset"))
        self.win.cfg["sunset_off"] = False  # stays on: no off timer, and one set elsewhere is left alone
        self.bulb.sent.clear()
        self.win.sunset()
        self.win.sunset()  # the button again: Stop
        self.assertEqual([c for c, _ in self.bulb.sent], ["set_power", "start_cf", "stop_cf", "get_prop"])
        self.assertEqual(self.bulb.state["flowing"], "0")
        self.assertEqual(self.win.sunset_button.text(), "Sunset")

    def test_fade_ends_at_end_time(self):
        self.win.cfg.update(sunset_start="23:00", sunset_end="01:00")  # across midnight
        for (hh, mm), minutes in (((23, 0), 120), ((0, 30), 30), ((0, 59), 1), ((1, 0), 30), ((12, 0), 30)):
            with self.at(hh, mm):
                self.assertEqual(self.win.fade_minutes(), minutes, (hh, mm))

    def test_fade_is_real_minutes_across_daylight_saving(self):
        os.environ["TZ"] = "Europe/Berlin"
        time.tzset()
        self.addCleanup(time.tzset)
        self.addCleanup(os.environ.pop, "TZ")

        class Clock(dt.datetime):  # 2026-03-29 02:00 the clocks jump to 03:00
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 3, 28, 23, 0)
        self.win.cfg.update(sunset_start="23:00", sunset_end="04:00")
        with mock.patch.object(mibulb.dt, "datetime", Clock):
            self.assertEqual(self.win.fade_minutes(), 240)  # 5 hours on the clock, 4 real ones

    def test_daily_start_retries_a_silent_bulb(self):
        self.win.cfg.update(sunset_daily=True, sunset_start="18:00")
        with self.at(18, 0), mock.patch.object(self.win, "send", return_value=None):
            self.win.auto_sunset()
        self.assertIsNone(self.win.auto_day)
        with self.at(18, 1):
            self.win.auto_sunset()
        self.assertEqual(self.bulb.state["flowing"], "1")

    def test_daily_start_fades_only_a_lit_bulb_once(self):
        self.win.cfg.update(sunset_daily=True, sunset_start="18:00", sunset_end="21:00")
        with self.at(17, 59):
            self.win.auto_sunset()
        self.assertEqual(self.win.auto_day, None)
        self.bulb.state["power"] = "off"
        with self.at(18, 1):
            self.win.auto_sunset()
            self.assertEqual(self.bulb.state["flowing"], "0")
            self.win.auto_day = None
            self.bulb.state["power"] = "on"
            self.win.auto_sunset()
            self.assertEqual((self.bulb.state["flowing"], self.bulb.flows[-1]), ("1", "10740000,2,1700,1"))  # 179 min
            self.bulb.sent.clear()
            self.win.auto_sunset()  # same day: nothing
            self.assertEqual(self.bulb.sent, [])

    def test_error_line_is_red(self):
        self.win.show_status("Bulb not reachable", error=True)
        self.assertIn("#ff6b6b", self.win.status.styleSheet())


class ColorTest(unittest.TestCase):
    def test_scales(self):
        self.assertEqual((mibulb.hue_rgb(0), mibulb.hue_rgb(120)), (0xFF0000, 0x00FF00))
        self.assertEqual((mibulb.ct_color(1700).name(), mibulb.ct_color(6500).name()), ("#ff8a2a", "#bcd4ff"))


class QrLoginTest(unittest.TestCase):
    def test_rc4_drops_first_1024_bytes(self):
        key = base64.b64encode(b"k" * 32).decode()
        self.assertEqual(miqr._rc4(key, miqr._rc4(key, b"hello")), b"hello")
        plain_rc4 = Cipher(ARC4(b"k" * 32), mode=None).encryptor().update(b"\0" * 4)
        self.assertNotEqual(miqr._rc4(key, b"\0" * 4), plain_rc4)

    def test_wait_backs_off_on_error_answers(self):
        login = miqr.QrLogin()
        login.poll_url, login.timeout = "https://example.invalid", 1
        login.session = mock.Mock(**{"get.return_value": mock.Mock(status_code=500)})
        start = time.time()
        with self.assertRaises(TimeoutError):
            login.wait()
        self.assertLessEqual(login.session.get.call_count, 2)
        self.assertGreaterEqual(time.time() - start, 1)

    def test_failed_api_is_reported_not_called_empty(self):
        login = miqr.QrLogin()
        login.user_id, login.ssecurity, login.service_token = "1", base64.b64encode(b"s" * 16).decode(), "t"
        login.session = mock.Mock(**{"post.return_value": mock.Mock(status_code=401)})
        with self.assertRaisesRegex(RuntimeError, "HTTP 401"):
            login.devices()


class MiioTest(unittest.TestCase):
    token = bytes(range(16))

    def test_encrypt_round_trip(self):
        plain = b'{"id": 1, "method": "get_prop", "params": ["power"]}'
        data = miio_lite.encrypt(self.token, plain)
        self.assertEqual(len(data) % 16, 0)
        self.assertNotIn(b"get_prop", data)
        self.assertEqual(miio_lite.decrypt(self.token, data), plain)

    def test_checksum_of_hand_built_packet(self):
        payload = b"\xaa" * 16
        head = bytes.fromhex("2131" "0030" "00000000" "0badcafe" "00001234")
        packet = miio_lite.pack(self.token, 0x0BADCAFE, 0x1234, payload)
        self.assertEqual(packet, head + hashlib.md5(head + self.token + payload).digest() + payload)

    def test_hello_reply_parsing(self):
        reply = bytes.fromhex("21310020" "00000000" "1234abcd" "5f5e1000") + b"\xff" * 16
        self.assertEqual(miio_lite.parse_header(reply), (0x1234ABCD, 0x5F5E1000))
        with self.assertRaises(ValueError):
            miio_lite.parse_header(b"HTTP/1.1 200 OK" + bytes(32))


if __name__ == "__main__":
    unittest.main()
