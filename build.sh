#!/bin/sh
# Builds dist/MiBulb-x86_64.AppImage. Needs the venv (requirements.txt + pyinstaller) and appimagetool on PATH.
set -e
cd "$(dirname "$0")"
# Leave out Qt modules the app does not use to keep the AppImage smaller.
.venv/bin/pyinstaller --onefile --windowed --name mibulb --collect-submodules miio \
  --add-data "$PWD/packaging/mibulb.svg:packaging" --exclude-module tkinter \
  --exclude-module PySide6.QtNetwork --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick \
  --exclude-module PySide6.QtOpenGL --exclude-module PySide6.QtPdf --exclude-module PySide6.QtDBus \
  mibulb.py --noconfirm
rm -rf AppDir && mkdir -p AppDir/usr/bin
cp dist/mibulb AppDir/usr/bin/
cp packaging/mibulb.desktop packaging/mibulb.svg AppDir/
ln -s usr/bin/mibulb AppDir/AppRun
# Build then rename, so it works while an old copy is running ("Text file busy").
ARCH=x86_64 appimagetool AppDir dist/MiBulb.new
mv dist/MiBulb.new dist/MiBulb-x86_64.AppImage
