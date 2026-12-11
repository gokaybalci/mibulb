# Changelog

Each `## <version>` section becomes the notes of the GitHub release for tag `v<version>`.

## 2.7.1
Fixes:
- A token with a typo (not 0-9 / a-f) is refused in Settings instead of being saved; one saved by 2.7 or older now opens the settings page instead of crashing at start.
- Sunset and presets from the tray now work when the bulb was switched off from Mi Home.
- Stopping a sunset no longer removes a sleep timer you set elsewhere (only the one Sunset set).
- A fade across a daylight-saving change still ends at the End time.
- "Dim every evening" tries again for a few minutes if the bulb doesn't answer at Start.
- A config file that can't be read is reported instead of crashing, and is left untouched.
- Errors from the bulb read "Bulb error", not "Bulb not reachable".
- Release builds use exact package versions and pinned GitHub Actions.

## 2.7
Sunset: a slow fade to a warm, dim light for winding down in the evening. In Settings → Sunset pick a Start and End time (default 18:00 to 21:00) and the light to end on (brightness and warmth, default 1% at 1700 K), and whether the bulb turns off at the end. Tick "Dim every evening" to have it start at Start each day while the app runs; it only fades a bulb that is on. The **Sunset** button (also in the tray menu) starts it right away: between Start and End it finishes at End, otherwise it takes 30 minutes. The bulb runs the fade itself, so it finishes even if you close the app. Press **Stop sunset**, or change the light in any way, to stop it.

## 2.6
The version shows in Settings and with `mibulb --version`. Releases are now built and published by GitHub Actions from a version tag, with notes from this changelog.

## 2.5
Finds the bulb again when your router gives it a new IP: if the bulb stops answering, Mi Bulb searches your network for it, saves the new address and carries on. No need to log in again.

## 2.4
Dark and light theme: pick one in Settings → App → Theme (dark stays the default). The README now shows the app in both themes.

## 2.3
Drops python-miio (GPL-3.0-only): the bulb is now controlled by a small built-in miIO client (`miio_lite.py`). The whole release, AppImage included, is now 0BSD (the login code in `miqr.py` stays MIT; Qt / PySide6 stays LGPLv3 as shared libraries). No change in how the app behaves.

## 2.2
Reliability fixes: the config file is written safely and privately, only one copy of the app runs at a time, colors set in HSV mode are recognised (presets were saved as white), errors show in red, and the Mi account login handles Xiaomi errors better.

## 2.1
Presets: 'Save current…' stores the bulb's brightness and white temperature or color under a name. Click a preset to switch (turns the bulb on if needed); right-click to delete. Presets are also listed in the tray menu.

## 2.0
New Qt interface: dark theme, round power button tinted with the bulb's current color, brightness / white / color sliders that show their color scale (click anywhere on a scale to jump there), a settings page (bulb IP/token, Mi account QR login, tray options), and minimize/close to the system tray with a new logo that turns grey when the bulb is off. The AppImage is now ~83 MB because it bundles Qt.

## 1.8
The LAN scan repeats its hello every second for 6 seconds; the bulb now answers every time in testing.

## 1.7
Fixes the 'main thread is not in main loop' error right after logging in.

## 1.6
Setup prints what the login and the LAN scan found to the terminal (no tokens), to diagnose setup problems.

## 1.5
The QR login window has an 'Open login page in browser' button, for when Mi Home has no scanner. The phone camera can scan the code too.

## 1.4
When the Mi cloud gives the token but no local IP, setup broadcasts a miIO hello and picks the device with the bulb's ID. If none matches, the IP prompt lists the Xiaomi devices that answered.

## 1.3
Setup now logs in with a QR code you scan in the Mi Home app, so accounts that need an e-mail confirmation work. No password is entered or stored. Manual IP/token entry still available.

## 1.2
Setup keeps the token from the Mi account when Xiaomi has no local IP for the bulb and only asks for the IP. Clear messages when no devices are found or setup is cancelled.

## 1.1
First-run setup can log in to your Mi account and fetch the bulb's IP and token automatically (password is not saved). Manual entry still available.

## 1.0
First release: power, brightness, color temperature and color for a Mi / Yeelight Wi-Fi bulb. Download the AppImage, chmod +x, run. First start asks for the bulb IP and token.
