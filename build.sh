#!/bin/sh
# Builds dist/MiBulb-x86_64.AppImage. Needs the venv (python-miio, pyinstaller) and appimagetool on PATH.
set -e
cd "$(dirname "$0")"
.venv/bin/pyinstaller --onefile --windowed --name mibulb --collect-submodules miio mibulb.py --noconfirm
rm -rf AppDir && mkdir -p AppDir/usr/bin
cp dist/mibulb AppDir/usr/bin/
cp packaging/mibulb.desktop packaging/mibulb.svg AppDir/
ln -s usr/bin/mibulb AppDir/AppRun
ARCH=x86_64 appimagetool AppDir dist/MiBulb-x86_64.AppImage
