#!/bin/sh
# Builds dist/MiBulb-x86_64.AppImage. Needs the venv (python-miio, pyinstaller) and appimagetool on PATH.
set -e
cd "$(dirname "$0")"
.venv/bin/pyinstaller --onefile --windowed --name mibulb --collect-submodules miio --collect-submodules micloud mibulb.py --noconfirm
rm -rf AppDir && mkdir -p AppDir/usr/bin
cp dist/mibulb AppDir/usr/bin/
cp packaging/mibulb.desktop packaging/mibulb.svg AppDir/
ln -s usr/bin/mibulb AppDir/AppRun
# Build then rename, so it works while an old copy is running ("Text file busy").
ARCH=x86_64 appimagetool AppDir dist/MiBulb.new
mv dist/MiBulb.new dist/MiBulb-x86_64.AppImage
