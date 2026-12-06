"""Tiny desktop GUI for a Mi / Yeelight Wi-Fi bulb over the local miIO protocol."""
import json
import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, simpledialog

from miio import Device

CONFIG = Path.home() / ".config" / "mibulb.json"


def load_config(root):
    if CONFIG.exists():
        return json.loads(CONFIG.read_text())
    ip = simpledialog.askstring("Bulb IP", "Bulb IP address:", parent=root)
    token = simpledialog.askstring("Bulb token", "32-character token:", parent=root, show="*")
    if not ip or not token or len(token.strip()) != 32:
        sys.exit("Need an IP and a 32-character token.")
    cfg = {"ip": ip.strip(), "token": token.strip()}
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(cfg))
    os.chmod(CONFIG, 0o600)  # the token gives full control of the bulb
    return cfg


def rgb_int(hex_color):
    return int(hex_color.lstrip("#"), 16)


class App:
    def __init__(self, root, bulb):
        self.root, self.bulb = root, bulb
        root.title("Mi Bulb")
        self.power_btn = tk.Button(root, text="Power", width=20, command=self.toggle)
        self.power_btn.pack(padx=16, pady=(16, 8))
        self.bright = self.slider("Brightness %", 1, 100, lambda v: self.send("set_bright", [int(v), "smooth", 300]))
        self.ct = self.slider("Warm ↔ Cool (K)", 1700, 6500, lambda v: self.send("set_ct_abx", [int(v), "smooth", 300]))
        tk.Button(root, text="Pick color…", width=20, command=self.pick_color).pack(pady=8)
        self.status = tk.Label(root, text="", fg="gray")
        self.status.pack(padx=16, pady=(0, 16))
        self.on = False
        self.refresh()

    def slider(self, label, lo, hi, apply):
        scale = tk.Scale(self.root, label=label, from_=lo, to=hi, orient="horizontal", length=260)
        # Send on release, not on every drag step, and never when refresh() sets the value.
        for event in ("<ButtonRelease-1>", "<KeyRelease>"):
            scale.bind(event, lambda e: apply(scale.get()))
        scale.pack(padx=16)
        return scale

    def send(self, cmd, params):
        # shortcut: calls block the window for up to the 3 s timeout if the bulb is offline; move to a thread if that annoys.
        try:
            result = self.bulb.send(cmd, params)
            self.status.config(text="OK", fg="gray")
            return result
        except Exception as e:
            self.status.config(text=f"Error: {e}", fg="red")

    def refresh(self):
        props = self.send("get_prop", ["power", "bright", "ct"])
        if not props:
            return
        self.on = props[0] == "on"
        self.power_btn.config(text="Turn off" if self.on else "Turn on")
        self.bright.set(int(props[1]))
        self.ct.set(int(props[2]))

    def toggle(self):
        if self.send("set_power", ["off" if self.on else "on", "smooth", 300]) is not None:
            self.on = not self.on
            self.power_btn.config(text="Turn off" if self.on else "Turn on")

    def pick_color(self):
        _, hex_color = colorchooser.askcolor(parent=self.root)
        if hex_color:
            self.send("set_rgb", [rgb_int(hex_color), "smooth", 300])


def main():
    root = tk.Tk()
    root.withdraw()
    cfg = load_config(root)
    root.deiconify()
    App(root, Device(cfg["ip"], cfg["token"], timeout=3))
    root.mainloop()


if __name__ == "__main__":
    assert rgb_int("#ff8000") == 0xFF8000
    main()
