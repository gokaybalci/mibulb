# Mi Bulb

[![Latest release](https://img.shields.io/github/v/release/gokaybalci/mibulb)](../../releases/latest) [![Test](https://github.com/gokaybalci/mibulb/actions/workflows/test.yml/badge.svg)](https://github.com/gokaybalci/mibulb/actions/workflows/test.yml)

A small Linux desktop app with a system tray icon for Xiaomi Mi / Yeelight Wi-Fi bulbs. Made for the Mi Smart LED Bulb Essential (White and Color); other `yeelink.light.*` bulbs that speak the same miIO commands should work too.

![Mi Bulb window](docs/screenshot.png)

- Power, brightness, white temperature and color sliders that show their color scale (click anywhere on a scale to jump there)
- Presets for one-click switching, also in the tray menu (right-click a preset to delete it)
- Minimize and close to the system tray; the tray icon turns grey when the bulb is off
- Sunset: a slow fade to a warm, dim light between a Start and End time you set (e.g. 18:00 to 21:00), every evening or with one click; the end brightness, warmth and turning off at the end are up to you (Settings → Sunset). The bulb runs the fade itself, so it finishes even if the app is closed; any change you make stops it
- Dark and light theme (Settings → Theme)
- Finds your bulb by logging in to your Mi account with a QR code — no password typed into the app
- Finds the bulb again on its own when your router gives it a new IP

What changed in each version: [CHANGELOG.md](CHANGELOG.md).

## Install

Download `MiBulb-x86_64.AppImage` from the [latest release](../../releases/latest), then:

    chmod +x MiBulb-x86_64.AppImage
    ./MiBulb-x86_64.AppImage

On first start the settings page opens. Click **Find bulb with Mi account…** and either scan the QR code with the Mi Home app / your phone camera, or click **Open login page in browser** and log in there. The app fetches the bulb's IP and token and saves them. You can also type the IP and 32-character token by hand.

To update, download the new AppImage and replace the old file; your settings and presets stay in `~/.config/mibulb.json`. The version you have shows at the bottom of Settings, or run `./MiBulb-x86_64.AppImage --version`.

## Privacy

- The Mi account is used only during setup, to read your device list. The app never sees your password and does not store the login.
- After setup, the bulb is controlled directly on your home network; nothing goes through Xiaomi's servers.
- The bulb's IP, token, and your presets are stored in `~/.config/mibulb.json`, readable only by your user. Anyone with the token can control the bulb, so don't share that file.

## Run from source

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/python mibulb.py

Tests (no bulb, display or network needed):

    .venv/bin/python -m unittest -v

## Build the AppImage

Needs [appimagetool](https://github.com/AppImage/appimagetool) on your `PATH`:

    .venv/bin/pip install pyinstaller==6.22.3
    ./build.sh

## Releasing

Releases are built by GitHub Actions ([release.yml](.github/workflows/release.yml)), not by hand:

1. Set `VERSION` near the top of `mibulb.py`, e.g. `VERSION = "2.7"`.
2. Add a `## 2.7` section at the top of [CHANGELOG.md](CHANGELOG.md); it becomes the release notes.
3. Commit, then tag and push:

       git tag v2.7
       git push origin main v2.7

The workflow checks that the tag matches `VERSION` and has changelog notes, runs the tests, builds the AppImage on Ubuntu 22.04 (so it runs on older distros too) and publishes the release with the AppImage attached. Every push to `main` also runs the tests ([test.yml](.github/workflows/test.yml)).

## Credits

The Mi account QR login in `miqr.py` is ported from [Xiaomi-cloud-tokens-extractor](https://github.com/PiotrMachowski/Xiaomi-cloud-tokens-extractor) by Piotr Machowski (MIT License, notice included in the file). Bulb control speaks the miIO protocol directly (`miio_lite.py`), written from the protocol description.

## License

[0BSD](LICENSE): use, change and share it for any purpose, no attribution needed. Exception: the login code in `miqr.py`, ported from Xiaomi-cloud-tokens-extractor, stays under the MIT License (notice kept in that file). The AppImage bundles third-party libraries under their own licenses. Qt / PySide6 is used under the LGPLv3 as separate shared libraries.
