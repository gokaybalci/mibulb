"""Tiny desktop GUI for a Mi / Yeelight Wi-Fi bulb over the local miIO protocol."""
import json
import os
import socket
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import colorchooser, messagebox, simpledialog

from miio import Device
from miio.protocol import Message

from miqr import QrLogin

CONFIG = Path.home() / ".config" / "mibulb.json"


def pick_bulb(devices, root):
    """Pick a light from the cloud device list; returns its dict or None."""
    lights = [d for d in devices if d.get("model", "").startswith("yeelink.light")] or devices
    if not lights:
        messagebox.showerror("Mi account", "Logged in, but no devices were found on this account in any region.", parent=root)
        return None
    if len(lights) == 1:
        return lights[0]
    menu = "\n".join(f"{i}. {d.get('name')} ({d.get('model')}, {d.get('localip')})" for i, d in enumerate(lights, 1))
    n = simpledialog.askinteger("Pick bulb", menu, parent=root, minvalue=1, maxvalue=len(lights))
    return lights[n - 1] if n else None


def discover(seconds=6):
    """Broadcast a miIO hello; returns {device id: ip} for every Xiaomi device that answers."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.settimeout(1)
    found, deadline = {}, time.time() + seconds
    try:
        while time.time() < deadline:
            # Bulbs answer unreliably (seen live), so repeat the hello every second.
            s.sendto(bytes.fromhex("21310020" + "ff" * 28), ("<broadcast>", 54321))
            try:
                while True:
                    data, (ip, _) = s.recvfrom(1024)
                    found[str(int.from_bytes(Message.parse(data).header.value.device_id, "big"))] = ip
            except socket.timeout:
                pass
    except OSError:  # no network: empty result
        pass
    finally:
        s.close()
    return found


def cloud_login(root):
    """Show a Mi account QR code, wait for the Mi Home app to scan it, then fetch IP and token."""
    login, result = QrLogin(), {}
    try:
        png = login.start()
    except Exception as e:
        messagebox.showerror("Mi account", f"Could not get a login QR code:\n{e}", parent=root)
        return None
    win = tk.Toplevel(root)
    win.title("Log in with Mi Home")
    qr = tk.PhotoImage(data=png)
    tk.Label(win, image=qr).pack(padx=16, pady=(16, 8))
    status = tk.Label(win, text="Scan this code with Mi Home or your phone camera\nand log in, or log in on this PC:")
    status.pack(padx=16)
    tk.Button(win, text="Open login page in browser", command=lambda: webbrowser.open(login.login_url)).pack(pady=(8, 16))

    def work():
        try:
            login.wait()
            result["logged_in"] = True  # Tk is not thread-safe: the loop below updates the label
            result["devices"] = login.devices()
        except Exception as e:
            result["error"] = e

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    while thread.is_alive() and win.winfo_exists():
        if result.get("logged_in"):
            status.config(text="Logged in, looking for your bulb…")
        root.update()
        time.sleep(0.05)
    if not win.winfo_exists():
        print("setup: login window closed before the login finished", file=sys.stderr)
        return None  # window closed: fall back to manual entry
    win.destroy()
    if "error" in result:
        print(f"setup: login failed: {result['error']!r}", file=sys.stderr)
        messagebox.showerror("Mi account", f"Login or device list failed:\n{result['error']}", parent=root)
        return None
    # Setup diagnostics for the terminal; never print tokens.
    for d in result["devices"]:
        print(f"setup: cloud device {d.get('name')!r} model={d.get('model')} did={d.get('did')} ip={d.get('localip')!r} token={'yes' if d.get('token') else 'no'}", file=sys.stderr)
    print(f"setup: cloud returned {len(result['devices'])} device(s)", file=sys.stderr)
    return pick_bulb(result["devices"], root)


def load_config(root):
    if CONFIG.exists():
        return json.loads(CONFIG.read_text())
    use_cloud = messagebox.askyesno("Setup", "Find the bulb by scanning a QR code with the Mi Home app?\n(No = enter IP and token by hand)", parent=root)
    bulb = (use_cloud and cloud_login(root)) or {}
    ip, token, did = bulb.get("localip", ""), bulb.get("token", ""), str(bulb.get("did", ""))
    # The cloud can return the token without a local IP (bulb not reporting): find it on the LAN by device id.
    if not ip:
        nearby = discover()
        print(f"setup: LAN scan found {nearby}, looking for did={did!r}", file=sys.stderr)
        ip = nearby.get(did, "")
    if not ip:
        hint = "\n".join(f"  {a} (device ID {d})" for d, a in nearby.items()) or "  none answered"
        intro = f"Your bulb's device ID is {did}.\n" if did else ""
        ip = simpledialog.askstring("Bulb IP", f"{intro}Xiaomi devices on your network:\n{hint}\n\nBulb IP address (also in your router's device list):",
                                    parent=root, initialvalue=next(iter(nearby.values())) if len(nearby) == 1 else "") or ""
    if not token:
        token = simpledialog.askstring("Bulb token", "32-character token:", parent=root, show="*") or ""
    ip, token = ip.strip(), token.strip()
    if not ip:
        sys.exit("Setup cancelled: no bulb IP.")
    if len(token) != 32:
        sys.exit(f"Setup cancelled: token must be 32 characters, got {len(token)}.")
    cfg = {"ip": ip, "token": token}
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
