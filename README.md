# Mi Bulb

Small desktop GUI for a Mi / Yeelight Wi-Fi bulb (made for the Mi Smart LED Bulb Essential, White and Color), over the local miIO protocol via python-miio. Power, brightness, color temperature, color.

## Use

Download `MiBulb-x86_64.AppImage` from Releases, `chmod +x` it, run it. On first start it asks for the bulb's IP and 32-character token (get both with [Xiaomi-cloud-tokens-extractor](https://github.com/PiotrMachowski/Xiaomi-cloud-tokens-extractor)); they are saved to `~/.config/mibulb.json` (mode 600).

## Run from source

    python3 -m venv .venv && .venv/bin/pip install python-miio
    .venv/bin/python mibulb.py

## Build the AppImage

    .venv/bin/pip install pyinstaller
    ./build.sh   # needs appimagetool on PATH
