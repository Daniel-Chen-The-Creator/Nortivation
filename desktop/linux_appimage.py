"""Build the Linux x86-64 test AppImage from the desktop allowlist."""

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import resvg_py

from build import APP, DIST, RELEASE, ROOT, VERSION, freeze

IMAGE = f"{APP}-v{VERSION}-Linux-x86_64.AppImage"
# AppImage's continuous tags move. Never execute or embed an unreviewed replacement.
TOOLS = {
    "appimagetool-x86_64.AppImage": (
        "appimagetool",
        15133176,
        "e8c1169c4af66c3184d7ee110713d4be04befe671fa358e2c1591ee840553b03",
    ),
    "runtime-x86_64": (
        "type2-runtime",
        944632,
        "617aa77314d57c8b8e4fae9c3f0b35af7b30d5529cb69e98f64f92510ed98a46",
    ),
}


def verified_tools(work, offline):
    for name, (project, size, digest) in TOOLS.items():
        if offline is not None:
            data = (offline / name).read_bytes()
        else:
            url = f"https://github.com/AppImage/{project}/releases/download/continuous/{name}"
            with urllib.request.urlopen(url, timeout=60) as response:
                data = response.read(size + 1)
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise RuntimeError(f"Unrecognized {name}. Check the pins in docs/linux.md.")
        (work / name).write_bytes(data)


def appdir(work):
    folder = work / f"{APP}.AppDir"
    payload = folder / "usr/lib" / APP
    shutil.copytree(DIST / APP, payload, symlinks=True)
    # The smoke test deliberately gives the app an empty PATH.
    entry = folder / "AppRun"
    entry.write_text(
        '#!/bin/sh\nset -eu\nexec "${0%/*}/usr/lib/Nortivation/Nortivation" "$@"\n',
        encoding="ascii",
    )
    entry.chmod(0o755)
    (folder / f"{APP}.desktop").write_text(
        f"[Desktop Entry]\nType=Application\nName={APP}\nExec={APP}\n"
        f"Icon={APP}\nCategories=Education;\nTerminal=false\n",
        encoding="ascii",
    )
    (folder / f"{APP}.png").write_bytes(
        resvg_py.svg_to_bytes(
            svg_path=str(ROOT / "nortivation/web/mark.svg"), width=256, height=256
        )
    )
    shutil.copyfile(
        ROOT / "desktop/appimage-notices.txt", folder / "AppImageNotices.txt"
    )
    # The image is owned by root after packaging, including files built under umask 077.
    for path in [folder, *folder.rglob("*")]:
        if path.is_symlink():
            if path.readlink().is_absolute() or not path.resolve(
                strict=True
            ).is_relative_to(payload):
                raise ValueError(f"Non-portable link in desktop build: {path.name}")
            continue
        path.chmod(0o755 if path.is_dir() or path.stat().st_mode & 0o111 else 0o644)
    return folder


def package(work):
    tool = work / "appimagetool-x86_64.AppImage"
    tool.chmod(0o700)
    image = work / IMAGE
    subprocess.run(
        [
            tool,
            "--appimage-extract-and-run",
            "--runtime-file",
            work / "runtime-x86_64",
            "--no-appstream",
            "--mksquashfs-opt=-processors",
            "--mksquashfs-opt=2",
            appdir(work),
            image,
        ],
        env={**os.environ, "ARCH": "x86_64", "TMPDIR": str(work)},
        cwd=work,
        check=True,
    )
    image.chmod(0o755)
    with image.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    image.replace(RELEASE / IMAGE)
    (RELEASE / f"{IMAGE}.sha256").write_text(f"{checksum}  {IMAGE}\n", encoding="ascii")
    print(RELEASE / IMAGE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tools", type=Path, help="Read both tools from this directory offline"
    )
    args = parser.parse_args()
    if sys.platform != "linux" or platform.machine() != "x86_64":
        parser.error("Build on Linux x86-64.")
    RELEASE.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=RELEASE) as temp:
        work = Path(temp)
        verified_tools(work, args.tools)
        freeze()
        package(work)
