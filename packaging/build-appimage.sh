#!/bin/sh
# Pack gStone Sound Equaliser 1.10 into an AppImage.
# Python and Qt come from the Sticky Notes 1.34.8 AppImage. The notes program
# is not copied in. The xcb helpers, libxkbcommon, and libdbus are then
# replaced with the Ubuntu 22.04 builds in gstone-build/libs (glibc 2.35).
# Calf and LSP are not bundled. Each computer uses its own packages.
# Build in a private temporary folder. Set BASE, TOOL, and LIBS before running this script.
set -eu

INVOKED=$0
case "$INVOKED" in
    /*) ;;
    *) INVOKED=$(pwd)/$INVOKED ;;
esac
ROOT=$(dirname "$(dirname "$(readlink -f "$INVOKED")")")
VERSION=1.10
NAME=gStone-Sound-Equaliser-${VERSION}-x86_64.AppImage
WORK=$(mktemp -d "${TMPDIR:-/tmp}/gstone-light-eq-appimage.XXXXXX")
trap 'rm -rf -- "$WORK"' EXIT
APPDIR=$WORK/AppDir
OUT=$ROOT/dist

if [ -z "${BASE:-}" ] || [ -z "${TOOL:-}" ] || [ -z "${LIBS:-}" ]; then
    echo "Set BASE to a Python/Qt AppImage, TOOL to appimagetool, and LIBS to the helper library folder." >&2
    exit 1
fi
if [ ! -f "$BASE" ] || [ ! -f "$TOOL" ]; then
    echo "Set BASE to a Python/Qt AppImage and TOOL to appimagetool." >&2
    exit 1
fi
if [ ! -d "$LIBS" ]; then
    echo "Set LIBS to the Ubuntu 22.04 library folder." >&2
    exit 1
fi

mkdir -p "$OUT"
cd "$WORK"
"$BASE" --appimage-extract >/dev/null
mv squashfs-root "$APPDIR"

rm -rf "$APPDIR/opt/app"
rm -f "$APPDIR/gstone.svg" "$APPDIR/gstone.png" "$APPDIR/gstone.desktop"
rm -f "$APPDIR/usr/share/applications/gstone.desktop"
rm -f "$APPDIR/usr/share/metainfo/gstone.appdata.xml"
rm -f "$APPDIR/usr/share/icons/hicolor/scalable/apps/gstone.svg"
rm -f "$APPDIR/usr/share/icons/hicolor/256x256/apps/gstone.png"

mkdir -p "$APPDIR/opt/app" \
    "$APPDIR/usr/share/applications" \
    "$APPDIR/usr/share/icons/hicolor/scalable/apps" \
    "$APPDIR/usr/share/icons/hicolor/256x256/apps" \
    "$APPDIR/usr/share/licenses/gstone-light-eq"

# Copy only the package, assets, presets, licence, and packaging files.
python3 - "$ROOT" "$APPDIR" <<'PY'
import shutil
import sys
from pathlib import Path

root = Path(sys.argv[1])
appdir = Path(sys.argv[2])
dest_pkg = appdir / "opt" / "app" / "gstone_light_eq"
if dest_pkg.exists():
    shutil.rmtree(dest_pkg)
shutil.copytree(
    root / "gstone_light_eq",
    dest_pkg,
    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.bak*", ".pytest_cache"),
)
presets = appdir / "opt" / "app" / "presets"
if presets.exists():
    shutil.rmtree(presets)
shutil.copytree(root / "presets", presets, ignore=shutil.ignore_patterns("*.bak*"))
shutil.copy2(root / "LICENSE", appdir / "opt" / "app" / "LICENSE")
shutil.copy2(root / "LICENSE", appdir / "usr" / "share" / "licenses" / "gstone-light-eq" / "LICENSE")
PY

cp "$ROOT/gstone_light_eq/assets/gstone-sound-equaliser.svg" "$APPDIR/gstone-sound-equaliser.svg"
cp "$ROOT/gstone_light_eq/assets/gstone-sound-equaliser-256.png" "$APPDIR/gstone-sound-equaliser.png"
cp "$APPDIR/gstone-sound-equaliser.svg" "$APPDIR/usr/share/icons/hicolor/scalable/apps/gstone-sound-equaliser.svg"
cp "$APPDIR/gstone-sound-equaliser.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/gstone-sound-equaliser.png"
cp "$ROOT/packaging/gstone-sound-equaliser.desktop" "$APPDIR/gstone-sound-equaliser.desktop"
cp "$ROOT/packaging/gstone-sound-equaliser.desktop" "$APPDIR/usr/share/applications/gstone-sound-equaliser.desktop"
cp "$ROOT/packaging/AppRun" "$APPDIR/AppRun"
chmod 755 "$APPDIR/AppRun"

for name in \
    libxcb-cursor.so.0.0.0 \
    libxcb-icccm.so.4.0.0 \
    libxcb-image.so.0.0.0 \
    libxcb-keysyms.so.1.0.0 \
    libxcb-render-util.so.0.0.0 \
    libxcb-xinerama.so.0.0.0 \
    libxcb-util.so.1.0.0 \
    libxcb-xkb.so.1.0.0 \
    libxcb-render.so.0.0.0 \
    libxcb-shape.so.0.0.0 \
    libxkbcommon.so.0.0.0 \
    libxkbcommon-x11.so.0.0.0 \
    libdbus-1.so.3.19.13
do
    cp "$LIBS/$name" "$APPDIR/usr/lib/$name"
    chmod 755 "$APPDIR/usr/lib/$name"
    soname=$(readelf -d "$APPDIR/usr/lib/$name" | sed -n 's/.*Library soname: \[\([^]]*\)\].*/\1/p')
    if [ -z "$soname" ]; then
        echo "No soname in $name" >&2
        exit 1
    fi
    ln -sfn "$name" "$APPDIR/usr/lib/$soname"
done
chmod a+rX "$APPDIR/usr/lib/"*
mkdir -p "$APPDIR/usr/share/licenses/gstone-libs"
cp "$LIBS/NOTICE.txt" "$APPDIR/usr/share/licenses/gstone-libs/NOTICE.txt"
cp "$LIBS/copyright/"* "$APPDIR/usr/share/licenses/gstone-libs/"

python3 - "$APPDIR/usr/lib" <<'PY'
import os
import re
import subprocess
import sys
from pathlib import Path

lib = Path(sys.argv[1])
glibc_re = re.compile(r"GLIBC_([0-9]+(?:\.[0-9]+)*)")
soname_re = re.compile(r"Library soname: \[([^\]]+)\]")
names = (
    "libxcb-cursor.so.0.0.0",
    "libxcb-icccm.so.4.0.0",
    "libxcb-image.so.0.0.0",
    "libxcb-keysyms.so.1.0.0",
    "libxcb-render-util.so.0.0.0",
    "libxcb-xinerama.so.0.0.0",
    "libxcb-util.so.1.0.0",
    "libxcb-xkb.so.1.0.0",
    "libxcb-render.so.0.0.0",
    "libxcb-shape.so.0.0.0",
    "libxkbcommon.so.0.0.0",
    "libxkbcommon-x11.so.0.0.0",
    "libdbus-1.so.3.19.13",
)
host = (
    "libGL.so.1",
    "libEGL.so.1",
    "libX11.so.6",
    "libxcb.so.1",
    "libglib-2.0.so.0",
    "libfontconfig.so.1",
    "libfreetype.so.6",
)

def version_key(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))

for name in host:
    if (lib / name).exists():
        raise SystemExit(f"host library was bundled: {name}")
for name in names:
    path = lib / name
    if not path.is_file():
        raise SystemExit(f"missing {name}")
    dynamic = subprocess.check_output(["readelf", "-d", str(path)], text=True)
    if "RELR" in dynamic:
        raise SystemExit(f"{name} uses RELR relocations")
    found = soname_re.search(dynamic)
    if not found:
        raise SystemExit(f"{name} has no soname")
    link = lib / found.group(1)
    if not link.is_symlink() or os.readlink(link) != name:
        raise SystemExit(f"soname link for {name} is {link}")
    symbols = subprocess.check_output(["objdump", "-T", str(path)], text=True)
    versions = glibc_re.findall(symbols)
    if not versions or version_key(max(versions, key=version_key)) > version_key("2.35"):
        raise SystemExit(f"{name} needs glibc newer than 2.35")
print("Bundled helper libraries match glibc 2.35.")
PY

# Lessons Learned: refuse personal paths inside the AppDir payload we added.
python3 - "$APPDIR" <<'PY'
import sys
from pathlib import Path

appdir = Path(sys.argv[1])
needles = (str(Path.home()), "gstone-light-eq/review")
scan_roots = [
    appdir / "opt" / "app",
    appdir / "gstone-sound-equaliser.desktop",
    appdir / "AppRun",
]
hits = []
for root in scan_roots:
    paths = [root] if root.is_file() else list(root.rglob("*")) if root.exists() else []
    for path in paths:
        if not path.is_file():
            continue
        if path.suffix.lower() in {".png", ".so", ".pyc"}:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for needle in needles:
            if needle in text:
                hits.append(f"{path}: {needle}")
if hits:
    raise SystemExit("Personal details found:\n" + "\n".join(hits))
if (appdir / "usr" / "lib" / "lv2").exists():
    raise SystemExit("LV2 packs were bundled; this AppImage must use the system packages.")
print("No personal paths in the packed app files.")
PY

chmod -R a+rX "$APPDIR"
ARCH=x86_64 "$TOOL" -n "$APPDIR" "$WORK/$NAME"
cp "$WORK/$NAME" "$OUT/$NAME"
(
    cd "$OUT"
    sha256sum "$NAME" > SHA256SUMS
)
echo "Packed $OUT/$NAME"
