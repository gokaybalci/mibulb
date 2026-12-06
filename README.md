# Mi Bulb

A small Linux desktop app with a system tray icon for Xiaomi Mi / Yeelight Wi-Fi bulbs. Made for the Mi Smart LED Bulb Essential (White and Color); other `yeelink.light.*` bulbs that speak the same miIO commands should work too.

- Power, brightness, white temperature and color sliders that show their color scale (click anywhere on a scale to jump there)
- Presets for one-click switching, also in the tray menu (right-click a preset to delete it)
- Minimize and close to the system tray; the tray icon turns grey when the bulb is off
- Finds your bulb by logging in to your Mi account with a QR code — no password typed into the app

## Install

Download `MiBulb-x86_64.AppImage` from [Releases](../../releases), then:

    chmod +x MiBulb-x86_64.AppImage
    ./MiBulb-x86_64.AppImage

On first start the settings page opens. Click **Find bulb with Mi account…** and either scan the QR code with the Mi Home app / your phone camera, or click **Open login page in browser** and log in there. The app fetches the bulb's IP and token and saves them. You can also type the IP and 32-character token by hand.

## Privacy

- The Mi account is used only during setup, to read your device list. The app never sees your password and does not store the login.
- After setup, the bulb is controlled directly on your home network; nothing goes through Xiaomi's servers.
- The bulb's IP, token and your presets are stored in `~/.config/mibulb.json`, readable only by your user. Anyone with the token can control the bulb, so don't share that file.

## Run from source

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/python mibulb.py

Tests (no bulb, display or network needed):

    .venv/bin/python -m unittest -v

## Build the AppImage

Needs [appimagetool](https://github.com/AppImage/appimagetool) on your `PATH`:

    .venv/bin/pip install pyinstaller
    ./build.sh

## Credits

The Mi account QR login in `miqr.py` is ported from [Xiaomi-cloud-tokens-extractor](https://github.com/PiotrMachowski/Xiaomi-cloud-tokens-extractor) by Piotr Machowski (MIT License, notice included in the file). Bulb control uses [python-miio](https://github.com/rytilahti/python-miio).

## License

[0BSD](LICENSE): use, change and share it for any purpose, no attribution needed. Exception: the login code in `miqr.py`, ported from Xiaomi-cloud-tokens-extractor, stays under the MIT License (notice kept in that file). The AppImage bundles third-party libraries under their own licenses. Because one of them, python-miio, is GPLv3, the AppImage as a whole is distributed under the [GPLv3](https://www.gnu.org/licenses/gpl-3.0.html); its complete source is this repository plus the exact package versions in `requirements.txt`. Qt / PySide6 is used under the LGPLv3 as separate shared libraries.
